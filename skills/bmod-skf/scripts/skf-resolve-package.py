# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""SKF Resolve Package: read a quick-skill target, and resolve a package
name or a Go module path to its GitHub repository.

`parse-target` splits what the user typed into its parts.
`ask-module-host` asks the host of a Go module path which GitHub
repository the path belongs to. `resolve` asks every registry of the
canonical chain, in this order:

  1. npm registry        (JavaScript/TypeScript)
  2. PyPI registry       (Python)
  3. crates.io registry  (Rust)

The first registry in that order that gives a GitHub repository is the
pick; every other registry that holds the name is listed beside it, so a
bare name such as `numpy`, which npm and PyPI both hold, never resolves to
one project without the other being named. Per-call timeout (default
10s). A registry that gives an error is asked once more, one that times
out is not. Either may hold the name too: the `warning` names it when
another registry gives the pick. Web-search
fallback is intentionally NOT in this helper: registries are
deterministic; web search is judgment, and stays in the LLM step
(`skills/skf-quick-skill/references/resolve-target.md` §3).

CLI:

  uv run skf-resolve-package.py parse-target [--target <text> | --target-file <path>] [--local-first]
  uv run skf-resolve-package.py resolve <package_name> \\
      [--registry npm|pypi|crates] [--language <hint>] [--timeout 10]
  uv run skf-resolve-package.py ask-module-host --target-file <path>

parse-target reads the target from the UTF-8 file --target-file names, so
no text of it passes through a shell (quick-skill writes it there with a
file write); a file it cannot read exits 2 with one line on stderr. With
neither flag it reads stdin. A byte order mark before the target is
dropped, whichever way it comes. Another encoding is not converted: the
target of a UTF-16 file, which `>` writes in Windows PowerShell 5.1, is
unparsed. --local-first makes a target that names an existing file or
folder (relative to the working folder, a leading `~` expanded) a
local-path whatever its shape, before any other shape is tried:
`skill-brief.yaml`, `briefs/skill-brief.yaml`, `libs/mylib` or a path with
a space, which the shapes below read as a package, a github
`<owner>/<repo>` or unparsed text. The form earlier SKF versions called,
`skf-resolve-package.py <package_name> [--timeout 10]`, still runs resolve.

parse-target output (stdout JSON; every key is always present, null when
the kind has none):

  kind:            "github" | "package" | "registry-page" | "other-host" |
                   "local-path" | "unparsed" (KINDS)
  input:           the target as read, without surrounding whitespace or
                   one pair of quotes, backticks or angle brackets
  target_version:  the version a trailing `@<version>` or `==<version>`
                   pins, or a registry page's version
  dist_tag:        package: the npm dist-tag a trailing `@<tag>` names
                   (`latest`, `canary`); it pins no version
  owner, repo:     github: the repository
  url:             github: https://github.com/<owner>/<repo>;
                   other-host: the URL as given
  ref, subdir:     github: the ref and the folder of a
                   `/tree/<ref>/<folder>` URL (the ref is one path part).
                   Neither ever holds a quote (a curly one included), a
                   backtick, a `$`, a `\\` or an ASCII control character,
                   which a shell reads inside quotes:
                   a URL with such a ref is unparsed, and such a folder is
                   null, as one that leaves the repository is (a `\\` in a
                   folder is read as `/`)
  refused_ref:     unparsed: the ref that made a `/tree/` URL of github.com
                   unparsed, as the line above says, so a caller can name
                   it instead of reading the URL as prose
  package_name:    package, registry-page: the name to resolve
  registry:        "npm" | "pypi" | "crates" | null: the one registry
                   that can hold the name: a registry page's, PyPI for a
                   `==` pin, npm for a scoped `@scope/name`
  skill_name:      github, package, registry-page: the name the skill is
                   written under: the package name, else the last part
                   of a `/tree/` folder, else the repository name, in
                   lower case with each run of other characters turned
                   into one hyphen (`@babel/core` is `babel-core`,
                   `vercel/next.js` is `next-js`)
  host:            other-host: the host name, in lower case
  path:            local-path: the path as given
  targets:         unparsed: the words of an input that names several
                   targets, in the order given, when it splits on commas
                   and whitespace into two or more words, each a package
                   or github target, and none a word of prose
                   (PROSE_WORDS, any letter case): `lodash axios zod` or
                   `lodash, axios, zod`. Quick Skill compiles one target
                   per run, so its step 1 points such an input at --batch

  Shapes, in the order they are tried:
    local-path     starts with `.`, `/`, `\\`, `~`, a drive letter or
                   `file://`
    package        `<name>==<version>` (PyPI, extras dropped)
    github         an https, http, git, ssh or git+ URL of github.com
                   (www. included, `:` or a port after the host) or
                   `git@github.com:<owner>/<repo>` (any user, or none),
                   either of them also on ssh.github.com, GitHub's SSH
                   host for port 443,
                   `github.com/<owner>/<repo>`,
                   `github:<owner>/<repo>` or `<owner>/<repo>`; `.git`, a
                   trailing slash, a query, a fragment and any other path
                   after the repository are dropped
    registry-page  https://www.npmjs.com/package/<name>[/v/<version>],
                   https://pypi.org/project/<name>[/<version>] (or
                   pypi.python.org/pypi/...),
                   https://crates.io/crates/<name>[/<version>]; a page
                   tail that is no version (crates.io's `/versions`) is
                   dropped
    other-host     any other URL, `gitlab:` or `bitbucket:` shortcuts, or
                   `<host>/<path>` whose first part is a host name
    package        an npm, PyPI or crates.io name, `@scope/name` included
    unparsed       anything else: prose, an empty target

  Every shape but local-path may end in `@<version>`: the text after the
  last `@` (not the one that opens a scope) is the version when it is one
  word of letters, digits, `.`, `_`, `+` and `-` that starts with a digit,
  or with `v` and a digit (`0.5.0`, `v2.1.0-beta`). `==<version>` takes
  the same word. After a package name, a word that starts with a letter
  instead is an npm dist-tag.

resolve output (stdout JSON):

  status:            "ok" | "ambiguous" | "fallthrough" (STATUSES)
  package_name:      "<input>"
  resolved_url:      "https://github.com/<owner>/<repo>"  (ok, ambiguous)
  repo_owner:        "<owner>"                            (ok, ambiguous)
  repo_name:         "<repo>"                             (ok, ambiguous)
  skill_name:        the package's skill name, as parse-target
                     writes it                            (ok, ambiguous)
  registry_used:     "npm" | "pypi" | "crates"            (ok, ambiguous)
  source_subdir:     the package's folder in the repository, else null
                     (ok, ambiguous): npm's repository.directory, or the
                     folder of a `/tree/<ref>/<folder>` repository URL, held
                     to the rule of parse-target's subdir (that URL's ref is
                     not used, whatever it holds)
  also_found_in:     every other registry that answered for the name, in
                     chain order (ok, ambiguous; empty for ok, and when a
                     timeout alone makes it ambiguous): {registry,
                     outcome, resolved_url, repo_owner, repo_name,
                     source_subdir, other_host}, the repository fields null
                     unless its outcome is ok; other_host is {url, host}
                     when its entry names a repository on another host
                     (outcome no-github-link), else null
  warning:           the one-line warning a run that keeps the pick records:
                     `also_found_in: ...` when another registry answered,
                     which names each one and any that timed out;
                     `registry_not_read: ...` when one only timed out;
                     else null (ok, ambiguous)
  halts_headless:    the registries that stop a headless run, in chain order:
                     each that dropped the connection (HEADLESS_HALTS) and
                     comes before the pick, or any such one without a pick.
                     It may hold the name for another project, so nothing is
                     built in its place. Empty when none does
  name_found_in:     the registries that answered for the name with
                     anything other than a 404 or a timeout (outcome ok,
                     no-github-link or error), in chain order
  registries_tried:  ["npm", ...]
  registry_outcomes: {"npm": "ok|404|timeout|error|no-github-link", ...};
                     in a fallthrough also "other-host", for a registry whose
                     entry names a repository on another host
  other_host:        the repository such an entry names (fallthrough only;
                     null when none does): {registry, url, host}, of the
                     first registry in chain order

  ok:           one registry answered for the name, and it resolved it.
  ambiguous:    the pick resolved the name, and another registry of the
                chain answered for it too (name_found_in holds both, and
                also_found_in the others), or one before the pick timed
                out, so the name may belong to two projects. The fields name
                the pick's repository; the caller decides.
  fallthrough:  no registry gave a GitHub URL. With other_host set, the
                package's own entry names its repository on another host, and
                the caller searches for no other. Without, the LLM step
                falls back to web search.

  In an ambiguous result each entry of also_found_in has its own other_host,
  and registry_outcomes keeps no-github-link for it.

  An entry names a repository on another host in its repository field (npm's
  and crates.io's repository, PyPI's source labels), else in its homepage, else
  in any other of PyPI's project_urls. These others do not count when one of
  them names a GitHub repository (a page such as github.com/sponsors/<name> is
  none); the homepage does. The homepage and the others count only on one of
  CODE_HOSTS. An address counts when its scheme is one a repository uses (or it
  has none), its host is a whole host name or an IPv4 address, and it has a
  path: on CODE_HOSTS an owner and a name. A host name may end in a dot and hold letters outside ASCII. An
  IPv6 address, a name with an underscore and rare schemes (`bzr+ssh`, `hg`,
  `ssh+git`) do not count. One on a host of GitHub's own, on a package registry
  or on docs.rs names none. `url` is the address as the entry gives it, less
  `git+` and any login before its own host (the `git@` of `git@<host>:<path>`
  stays), and less a `<user>:<secret>@` in its path. In an address with a login
  too, that is one before a host, behind a scheme or within one part of the
  path; any other `:` with an `@` in a later part (`main:packages/@acme/ui`)
  stays, as does a user without a secret. Its query and fragment stay only when
  every parameter is one of PAGE_PARAMETERS, no value holds a `?`, `&` or `=`,
  nor that of `root` a `:`, the fragment is a bare word such as `#readme`, and
  neither holds an `@`; else both go. Every character but ASCII letters, digits
  and `%/:?#@+=,~&;-._` is percent-encoded.

  An error (a registry that could not be read: an HTTP error other than
  404, a refused or dropped connection, a cut or unreadable answer, at two
  tries) counts as an answer, since that registry may still hold the name:
  while npm cannot be read, a name PyPI resolves is ambiguous. A registry
  that times out is left out of name_found_in and also_found_in;
  registry_outcomes shows the timeout, and warning names the registry. It
  makes the name ambiguous only when it comes before the pick, which it
  could have given itself; one behind the pick changes no status.

  --registry queries that registry alone. --language picks the registry
  of a language hint (LANGUAGE_REGISTRIES, any letter case: javascript,
  typescript, js and ts are npm, python and py PyPI, rust crates.io);
  any other hint leaves the chain whole, and --registry wins over it. A
  result from one registry is never ambiguous.

ask-module-host reads the target file as parse-target does and takes a
GitHub repository for a module path only when the path's own host names
it. The output (stdout JSON; every key is always present):

  status:         "ok" | "none"
  module_path:    the path the target gives, `go.uber.org/zap`, a page's
                  package included; null when the target is no module path
  resolved_url:   ok: https://github.com/<owner>/<repo>
  repo_owner, repo_name:  ok: that URL's two parts
  subdir:         ok: the folder of the path in the repository, null at its
                  root: the folder a go-import tag names, then the whole path
                  below the tag's prefix (`client/v3`, `v5/pgxpool`, `v2`). No
                  one has looked whether the repository holds it
  skill_name:     ok: the package's skill name, from that folder as
                  parse-target takes one from a `/tree/` URL's, with the part
                  before it when the last one is an API's version
                  (`client-v3`, `kms-apiv1`); the repository's name for its
                  root and for a folder that is a version alone
  fallbacks:      the other folders the package can lie in, a list of
                  {"subdir", "skill_name", "version_tag", "module"}, the
                  last two being the tag in version_tags (null for the
                  version itself) and the path of the module that has the
                  package there. From its version 2 on a module's
                  path ends in `/v<N>`, for which a repository need not hold a
                  folder, and a path alone does not say which `v<N>` part that
                  is. So each entry leaves one such part out, N being 2 or
                  higher, the first part of the path first: `v4/plugins/v4`
                  gives `plugins/v4` and `v4/plugins`, `v5/pgxpool` gives
                  `pgxpool`, and `v2` the root (null) under the repository's
                  name. Two entries can name one folder (`v2/v2`). Where a page
                  names its module, only the last part of that module's path
                  counts; else, with a target_version, only the parts of its own
                  number (`v3/y` at v1.2.0 has none). Empty when there is none,
                  and for a version with `+incompatible`
  target_version: the version after an `@`, `+incompatible` dropped
  version_tag:    ok: the tag Go gives that version when the module lies in a
                  folder, `service/s3/v1.50.0`, with no major version in the
                  folder; null for a module at the root, whose tag is the
                  version, as is that of any version with `+incompatible`.
                  Where the target does not name its module, the path up to
                  the last part `fallbacks` leaves out stands for it, and
                  without one the whole path
  version_tags:   ok: version_tag, then that version's tags for the folders
                  above the package that can be its module, the nearest first:
                  `service/s3/types/v1.50.0`, `service/s3/v1.50.0`,
                  `service/v1.50.0`. With `fallbacks`, one for each part they
                  leave out. Without, one for each folder of the path, but for
                  those named for a major version; and none from version 2 on,
                  whose module's path would end in `/v<N>`. Last, at any
                  version, the one of the folder a go-import tag names, as the
                  tag's prefix is a module's path. version_tag alone where the
                  target names its module and for gopkg.in, whose modules lie
                  at the root; empty where version_tag is null
  needs_go_mod:   ok: {tag: [file, ...]} for each of version_tags after the
                  first: a repository can tag a folder that is no module, so
                  such a tag is the module's only when one of these files, the
                  folder's `go.mod`, is in the repository at that tag, and the
                  package too, with no other `go.mod` in its folder or in one
                  between them. Two for a major version, which can have a
                  folder of its own (`y/go.mod`, `y/v2/go.mod`). Else empty
  version_tag_required:  ok: true when the target is a page that names its
                  module, `<module>@<version>/<package>`, and version_tag is
                  set: no other tag is that version. Else false
  version_query:  the word after an `@` that names no version's tag
                  (`latest`, a branch; on a page, a commit's
                  `v0.0.0-<time>-<commit>` before a package, `?` or `#`)
  warning:        ok: the one-line warning a run records when a page shows the
                  version of a commit, `version_not_used: ...`, else null
  reason:         none: "not-a-module-path": the target has a scheme, a
                  user, a port or a character no module path has, and no
                  host was asked;
                  "no-answer": the host gave no whole answer over https
                  in MODULE_ANSWER_SECONDS, no whole head in
                  MODULE_ANSWER_BYTES, or a compressed page, which no
                  request asked for;
                  "no-github-repository": it answered, and names none

  A module path is a parse-target other-host with no scheme. The host is
  asked with `go`'s own request, `https://<path>?go-get=1`: https only,
  redirects included, with no credentials. It is asked once: for the module
  when a page names it, for any other path only for the path itself, where
  `go` tries the folders above it too. Of the answer, whatever its status,
  only the go-import and go-source tags before `</head>` or `<body>` are
  read:

    go-import  `<prefix> <vcs> <repository> [<folder>]`
    go-source  `<prefix> <home> <folder template> <file template>`

  A tag counts when its prefix is the path or a folder above it, so a
  package below the module's root and a `/v2` suffix belong to the
  module, and only the tags with the longest such prefix are used. A
  go-import tag of vcs `mod` names a module proxy and no repository, so it
  is left out before that. The first of these that names a repository on
  github.com gives it: the go-import tags of vcs git, the go-source tags'
  home, else their folder template (gopkg.in names GitHub only there). Tags
  of one kind that name two repositories, on whatever host, give none.

  There is one fixed hop, tried last: a go-import tag with the prefix
  `golang.org/x/<name>` that names `https://go.googlesource.com/<name>`,
  the same name, gives github.com/golang/<name>. The golang.org/x modules
  name that host and no other, and the Go project mirrors each of them
  under its name on GitHub.

  `pkg.go.dev/<path>` and `godoc.org/<path>`, with or without `https://`,
  are Go's pages for the module path after them: that path's host is asked,
  and a github.com path names its repository itself. Such a page may hold
  its version in the middle, `<module>@<version>/<package>`, which names the
  module (a version at the end can follow a package too), and end in a query
  or a fragment. The standard library's (`pkg.go.dev/net/http`) are no module
  path's.

Exit codes:

  0  parse-target printed its result; resolve, ask-module-host:
     status == "ok"
  1  status == "fallthrough" (resolve), "none" (ask-module-host)
  2  usage error (argparse), or a --target-file that cannot be read
  3  status == "ambiguous"
"""

from __future__ import annotations

import argparse
import html.parser
import http.client
import json
import os
import re
import socket
import string
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import NamedTuple, Optional, Union

REGISTRY_TIMEOUT_SECONDS = 10.0
SECOND_TRY_SECONDS = 1.0  # the pause before a registry that could not be read is asked once more
# A headless run builds nothing when a registry that could not be read in one of these ways comes before the pick, or when
# there is no pick: "dropped", "error" and "timeout" are the ways. See halts_headless.
HEADLESS_HALTS = ("dropped",)
# What a module path's host gets: the time for its whole answer, redirects included, and the most that is read of it.
MODULE_ANSWER_SECONDS = 10.0
MODULE_ANSWER_BYTES = 1_000_000
MODULE_REDIRECTS = 10
USER_AGENT = "skf-resolve-package/1.0 (+https://github.com/armelhbobdad/bmad-module-skill-forge)"

KINDS = ("github", "package", "registry-page", "other-host", "local-path", "unparsed")
REGISTRIES = ("npm", "pypi", "crates")
STATUSES = ("ok", "ambiguous", "fallthrough")
EXIT_CODES = {"ok": 0, "fallthrough": 1, "ambiguous": 3}
COMMANDS = ("parse-target", "resolve", "ask-module-host")
LANGUAGE_REGISTRIES = {"javascript": "npm", "typescript": "npm", "js": "npm", "ts": "npm",
                       "python": "pypi", "py": "pypi", "rust": "crates"}
# Words that mark a description rather than a list of targets: every word of
# "I want a skill that helps with onboarding" parses as a package name, so an
# input holding one of these (in any letter case) is never read as several
# targets.
PROSE_WORDS = frozenset(
    "a an the and or but of for to in on at by with from about into i me my we us our you your it its this that "
    "these those which what how is are be can could should would will want need please skill skills workflow "
    "workflows agent agents".split())
# PyPI project_urls labels that name the repository, in the order they are
# read, as PEP 753 normalizes them; the homepage comes last.
PYPI_SOURCE_LABELS = ("source", "sourcecode", "repository", "github")
# Hosts of code, whose address with an owner and a name is a repository also where an entry gives it as the homepage.
CODE_HOSTS = ("gitlab.com", "bitbucket.org", "codeberg.org", "git.sr.ht", "gitee.com")

# skf-github-probe.py loads this file to read --repo with github_target:
# keep that name and what it takes and returns.

# A github.com URL: scheme URLs (userinfo, and a port or the scp-like `:`
# after the host, allowed), the scp-like ssh form with any user or none
# (GitHub gives `org-<id>@github.com:` to an organization that signs its
# members' SSH keys) and a URL without a scheme. ssh.github.com is GitHub's
# SSH host for a network that closes port 22. Without a scheme, a number
# after `github.com:` is a port when exactly an owner and a repository follow
# it (_PAIR). Otherwise it is the owner: with a path after the repository only
# behind `git@github.com:`, while the other forms then name no repository.
# Host names are ASCII. The path is split by _github_location.
_PAIR = r"[^/?#\s]+/[^/?#\s]+/?$"
_GITHUB_URL_RE = re.compile(
    r"^(?:(?:https?|git|ssh)://(?:[^@/\s]+@)?(?:(?:www|ssh)\.)?github\.com(?::\d+)?[/:]"
    rf"|git@github\.com:(?:\d+/(?={_PAIR}))?"
    rf"|(?:[^@/:\s]+@)?(?:(?:www|ssh)\.)?github\.com:(?:\d+/(?={_PAIR})|(?!\d+/+[^/]+/+[^/]))"
    r"|(?:www\.)?github\.com/)"
    r"(?P<path>\S*)$",
    re.IGNORECASE | re.ASCII,
)
_GITHUB_HOSTS = frozenset({"github.com", "www.github.com", "ssh.github.com"})
# A GitHub owner or repository name: letters, digits, `-`, `_` and `.`,
# with at least one letter or digit.
_NAME_RE = re.compile(r"^(?=.*[A-Za-z0-9])[A-Za-z0-9_.-]+$")
# `<owner>/<repo>`, a slash after it or none: a GitHub owner has no dot, so `<host>/<path>` never matches.
_SHORTHAND_RE = re.compile(r"^(?P<owner>[A-Za-z0-9][A-Za-z0-9_-]*)/(?P<repo>[A-Za-z0-9_.-]+)/?$")
# A version starts with a digit, or with `v` and a digit; npm's dist-tags
# (`latest`, `canary`) start with a letter.
_VERSION_RE = re.compile(r"^[vV]?[0-9][A-Za-z0-9._+-]*$")
_DIST_TAG_RE = re.compile(r"^[A-Za-z][A-Za-z0-9._-]*$")
_PACKAGE_RE = re.compile(r"^(?:@(?P<scope>[A-Za-z0-9][A-Za-z0-9._-]*)/)?[A-Za-z0-9][A-Za-z0-9._-]*$")
_PYPI_PIN_RE = re.compile(r"^(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?==(?P<version>.*)$")
_SCHEME_RE = re.compile(r"^(?P<scheme>[A-Za-z][A-Za-z0-9+.-]*)://")
_SCP_RE = re.compile(r"^[^@/\s:]+@(?P<host>[^:/\s]+):")
_HOST_RE = re.compile(r"^(?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+[A-Za-z]{2,}(?::\d+)?$")
_DRIVE_RE = re.compile(r"^[A-Za-z]:[\\/]")
# What a shell still reads inside quotes: a quote (PowerShell takes the curly ones too), a backtick, a `$`, a
# `\` and an ASCII control character. A step types a ref and a folder into its commands, so neither may hold one.
_SHELL_ACTIVE_RE = re.compile(r"[\"'`$\\\x00-\x1f\x7f\u2018-\u201f]")

_SHORTCUT_HOSTS = {"gitlab:": "gitlab.com", "bitbucket:": "bitbucket.org"}
_PAIRS = {'"': '"', "'": "'", "`": "`", "<": ">"}
_NPM_HOSTS = frozenset({"npmjs.com", "www.npmjs.com", "npmjs.org", "www.npmjs.org"})
_PYPI_HOSTS = frozenset({"pypi.org", "www.pypi.org"})
_CRATES_HOSTS = frozenset({"crates.io", "www.crates.io"})
_REGISTRY_HOSTS = _NPM_HOSTS | _PYPI_HOSTS | _CRATES_HOSTS | {"pypi.python.org"}

# GitHub's own, and the registries' and docs.rs, which hold packages: no address there, or below, is a repository on
# another host.
_NO_OTHER_HOST = ("github.com", "github.io", "githubusercontent.com", "git.io", "npmjs.com", "npmjs.org", "pypi.org",
                  "pypi.python.org", "pythonhosted.org", "crates.io", "docs.rs")
# The scheme of a repository's address, less `git+`.
_REPOSITORY_SCHEME_RE = re.compile(r"(?:(?:hg|svn)\+)?(?:https?|ssh)|git|svn", re.IGNORECASE)
_IPV4_RE = re.compile(r"(?:[0-9]{1,3}\.){3}[0-9]{1,3}")
# A host name as a browser asks for it: the last label holds letters alone, or stands for letters outside ASCII.
_ASKED_HOST_RE = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+(?:[a-z]{2,}|xn--[a-z0-9-]*[a-z0-9])")
# What the pages of a repository name in a query: cgit, gitweb, ViewVC, Gitblit and their like.
PAGE_PARAMETERS = frozenset({"p", "a", "url", "h", "id", "ref", "path", "project", "x", "b", "hb", "f", "r", "root",
                             "repo"})
# The first part of a github.com page that is no owner's.
_GITHUB_PAGES = frozenset({"sponsors", "orgs", "users", "apps", "marketplace", "topics", "features", "settings"})
# A login before the host of an address, with a port or none after it.
_LOGIN_RE = re.compile(r"((?:[a-z][a-z0-9+.-]*://)?)[^/]*@([^/@:]*)(?=(?::[0-9]*)?(?:/|$))", re.IGNORECASE)

_GO_PAGES_HOSTS = frozenset({"pkg.go.dev", "godoc.org"})
# One part of a Go module path after its host: what `go` allows there, and never dots alone.
_MODULE_PART_RE = re.compile(r"(?!\.+$)[A-Za-z0-9._~+-]+")
_GO_REPOSITORY_RE = re.compile(r"https://go\.googlesource\.com/([^/?#]+)/?")
# The version Go writes for a commit that has no tag, `v0.0.0-20240119083558-1b970713d09a`.
_GO_COMMIT_RE = re.compile(r".*[.-]\d{14}-[0-9a-f]{12}")
# The part a module's path ends in from its second major version on.
_GO_MAJOR_RE = re.compile(r"v(?:[2-9]|[1-9][0-9]+)")
# A folder named for the version of an API, which many packages share: `v3`, `v1beta1`, `apiv1p1beta1`, `v1.24.0`.
_API_VERSION_RE = re.compile(r"(?:api)?v[0-9]+(?:p[0-9]+)?(?:(?:alpha|beta)[0-9]*)?(?:\.(?:[0-9]+|alpha|beta))*")


# --------------------------------------------------------------------------
# GitHub URLs
# --------------------------------------------------------------------------


def _clean_subdir(value) -> Optional[str]:
    """A repository-relative folder as `a/b`, or None when empty, leaving the repository or holding a character
    a shell reads inside quotes."""
    if not isinstance(value, str):
        return None
    parts = [p for p in value.replace("\\", "/").split("/") if p and p != "."]
    if not parts or ".." in parts or _SHELL_ACTIVE_RE.search("/".join(parts)):
        return None
    return "/".join(parts)


def _github_location(text: str) -> Optional[dict]:
    """owner, repo, ref and subdir of a github.com repository URL, else None.

    ref and subdir come from a `/tree/<ref>/<folder>` tail; any other tail,
    a query and a fragment are dropped. The ref is as the URL gives it, with
    no check: _parse_shape, the one caller that hands it on, refuses one that
    holds a character a shell reads inside quotes.
    """
    if not text or not isinstance(text, str):
        return None
    s = text.strip()
    if s[:7].lower() == "github:":  # npm's shortcut: github:<owner>/<repo>
        s = "github.com/" + s[7:]
    if s[:4].lower() == "git+":
        s = s[4:]
    m = _GITHUB_URL_RE.match(s)
    if not m:
        return None
    path = re.split(r"[?#]", m.group("path"), maxsplit=1)[0]
    parts = [urllib.parse.unquote(p) for p in path.split("/") if p]
    if len(parts) < 2:
        return None
    owner, repo = parts[0], parts[1]
    if repo.lower().endswith(".git"):
        repo = repo[: -len(".git")]
    if not all(_NAME_RE.fullmatch(p) for p in (owner, repo)) or owner.startswith("-"):
        return None
    ref = subdir = None
    tail = parts[2:]
    if len(tail) >= 2 and tail[0] == "tree":
        ref, subdir = tail[1], _clean_subdir("/".join(tail[2:]))
    return {"owner": owner, "repo": repo, "ref": ref, "subdir": subdir}


def github_target(text: str) -> Optional[dict]:
    """_github_location of a github.com URL or of `<owner>/<repo>`, else None."""
    loc = _github_location(text)
    if loc is None and isinstance(text, str) and _SHORTHAND_RE.fullmatch(text.strip()):
        loc = _github_location(f"github.com/{text.strip()}")
    return loc


def parse_github_url(url: str) -> Optional[tuple[str, str, str]]:
    """Parse a GitHub URL/string into (canonical_url, owner, repo).

    Handles the variants registries actually emit, dotted repository names
    (`vercel/next.js`) included:
      - https://github.com/owner/repo
      - http://github.com/owner/repo
      - github.com/owner/repo
      - git+https://github.com/owner/repo.git
      - git://github.com/owner/repo.git, ssh://git@github.com/owner/repo.git
      - git@github.com:owner/repo.git, ssh://git@github.com:owner/repo.git
      - org-123@github.com:owner/repo.git, github.com:owner/repo.git
      - ssh://git@ssh.github.com:443/owner/repo.git
      - github:owner/repo (npm shortcut)
      - any of these with a `/tree/<ref>/<folder>` or other path, a query
        or a fragment after the repository
    """
    loc = _github_location(url)
    if loc is None:
        return None
    owner, repo = loc["owner"], loc["repo"]
    return f"https://github.com/{owner}/{repo}", owner, repo


def _github_found(url: str, directory=None) -> Optional[tuple[str, str, str, Optional[str]]]:
    """(canonical_url, owner, repo, source_subdir) of a registry's repository URL, else None."""
    loc = _github_location(url)
    if loc is None:
        return None
    owner, repo = loc["owner"], loc["repo"]
    return f"https://github.com/{owner}/{repo}", owner, repo, _clean_subdir(directory) or loc["subdir"]


# --------------------------------------------------------------------------
# Targets
# --------------------------------------------------------------------------


# Keep identical to _kebab in skf-skill-inventory.py (tests/bmod-skf/test_skf_resolve_package.py
# pins the copy): the inventory derives a skill's name with it.
def _kebab(segment) -> str:
    """Kebab-case, lowercase a single name segment (the skill-name rule).

    Lowercase, drop a trailing ``.git``, collapse every run of non-alphanumeric
    characters to a single hyphen, and strip leading / trailing hyphens.
    """
    s = str(segment).strip().lower()
    if s.endswith(".git"):
        s = s[:-4]
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-")


def _split_at(text: str, word_re: re.Pattern) -> tuple[str, Optional[str]]:
    """(before, after) the last `@` (not a leading one) when word_re matches what follows it, else (text, None)."""
    at = text.rfind("@")
    if at > 0 and word_re.fullmatch(text[at + 1:]):
        return text[:at], text[at + 1:]
    return text, None


def _is_local_path(text: str) -> bool:
    return (text.startswith((".", "/", "\\", "~")) or bool(_DRIVE_RE.match(text))
            or text[:7].lower() == "file://")


def _on_disk(text: str) -> bool:
    """True when `text` names an existing file or folder, relative to the working folder, `~` expanded."""
    path = text[7:] if text[:7].lower() == "file://" else text
    return os.path.exists(os.path.expanduser(path))  # False for a name the OS refuses


def _url_host(text: str) -> Optional[tuple[str, str]]:
    """(host, path) of a URL-like target, else None."""
    m = _SCHEME_RE.match(text)
    if m:
        authority, _, path = text[m.end():].partition("/")
        host = authority.rpartition("@")[2].split(":")[0]
        return (host.lower(), path) if host else None
    m = _SCP_RE.match(text)
    if m:
        return m.group("host").lower(), text[m.end():]
    first, sep, path = text.partition("/")
    if sep and _HOST_RE.fullmatch(first):
        return first.split(":")[0].lower(), path
    return None


def _registry_page(host: str, path: str) -> Optional[tuple[str, str, Optional[str]]]:
    """(registry, package_name, version) of an npm, PyPI or crates.io package page, else None."""
    parts = [urllib.parse.unquote(p) for p in re.split(r"[?#]", path, maxsplit=1)[0].split("/") if p]
    if host in _NPM_HOSTS and len(parts) >= 2 and parts[0] == "package":
        take = 3 if parts[1].startswith("@") else 2
        name, rest = "/".join(parts[1:take]), parts[take:]
        version = rest[1] if len(rest) >= 2 and rest[0] == "v" else None
        registry = "npm"
    elif len(parts) >= 2 and ((host in _PYPI_HOSTS and parts[0] == "project")
                              or (host == "pypi.python.org" and parts[0] == "pypi")):
        name, version, registry = parts[1], (parts[2] if len(parts) >= 3 else None), "pypi"
    elif host in _CRATES_HOSTS and len(parts) >= 2 and parts[0] == "crates":
        name, version, registry = parts[1], (parts[2] if len(parts) >= 3 else None), "crates"
    else:
        return None
    m = _PACKAGE_RE.fullmatch(name)
    if not m or (m.group("scope") and registry != "npm"):
        return None
    if version is not None and not _VERSION_RE.fullmatch(version):
        version = None
    return registry, name, version


def parse_target(text: str, local_first: bool = False) -> dict:
    """Split a quick-skill target into its kind and parts (see the module docstring)."""
    out = _parse_shape(text, local_first)
    if out["kind"] == "unparsed":
        out["targets"] = _several_targets(out["input"])
    return out


def _several_targets(raw: str) -> Optional[list[str]]:
    """The words of an unparsed input that names two or more package or github targets, else None."""
    words = [word for word in re.split(r"[\s,]+", raw) if word]
    if len(words) < 2 or any(word.lower() in PROSE_WORDS for word in words):
        return None
    if all(_parse_shape(word)["kind"] in ("package", "github") for word in words):
        return words
    return None


def _parse_shape(text: str, local_first: bool = False) -> dict:
    """parse_target's result, `targets` left null."""
    raw = (text or "").strip()
    if len(raw) >= 2 and raw[0] in _PAIRS and raw[-1] == _PAIRS[raw[0]]:
        raw = raw[1:-1].strip()
    out = {"kind": "unparsed", "input": raw, "target_version": None, "dist_tag": None, "owner": None,
           "repo": None, "url": None, "ref": None, "subdir": None, "package_name": None, "registry": None,
           "skill_name": None, "host": None, "path": None, "targets": None, "refused_ref": None}
    if raw and local_first and _on_disk(raw):
        out.update(kind="local-path", path=raw[7:] if raw[:7].lower() == "file://" else raw)
        return out
    if not raw or any(ch.isspace() for ch in raw):
        return out
    if _is_local_path(raw):
        out.update(kind="local-path", path=raw[7:] if raw[:7].lower() == "file://" else raw)
        return out

    pin = _PYPI_PIN_RE.fullmatch(raw)
    if pin:
        if _VERSION_RE.fullmatch(pin.group("version")):
            out.update(kind="package", package_name=pin.group("name"), registry="pypi",
                       target_version=pin.group("version"), skill_name=_kebab(pin.group("name")))
        return out

    body, version = _split_at(raw, _VERSION_RE)
    loc = github_target(body)
    if loc is not None:
        if loc["ref"] and _SHELL_ACTIVE_RE.search(loc["ref"]):
            # Read without its ref, the URL would give the default branch in place of the one it names.
            out["refused_ref"] = loc["ref"]
            return out
        folder = (loc["subdir"] or "").rpartition("/")[2]
        out.update(kind="github", owner=loc["owner"], repo=loc["repo"], ref=loc["ref"], subdir=loc["subdir"],
                   url=f"https://github.com/{loc['owner']}/{loc['repo']}", target_version=version,
                   skill_name=_kebab(folder) or _kebab(loc["repo"]))
        return out

    for prefix, host in _SHORTCUT_HOSTS.items():
        if body[:len(prefix)].lower() == prefix:
            out.update(kind="other-host", host=host, url=body, target_version=version)
            return out
    located = _url_host(body)
    if located is not None:
        host, path = located
        if host in _GITHUB_HOSTS:
            return out  # a github.com URL that names no repository
        page = _registry_page(host, path)
        if page is not None:
            registry, name, page_version = page
            out.update(kind="registry-page", registry=registry, package_name=name,
                       target_version=version or page_version, skill_name=_kebab(name))
        elif host not in _REGISTRY_HOSTS:  # a registry page that names no package stays unparsed
            out.update(kind="other-host", host=host, url=body, target_version=version)
        return out

    dist_tag = None
    if version is None:  # `next@canary`: an npm dist-tag, which pins no version
        body, dist_tag = _split_at(body, _DIST_TAG_RE)
    m = _PACKAGE_RE.fullmatch(body)
    if m:
        out.update(kind="package", package_name=body, registry="npm" if m.group("scope") else None,
                   target_version=version, dist_tag=dist_tag, skill_name=_kebab(body))
    return out


# --------------------------------------------------------------------------
# Registries
# --------------------------------------------------------------------------


def _http_get_json(url: str, timeout: float) -> tuple[Optional[dict], str]:
    """Fetch JSON, once more after an error. Returns (payload_or_None, outcome).

    Outcome values:
      "ok"       valid JSON object returned
      "404"      HTTP 404 (package does not exist on this registry)
      "timeout"  socket / urlopen timed out
      "dropped"  the connection broke before a whole answer came, or what came is no HTTP
      "error"    any other transport / parse error

    Of two tries that give no answer the first one's outcome counts: a second that times out changes nothing.
    """
    first = _ask_once(url, timeout)
    if first[1] not in ("dropped", "error"):
        return first
    time.sleep(SECOND_TRY_SECONDS)
    second = _ask_once(url, timeout)
    return second if second[1] in ("ok", "404") else first


def _ask_once(url: str, timeout: float) -> tuple[Optional[dict], str]:
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            if isinstance(payload, dict):
                return payload, "ok"
            return None, "error"
    except urllib.error.HTTPError as e:
        return None, "404" if e.code == 404 else "error"
    except urllib.error.URLError as e:
        if isinstance(getattr(e, "reason", None), (socket.timeout, TimeoutError)):
            return None, "timeout"
        return None, "error"
    except (TimeoutError, socket.timeout):
        return None, "timeout"
    except ValueError:  # no JSON
        return None, "error"
    except (OSError, http.client.HTTPException):
        return None, "dropped"


# Each try_* returns (found, outcome): (canonical_url, owner, repo, source_subdir) for `ok`, an OtherHost or None for
# `no-github-link`, None for any other outcome. A folder comes only from a repository field, never from a homepage.


class OtherHost(NamedTuple):
    """A repository on a host that is not GitHub's, as a registry entry names it."""

    url: str
    host: str


Found = Union[tuple[str, str, str, Optional[str]], OtherHost, None]


def _asked_host(host: str) -> str:
    """A host name as a browser asks for it, `xn--...` for letters outside ASCII, or an IPv4 address, else ""."""
    host = host.removesuffix(".")
    try:
        name = host.encode("idna").decode("ascii").lower() if len(host) <= 253 else ""
    except UnicodeError:
        return ""
    return name if _ASKED_HOST_RE.fullmatch(name) or _IPV4_RE.fullmatch(name) else ""


def _without_secret(address: str) -> str:
    """An address less the login before its own host, else less the `<user>:<secret>@` that stands after it.

    A secret can hold a `/` and an `@`, so the latter ends at the last `@` before a host, else at the last `@`.
    """
    login = _LOGIN_RE.match(address)
    if login and _asked_host(login.group(2)):
        return login.group(1) + address[login.start(2):]
    ends = [match.start() for match in re.finditer(r"@([^/:@]*)", address) if _asked_host(match.group(1))]
    end = ends[-1] if ends else address.rfind("@")
    colon = re.search(r":(?!//|[0-9]+/)", address[:max(end, 0)])  # not a scheme's, nor a port's
    if not colon:
        return address
    return address[:address.rfind("/", 0, colon.start()) + 1] + address[end + 1:]


def _without_second_login(address: str) -> str:
    """An address less a `<user>:<secret>@` behind its host and port: up to the last `@` before a host, else behind a
    scheme or within one part of the path. Else the `:` belongs to a path (`src/main:packages/@acme/ui`)."""
    authority = re.match(r"(?:[a-z][a-z0-9+.-]*://)?[^/]*/", address, re.IGNORECASE)
    if not authority:
        return address
    own, path = authority.group(), address[authority.end():]
    ends = [match.start() for match in re.finditer(r"@([^/:@]*)", path) if _asked_host(match.group(1))]
    colon = re.search(r":(?![0-9]*/)", path[:ends[-1]]) if ends else None  # not a scheme's, nor a port's
    if colon:
        path = path[:path.rfind("/", 0, colon.start()) + 1] + path[ends[-1] + 1:]
    last = path.rfind("@") + 1  # no pattern looks for an `@` behind the last one, which would take long
    path = re.sub(r"(?<=://)[^/:@]*:(?![0-9]*/)[^@]*@(?:[^/@]*@)*", "", path[:last]) + path[last:]
    return own + re.sub(r"(^|/)[^/:]*:[^/]*@", r"\1", path)


def _page_part(tail: str) -> str:
    """The query and fragment of an address when they only say which page it is, else "" (see the module docstring)."""
    query, _, fragment = tail.partition("#")
    parameters = [part.partition("=") for part in re.split("[&;]", query[1:])] if query else []
    plain = (all(name in PAGE_PARAMETERS
                 and not re.search("[?&=:]" if name == "root" else "[?&=]", urllib.parse.unquote(value))
                 for name, _, value in parameters)
             and not re.search("[=:]", urllib.parse.unquote(fragment)))
    return tail if plain and "@" not in urllib.parse.unquote(tail) else ""


def _other_host(address, homepage: bool = False) -> Optional[OtherHost]:
    """The repository on another host an entry's address names, else None (see the module docstring)."""
    if not isinstance(address, str):
        return None
    text = address.strip()
    if text[:4].lower() == "git+":
        text = text[4:]
    for prefix, shortcut in _SHORTCUT_HOSTS.items():
        if text[:len(prefix)].lower() == prefix:
            text = f"https://{shortcut}/" + re.sub(r"^[^/]*@", "", text[len(prefix):])
    bare = re.split(r"[?#]", text, maxsplit=1)[0]
    page = _page_part(text[len(bare):])
    scp = _SCP_RE.match(bare)
    bare = scp.group() + _without_secret(f"/{bare[scp.end():]}")[1:] if scp else _without_secret(bare)
    scheme = _SCHEME_RE.match(bare)
    host = (_url_host(f"https://{bare}" if re.match(r"[^/:@]+(?::[0-9]+)?/", bare) else bare) or ("",))[0]
    bare = re.sub(r"^([a-z][a-z0-9+.-]*://)[^/]*@|^(?!git@)[^@/\s:]+@(?=[^:/\s]+:)", r"\1", bare, flags=re.IGNORECASE)
    # After the host comes a port, or a `:` that takes the place of the first `/`.
    path = re.sub(r"^:(?:[0-9]*(?=/|$))?", "", bare.lower().partition(host)[2] if host else "")
    parts = [part for part in path.split("/") if part]
    asked = _asked_host(host)
    on_code_host = asked.removeprefix("www.") in CODE_HOSTS
    if ((scheme and not _REPOSITORY_SCHEME_RE.fullmatch(scheme.group("scheme")))
            or not asked or any(f".{asked}".endswith(f".{domain}") for domain in _NO_OTHER_HOST)
            or len(parts) < (2 if on_code_host else 1) or (homepage and not on_code_host)):
        return None
    # Which host and repository it names is settled: only what is shown loses a second login.
    bare = _without_second_login(bare)
    return OtherHost(urllib.parse.quote(bare + page, safe="%/:?#@+=,~&;", errors="replace"), host.removesuffix("."))


def _first_other_host(candidates) -> Optional[OtherHost]:
    """The first of (address, is a repository field) that names a repository on another host, else None."""
    return next((other for address, is_repository in candidates
                 if (other := _other_host(address, homepage=not is_repository))), None)


def try_npm(package_name: str, timeout: float) -> tuple[Found, str]:
    """Try the npm registry. Returns (found, outcome)."""
    encoded = urllib.parse.quote(package_name, safe="@")
    url = f"https://registry.npmjs.org/{encoded}"
    payload, outcome = _http_get_json(url, timeout)
    if payload is None:
        return None, outcome
    candidates: list[tuple[str, Optional[str], bool]] = []  # (url, directory, repository field)
    repo = payload.get("repository")
    if isinstance(repo, dict) and isinstance(repo.get("url"), str):
        candidates.append((repo["url"], repo.get("directory"), True))
    elif isinstance(repo, str):
        candidates.append((repo, None, True))
    homepage = payload.get("homepage")
    if isinstance(homepage, str):
        candidates.append((homepage, None, False))
    for c, directory, is_repository in candidates:
        found = _github_found(c, directory)
        if found:
            return (found if is_repository else (*found[:3], None)), "ok"
    return _first_other_host((c, is_repository) for c, _, is_repository in candidates), "no-github-link"


def _pypi_label(key: str) -> str:
    """A project_urls label as PEP 753 normalizes it: punctuation and whitespace removed, lower case."""
    return "".join(ch for ch in key if ch not in string.punctuation and not ch.isspace()).lower()


def try_pypi(package_name: str, timeout: float) -> tuple[Found, str]:
    """Try the PyPI registry. Returns (found, outcome)."""
    encoded = urllib.parse.quote(package_name, safe="")
    url = f"https://pypi.org/pypi/{encoded}/json"
    payload, outcome = _http_get_json(url, timeout)
    if payload is None:
        return None, outcome
    info = payload.get("info") or {}
    candidates: list[tuple[str, bool]] = []  # (url, repository field)
    project_urls = info.get("project_urls") or {}
    labels: dict[str, str] = {}  # normalized label -> the first URL under it
    if isinstance(project_urls, dict):
        for key, v in project_urls.items():
            if isinstance(key, str) and isinstance(v, str):
                labels.setdefault(_pypi_label(key), v)
    for label in (*PYPI_SOURCE_LABELS, "homepage"):
        if label in labels:
            candidates.append((labels[label], label != "homepage"))
    home_page = info.get("home_page")
    if isinstance(home_page, str):
        candidates.append((home_page, False))
    for c, is_repository in candidates:
        found = _github_found(c)
        if found:
            return (found if is_repository else (*found[:3], None)), "ok"
    others = project_urls.values() if isinstance(project_urls, dict) else ()
    if any((found := _github_found(v)) and found[1].lower() not in _GITHUB_PAGES for v in others):
        others = ()
    return _first_other_host([*candidates, *((v, False) for v in others)]), "no-github-link"


def try_crates(package_name: str, timeout: float) -> tuple[Found, str]:
    """Try the crates.io registry. Returns (found, outcome)."""
    encoded = urllib.parse.quote(package_name, safe="")
    url = f"https://crates.io/api/v1/crates/{encoded}"
    payload, outcome = _http_get_json(url, timeout)
    if payload is None:
        return None, outcome
    crate = payload.get("crate") or {}
    for key in ("repository", "homepage"):
        v = crate.get(key)
        if isinstance(v, str):
            found = _github_found(v)
            if found:
                return (found if key == "repository" else (*found[:3], None)), "ok"
    named = [(crate.get(key), key == "repository") for key in ("repository", "homepage")]
    return _first_other_host(named), "no-github-link"


_RESOLVER_NAMES: tuple[tuple[str, str], ...] = (
    ("npm", "try_npm"),
    ("pypi", "try_pypi"),
    ("crates", "try_crates"),
)


# How the also_found_in warning names a registry that gave no repository.
_NO_REPOSITORY = {"no-github-link": "no GitHub repository", "error": "could not be read"}


def _also_found(entry: dict) -> str:
    """How the also_found_in warning names one other registry and what it gave."""
    other = entry["other_host"]
    gave = entry["resolved_url"] or (f"{other['url']}, not on GitHub" if other else _NO_REPOSITORY[entry["outcome"]])
    return f"{entry['registry']} ({gave})"


def _pick_warning(package_name: str, registry_used: str, url: str, also: list[dict], silent: list[str]) -> Optional[str]:
    """The one line a run that keeps the pick records as a warning: the other registries that answered for the name
    (`also`) and those that timed out (`silent`). None when there are neither."""
    if not also and not silent:
        return None
    said = [f"{package_name} resolved on {registry_used} ({url})"]
    if also:
        said.append("also on " + ", ".join(map(_also_found, also)))
    if silent:
        said.append(f"{' and '.join(silent)} did not answer in time and may hold that name too")
    return f"{'also_found_in' if also else 'registry_not_read'}: {'; '.join(said)}"


def resolve_package(package_name: str, timeout: float = REGISTRY_TIMEOUT_SECONDS,
                    registry: Optional[str] = None, language: Optional[str] = None) -> dict:
    """Ask every registry of the chain, or only `registry` or the language's (see the module docstring)."""
    registry = registry or LANGUAGE_REGISTRIES.get((language or "").strip().lower())
    registries_tried: list[str] = []
    outcomes: dict[str, str] = {}
    found: dict[str, tuple[str, str, str, Optional[str]]] = {}
    elsewhere: dict[str, OtherHost] = {}

    # Dynamic lookup so test code can monkeypatch try_npm / try_pypi / try_crates
    # without re-binding entries in a module-level tuple of function refs.
    for name, fn_name in _RESOLVER_NAMES:
        if registry is not None and name != registry:
            continue
        registries_tried.append(name)
        result, outcomes[name] = globals()[fn_name](package_name, timeout)
        if isinstance(result, OtherHost):
            elsewhere[name] = result
        elif result is not None:
            found[name] = result
    picked = next((n for n in registries_tried if n in found), None)
    # The registries that come before the pick and could not be read: one of them may hold the name for another project.
    before = registries_tried if picked is None else registries_tried[:registries_tried.index(picked)]
    unread = [n for n in before if outcomes[n] in ("dropped", "error", "timeout")]
    halts_headless = [n for n in unread if outcomes[n] in HEADLESS_HALTS]
    outcomes = {n: "error" if outcome == "dropped" else outcome for n, outcome in outcomes.items()}
    name_found_in = [n for n in registries_tried if outcomes[n] not in ("404", "timeout")]
    if picked is None:
        first = next(iter(elsewhere), None)
        return {
            "status": "fallthrough",
            "package_name": package_name,
            "other_host": {"registry": first, **elsewhere[first]._asdict()} if first else None,
            "halts_headless": halts_headless,
            "name_found_in": name_found_in,
            "registries_tried": registries_tried,
            "registry_outcomes": {**outcomes, **dict.fromkeys(elsewhere, "other-host")},
        }
    url, owner, repo, subdir = found[picked]
    also = []
    for name in name_found_in:
        if name != picked:
            other = found.get(name) or (None, None, None, None)
            also.append({"registry": name, "outcome": outcomes[name], "resolved_url": other[0],
                         "repo_owner": other[1], "repo_name": other[2], "source_subdir": other[3],
                         "other_host": elsewhere[name]._asdict() if name in elsewhere else None})
    return {
        "status": "ambiguous" if also or unread else "ok",
        "package_name": package_name,
        "resolved_url": url,
        "repo_owner": owner,
        "repo_name": repo,
        "skill_name": _kebab(package_name),
        "registry_used": picked,
        "source_subdir": subdir,
        "also_found_in": also,
        "warning": _pick_warning(package_name, picked, url, also,
                                 [n for n in registries_tried if outcomes[n] == "timeout"]),
        "halts_headless": halts_headless,
        "name_found_in": name_found_in,
        "registries_tried": registries_tried,
        "registry_outcomes": outcomes,
    }


# --------------------------------------------------------------------------
# Go module paths
# --------------------------------------------------------------------------


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect comes back as an answer, for _module_page to follow or refuse."""

    def redirect_request(self, *args, **kwargs):
        return None


class _ModuleTags(html.parser.HTMLParser):
    """The go-import and go-source tags of a page, as (name, the words of its content).

    `ended` is set at `</head>` or `<body>`, where `go` stops reading too.
    """

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags: list[tuple[str, list[str]]] = []
        self.ended = False

    def handle_starttag(self, tag, attrs):
        if tag == "body":
            self.ended = True
        elif tag == "meta" and not self.ended:
            given = dict(reversed(attrs))  # of two attributes with one name, the first counts
            if given.get("name") in ("go-import", "go-source"):
                self.tags.append((given["name"], (given.get("content") or "").split()))

    def handle_endtag(self, tag):
        if tag == "head":
            self.ended = True


def _module_opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(_NoRedirect)


def _module_page(url: str, until: float) -> list[tuple[str, list[str]]]:
    """The tags of the page at `url`, read before the clock reaches `until`.

    Raises when the page, or one it redirects to, is not https, or does not come whole within the limits.
    """
    opener = _module_opener()
    for _ in range(MODULE_REDIRECTS + 1):
        if urllib.parse.urlsplit(url).scheme != "https":
            raise ValueError("not https")
        request = urllib.request.Request(url, headers={"Accept": "text/html", "User-Agent": USER_AGENT})
        try:
            answer = opener.open(request, timeout=max(until - time.monotonic(), 0.01))
        except urllib.error.HTTPError as exc:  # a redirect, or a status such as 404, whose page can hold the tags
            answer = exc
        with answer:
            location = answer.headers.get("Location")
            if answer.code in (301, 302, 303, 307, 308) and location:
                url = urllib.parse.urljoin(url, location)
                continue
            return _page_tags(answer, until)
    raise ValueError("too many redirects")


def _page_tags(answer, until: float) -> list[tuple[str, list[str]]]:
    """The tags of an open answer, parsed once, whole: some versions of html.parser lose a tag they get in pieces."""
    if (answer.headers.get("Content-Encoding") or "identity").strip().lower() != "identity":
        raise ValueError("a compressed page")
    # read1 gives a short body without a word: compare it with the length the host stated.
    stated = None if answer.headers.get("Transfer-Encoding") else answer.headers.get("Content-Length")
    body = bytearray()
    while len(body) <= MODULE_ANSWER_BYTES:
        if time.monotonic() > until:
            raise TimeoutError("no whole answer in time")
        chunk = answer.read1(65536)
        if not chunk:
            if stated is not None and len(body) < int(stated):
                raise http.client.IncompleteRead(b"", int(stated) - len(body))
            break
        body += chunk
    page = _ModuleTags()
    page.feed(body.decode("utf-8", errors="replace"))
    if len(body) > MODULE_ANSWER_BYTES and not page.ended:
        raise ValueError("the head is too large")
    return page.tags


def _ask_host(path: str) -> Optional[list[tuple[str, list[str]]]]:
    """The tags the host of a module path answers with, or None for no whole answer in time.

    The request runs in a thread of its own: a socket's time limit holds for one read, and none covers the name
    lookup or an answer's headers.
    """
    until = time.monotonic() + MODULE_ANSWER_SECONDS
    answers: list = []

    def ask():
        try:
            answers.append(_module_page(f"https://{path}?go-get=1", until))
        except (OSError, http.client.HTTPException, ValueError, AssertionError):
            pass  # AssertionError: older versions of html.parser raise it for a malformed declaration

    asking = threading.Thread(target=ask, daemon=True)
    asking.start()
    asking.join(MODULE_ANSWER_SECONDS)
    return answers[0] if answers else None


def _github_url(url: str) -> Optional[str]:
    """https://github.com/<owner>/<repo> of a URL a tag names, else None."""
    location = _github_location(url) if _SCHEME_RE.match(url) else None
    return f"https://github.com/{location['owner']}/{location['repo']}" if location else None


def _folder_skill_name(folder: Optional[str], repo: str) -> str:
    """The skill name of a package's folder, `client-v3` for `client/v3`, else the repository's."""
    parts = (folder or "").split("/")
    take = 2 if _API_VERSION_RE.fullmatch(parts[-1]) else 1
    return _kebab("/".join(parts[-take:]) if len(parts) >= take else "") or _kebab(repo)


def _named_repository(path: str, tags: list[tuple[str, list[str]]]) -> Optional[tuple[str, str, str]]:
    """What the tags name for a module path (see the module docstring), else None.

    Returns (the GitHub repository's URL, the prefix the tag gives it for, the folder a go-import tag names or "").
    """
    held = [(name, words) for name, words in tags
            if len(words) in ((3, 4) if name == "go-import" else (4,)) and words[1] != "mod"
            and f"{path}/".startswith(f"{words[0]}/")]
    prefix = path[:max((len(words[0]) for _, words in held), default=0)]
    imports: list[tuple[str, Optional[str], str]] = []  # (what a tag names, its repository on GitHub, the folder)
    sources: list[tuple[str, Optional[str], str]] = []
    mirror = None
    for name, words in held:
        if words[0] != prefix:
            continue
        if name == "go-import":
            github = _github_url(words[2]) if words[1] == "git" else None
            imports.append((github or words[2], github, "".join(words[3:])))
            hop = _GO_REPOSITORY_RE.fullmatch(words[2]) if words[1] == "git" else None
            if hop and prefix == f"golang.org/x/{hop.group(1)}":
                mirror = (f"https://github.com/golang/{hop.group(1)}", prefix, "".join(words[3:]))
        else:
            github = _github_url(words[1]) or _github_url(words[2])
            if github or words[1] != "_":  # `_` stands for no home
                sources.append((github or words[1], github, ""))
    for kind in (imports, sources):
        if len({re.sub(r"(?:\.git)?/*$", "", named.lower()) for named, _, _ in kind}) > 1:
            return None
        for _, github, folder in kind:
            if github:
                return github, prefix, folder
    return mirror


class ModulePath(NamedTuple):
    """A module path as a target gives it. `module` is the part before the `@` of a page that names a package after its
    version, else None: before a version at the end, a package's path can stand too."""

    path: str
    module: Optional[str]
    version: Optional[str]
    query: Optional[str]
    incompatible: bool  # the version had `+incompatible`, which only a module at the root of its repository can have


def _module_path(parsed: dict) -> Optional[ModulePath]:
    """The module path of a parsed target, else None."""
    if parsed["kind"] != "other-host":
        return None
    text, version, query, package = parsed["url"], parsed["target_version"], None, ""
    incompatible = (version or "").endswith("+incompatible")
    if parsed["host"].removeprefix("www.") in _GO_PAGES_HOSTS:
        text, at, shown = re.split(r"[?#]", _url_host(text)[1], maxsplit=1)[0].partition("@")
        word, _, package = shown.partition("/")
        incompatible = incompatible or word.endswith("+incompatible")
        word = word.removesuffix("+incompatible")
        if at:
            pins = bool(_VERSION_RE.fullmatch(word))
            if version is not None or not (pins or _DIST_TAG_RE.fullmatch(word)):
                return None
            version, query = (word, None) if pins and not _GO_COMMIT_RE.fullmatch(word) else (None, word)
    else:
        text, query = _split_at(text, _DIST_TAG_RE)
        if query and _VERSION_RE.fullmatch(query):
            return None  # a version parse-target did not read: never drop it
    host, _, rest = f"{text}/{package}".rstrip("/").partition("/")
    if (not _HOST_RE.fullmatch(host) or ":" in host
            or not all(_MODULE_PART_RE.fullmatch(part) for part in rest.split("/") if rest)):
        return None
    path = f"{host.lower()}/{rest}".rstrip("/")
    module = path[:len(text.rstrip("/"))] if package.strip("/") else None
    return ModulePath(path, module, version and version.removesuffix("+incompatible"), query, incompatible)


def ask_module_host(text: str) -> dict:
    """Take a target's GitHub repository from the host of its module path (see the module docstring)."""
    asked = _module_path(parse_target(text))
    out = dict.fromkeys(("status", "module_path", "resolved_url", "repo_owner", "repo_name", "subdir", "skill_name",
                         "fallbacks", "target_version", "version_tag", "version_tags", "needs_go_mod",
                         "version_tag_required", "version_query", "warning", "reason"))
    out.update(status="none", fallbacks=[], version_tags=[], needs_go_mod={}, version_tag_required=False)
    if asked is None:
        out["reason"] = "not-a-module-path"
        return out
    out.update(module_path=asked.path, target_version=asked.version, version_query=asked.query)
    module = asked.module or asked.path
    parts = module.split("/")
    if parts[0] in _GITHUB_HOSTS:
        url = _github_url(f"https://{module}")
        found = (url, "/".join(parts[:3]), "") if url else None
    else:
        tags = _ask_host(module)
        if tags is None:
            out["reason"] = "no-answer"
            return out
        found = _named_repository(module, tags)
    if found is None:
        out["reason"] = "no-github-repository"
        return out
    url, prefix, folder = found
    owner, repo = url.split("/")[-2:]
    below, of_module = (path[len(prefix):].strip("/").split("/") for path in (asked.path, module))
    # A module's path ends in `/v<N>` from its version 2 on. Where the module is not known, any such part of the path
    # can be its end, and with a version only one of the version's own number.
    number = "v" + re.match(r"[vV]?([0-9]+)", asked.version).group(1) if asked.version else None
    majors = [n for n, part in enumerate(of_module) if _GO_MAJOR_RE.fullmatch(part) and not asked.incompatible
              and (n == len(of_module) - 1 if asked.module else number in (None, part))]
    subdir = _clean_subdir("/".join((folder, *below)))
    out.update(status="ok", resolved_url=url, repo_owner=owner, repo_name=repo, subdir=subdir,
               skill_name=_folder_skill_name(subdir, repo))

    # The folders below the prefix that can be the module, each with its major version's part when the path has one.
    if majors:
        modules = [(below[:n], below[n]) for n in reversed(majors)]
    elif asked.module:
        modules = [(of_module, None)]
    else:  # the path, then each folder above it: from version 2 on none of them, as its path would end in `/v<N>`
        above = range(len(below) - 1, 0, -1) if number and int(number[1:]) < 2 else ()
        modules = [(below, None), *((below[:n], None) for n in above if not _GO_MAJOR_RE.fullmatch(below[n - 1]))]
    if parts[0] == "gopkg.in":
        del modules[1:]  # its modules lie at the root
    elif folder and not asked.module:  # the folder a go-import tag names holds the module of the tag's prefix
        modules.append(([], None))
    if asked.version and not asked.incompatible:
        for inside, major in modules:
            place = _clean_subdir("/".join((folder, *inside)))
            tag = f"{place}/v{asked.version.lstrip('vV')}"
            if place and tag not in out["version_tags"]:  # a module at the root has the version as its tag
                out["version_tags"].append(tag)
                out["needs_go_mod"][tag] = [f"{place}/go.mod", *([f"{place}/{major}/go.mod"] if major else [])]
    if out["version_tags"]:
        out.update(version_tag=out["version_tags"][0], version_tag_required=asked.module is not None)
        del out["needs_go_mod"][out["version_tag"]]
    for n in majors if subdir else ():
        other = _clean_subdir("/".join((folder, *below[:n], *below[n + 1:])))
        place = _clean_subdir("/".join((folder, *below[:n])))
        tag = next((tag for tag in out["version_tags"] if place and tag.rpartition("/")[0] == place), None)
        out["fallbacks"].append({"subdir": other, "skill_name": _folder_skill_name(other, repo), "version_tag": tag,
                                 "module": "/".join((prefix, *below[:n + 1]))})
    if asked.query and _GO_COMMIT_RE.fullmatch(asked.query):
        out["warning"] = (f"version_not_used: {asked.query} is the version of a commit and has no tag; "
                          "read the default branch")
    return out


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def _read_stdin() -> str:
    """stdin as UTF-8, whatever the locale's code page (cp1252 on Windows)."""
    stream = getattr(sys.stdin, "buffer", None)
    if stream is not None:
        return stream.read().decode("utf-8", errors="replace")
    return sys.stdin.read()


def _read_target_file(path: str) -> str:
    """The text of a UTF-8 file. Raises OSError."""
    with open(path, "rb") as handle:
        return handle.read().decode("utf-8", errors="replace")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="skf-resolve-package",
        description="Read a quick-skill target, or resolve a package name to a GitHub repository "
                    "via npm/PyPI/crates.io.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_parse = sub.add_parser("parse-target", help="split a target into its kind, name, version and repository")
    source = p_parse.add_mutually_exclusive_group()
    source.add_argument("--target", help="the target as typed (default: read from stdin)")
    source.add_argument("--target-file", help="a UTF-8 file that holds the target as typed")
    p_parse.add_argument("--local-first", action="store_true",
                         help="a target that names an existing file or folder is a local-path, whatever its shape")
    p_resolve = sub.add_parser("resolve", help="resolve a package name to its GitHub repository")
    p_resolve.add_argument(
        "package_name",
        help="Package name to resolve (e.g., lodash, @tanstack/react-query, requests, serde).",
    )
    p_resolve.add_argument("--registry", choices=REGISTRIES, help="query only this registry")
    p_resolve.add_argument("--language",
                           help="a language hint: javascript, typescript, python or rust queries only its "
                                "registry (--registry wins); any other language queries them all")
    p_resolve.add_argument(
        "--timeout",
        type=float,
        default=REGISTRY_TIMEOUT_SECONDS,
        help=f"Per-registry timeout in seconds (default: {REGISTRY_TIMEOUT_SECONDS}).",
    )
    p_ask = sub.add_parser("ask-module-host", allow_abbrev=False,
                           help="ask the host of a Go module path which GitHub repository the path belongs to")
    p_ask.add_argument("--target-file", required=True, help="a UTF-8 file that holds the target as typed")
    return parser


def main(argv: list[str]) -> int:
    if argv and argv[0] not in COMMANDS and not argv[0].startswith("-"):
        argv = ["resolve", *argv]  # the form before the subcommands: <package_name> [--timeout N]
    args = _build_parser().parse_args(argv)
    if args.cmd in ("parse-target", "ask-module-host"):
        if args.target_file is not None:
            try:
                text = _read_target_file(args.target_file)
            except OSError as exc:
                print(f"skf-resolve-package: cannot read --target-file {args.target_file}: {exc.strerror or exc}",
                      file=sys.stderr)
                return 2
        else:
            text = args.target if args.target is not None else _read_stdin()
        text = text.removeprefix("\ufeff")
        if args.cmd == "ask-module-host":
            result = ask_module_host(text)
            print(json.dumps(result, indent=2))
            return 0 if result["status"] == "ok" else 1
        print(json.dumps(parse_target(text, local_first=args.local_first), indent=2))
        return 0
    result = resolve_package(args.package_name, timeout=args.timeout, registry=args.registry,
                             language=args.language)
    print(json.dumps(result, indent=2))
    return EXIT_CODES[result["status"]]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
