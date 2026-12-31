# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""SKF Detect Docs: discover documentation URLs for a GitHub repository.

Standalone doc-detection script that discovers documentation URLs through
multiple methods.  BS, CS, AS, and campaign workflows all locate a repo's
docs through this shared entry point, eliminating duplicate detection logic.

Detection chain (all four methods attempted, results aggregated):

  1. homepageUrl:   GitHub repo metadata homepage field
  2. readme_link:   links parsed from the repo README
  3. pages_api:     GitHub Pages site URL
  4. docs_folder:   markdown files in the repo's docs/ directory

The README scan reads no link inside a code span or a fenced code block:
there a link is example text, not a page to fetch.

A page named for changes, releases, migration, contributing, a license or
security is left out. For a page of the repository itself, the names of its
file and folders decide, never the owner, the repository's name or the ref.

CLI:
  uv run skills/bmod-skf/scripts/skf-detect-docs.py \\
      --repo-url <url> | --brief <skill-brief.yaml> \\
      [--local-path <path>] [--skip-pages-api] [--ref <ref> | --at-target-ref]

Input:
  --repo-url        GitHub repository URL (this or --brief is required)
  --brief           the skill brief, whose source_repo is that URL, so no
                    command holds it
  --local-path      local clone path for docs/ folder scan (optional)
  --skip-pages-api  skip GitHub Pages API detection (optional flag)
  --ref             the tag, branch or commit the skill is built from
                    (optional): the README and the docs/ folder are read
                    through the GitHub API at that ref, so a docs/ file's
                    raw URL, and the hash recorded for it, are that ref's.
                    Without it, or with HEAD, local or an empty value, they
                    are read on the default branch. A ref the GitHub API
                    answers is no commit (`repos/<o>/<r>/commits/<ref>`
                    fails with HTTP 404 or 422 while `repos/<o>/<r>`
                    answers) is read on the default branch too, with a
                    stderr JSON line
                    `{"warning": ..., "code": "REF_FALLBACK", "ref": ...}`;
                    the exit code still follows what was found. When that
                    check fails any other way (no auth, a network error, a
                    rate limit), or the repository does not answer either
                    (GitHub answers 404 for a private repository the token
                    cannot see), the ref is read as given. A ref that
                    resolves but has no docs/ folder finds none there.
  --at-target-ref   the ref is the target_ref of the --brief file, so no
                    command holds it (a brief without one: no ref)

Output (JSON array on stdout):
  [
    {
      "url":          "https://docs.example.com",
      "detected_via": "homepageUrl",
      "content_hash": "sha256:a1b2c3...",
      "content_type": "api-docs"
    }
  ]
  A step types each URL into a command, and the repository writes its
  homepage and its README's links. So a character a shell reads inside
  quotes is percent-encoded (`$` as `%24`), as filter-urls prints it; every
  other URL is as it was found. The `file://` URL of a local docs/ file (see
  --local-path) holds its path as it is, never percent-encoded.

Exit codes:
  0  found >=1 documentation source
  1  no documentation sources found (empty array)
  2  error (invalid args, gh not found, etc.)

---------------------------------------------------------------------------
Subcommand: compare-hashes
---------------------------------------------------------------------------

Doc-drift detection for audit-skill.  Given a set of tracked doc sources
(each `{url, content_hash}`), re-fetch every URL, hash the response bytes with
the SAME fetch+sha256 primitive the compile side used, and classify each entry
as changed / unchanged / fetch_failed / skipped_null_hash.  This replaces the
per-URL fetch/hash/compare/count prose at
`skills/skf-audit-skill/references/doc-drift.md` §2-3: the model no longer
orchestrates HTTP GETs or computes sha256 by hand, and correctness no longer
depends on whether a WebFetch tool is wired.

  uv run skills/bmod-skf/scripts/skf-detect-docs.py compare-hashes <source> [--fetch-null]

Input `<source>`:
  - a path to a JSON file that is EITHER an array of `{url, content_hash}`
    entries OR an object with a `doc_sources` array (e.g. a skill's
    metadata.json), OR
  - `-` to read that JSON from stdin.

Output (JSON object on stdout):
  {
    "changed":           [{"url","old_hash","new_hash"}],
    "unchanged":         [{"url"}],
    "fetch_failed":      [{"url","old_hash","reason"}],
    "skipped_null_hash": [{"url"}],
    "stats": {"total_tracked","changed","unchanged",
              "fetch_failed","skipped_null_hash"}
  }

Each list is stably sorted by url.  Stored hashes are normalized (leading
`algo:` prefix stripped) before comparison so a bare-hex writer form still
matches.  Exit 0 on any well-formed input (never blocks the informational
audit); exit 2 on malformed args or JSON.

With --fetch-null (update-skill's comparison; audit-skill does not pass
it), an entry with a null or missing content_hash is fetched too: it
lands in `changed` with `old_hash` null when it can be read, and in
`fetch_failed` with `old_hash` null when it cannot, so
`skipped_null_hash` stays empty.

---------------------------------------------------------------------------
Subcommand: refresh-hashes
---------------------------------------------------------------------------

Records the new hashes of the documents a `compare-hashes` run found
changed, once update-skill has re-read them (update-skill write.md §3b), so
the next comparison starts from the documents this update used, and starts
tracking each document the update cites that the skill did not track.

  uv run skills/bmod-skf/scripts/skf-detect-docs.py refresh-hashes \\
      <metadata.json> --compare <compare-hashes output> \\
      [--records <reextract-records.json>]

Each `doc_sources[]` entry whose url is in the comparison's `changed[]`
takes that entry's `new_hash` as its `content_hash` and the current UTC
time as its `recorded_at`. With --records (update-skill's docs-only
re-extraction records, `{"changed_urls": [...], "exports": [{url, ...}]}`),
each URL of its `changed_urls`, then of its `exports[].url`, that no
`doc_sources[]` entry holds (URLs compared as exact strings, the first of
each kept) is fetched and hashed as `hash-urls` does and appended after the
existing entries as `{"url", "detected_via": "brief_doc_urls",
"content_hash": "sha256:..."|null, "recorded_at"}`, `content_hash` null
when it cannot be fetched; both writes take one `recorded_at`. Every other
entry and every other key of the file stays as it was. The file is
rewritten through a temporary file and one rename.

Output (JSON object on stdout):
  {"metadata": <path>, "refreshed": [urls], "not_found": [changed urls
   that metadata.json does not track], "added": [urls appended],
   "fetch_failed": [{"url", "reason"} of each appended url it could not
   fetch]}

`added` and `fetch_failed` are empty without --records. Exit 0 once
written; exit 2 on malformed args (argparse's usage text), and exit 2 with
stderr JSON (`code` REFRESH_FAILED, the file untouched) on JSON that is not
the shape named (a records file that is not an object, or whose
`changed_urls` or `exports` is not an array included), or a file that cannot
be read or written.

---------------------------------------------------------------------------
Subcommand: record-sources
---------------------------------------------------------------------------

Writes a skill's `doc_sources[]` into its staged metadata.json (create-skill
step 5a), so the step never maps the detection fields or retypes the file.

  uv run skills/bmod-skf/scripts/skf-detect-docs.py record-sources <metadata.json> \\
      [--detected <file>] \\
      [--source-repo <repo> | --brief <skill-brief.yaml> --ref <ref> [--local-root <path>]]

Input:
  --detected     the detected entries: the detect array (the default mode's
                 output) or the `hash-urls` object (its `doc_sources`)
  --source-repo, --ref, --local-root
                 the source whose README is tracked, as `readme-entry` takes
                 them. The first entry whose URL's last path segment is
                 `README.md` (any letter case) is the README; with none, the
                 `readme-entry` entry is appended when it gives one. Without
                 --source-repo and --brief no README entry is added.
  --brief        the skill brief, whose source_repo stands for --source-repo

Each entry is recorded with exactly `url`, `detected_via`, `content_hash`
and `recorded_at` (`content_type` and any other key dropped, a missing one
null), `recorded_at` stamped with the current UTC time where it is missing,
and only the first entry of each url kept. `doc_sources` is replaced where it
stands, or inserted before `generated_by` when absent (else added last); every
other key keeps its order and value. The file is written as the extraction
inventory writes metadata.json (2-space indent, UTF-8 kept, trailing newline)
through a temporary file and one rename.

Output (JSON object on stdout):
  {"metadata": <path>, "count": N, "readme_tracked": bool,
   "skip_reason": null | "not-github"}

`readme_tracked` says whether the recorded entries hold a README entry;
`skip_reason` is `not-github` when `readme-entry` gave no entry for a source
on another host. Exit 0 once written. Exit 2 leaves the file untouched, with
`code` METADATA_UNREADABLE (missing, not JSON, or not an object),
INVALID_INPUT (a --detected or --brief file that cannot be read or parsed, a
brief that names no source_repo, or an entry with no url string) or
WRITE_FAILED.

---------------------------------------------------------------------------
Subcommand: hash-urls
---------------------------------------------------------------------------

Compile-time `doc_sources[]` for docs-only skills (create-skill step 5a).
The detect path above needs a GitHub repository; a docs-only brief has none:
its `source_repo` is the documentation site and its corpus is the brief's
`doc_urls`.  This subcommand fetches each URL and hashes the raw response
bytes with the SAME primitive `compare-hashes` uses, so a hash recorded here
compares byte-for-byte at audit time.  (Hashing the markdown a web-fetch tool
rendered would not: the audit re-fetches the raw bytes.)

  uv run skills/bmod-skf/scripts/skf-detect-docs.py hash-urls <source>

Input `<source>`:
  - a path to a JSON file that is EITHER an array whose items are URL
    strings or `{url, ...}` objects (the brief's `doc_urls[]` entry shape)
    OR an object with a `doc_urls` array (the brief block itself), OR
  - `-` to read that JSON from stdin.

Output (JSON object on stdout):
  {
    "doc_sources":  [{"url", "detected_via": "brief_doc_urls",
                      "content_hash": "sha256:..."|null, "recorded_at"}],
    "fetch_failed": [{"url", "reason"}],
    "stats": {"total", "hashed", "fetch_failed", "invalid"}
  }

URLs keep their input order and are deduplicated on first occurrence; an
entry without a usable url string is dropped and counted under
`stats.invalid`.  A URL that cannot be fetched still gets an entry with
`content_hash: null`; the audit side files it under `skipped_null_hash`
instead of reporting drift.  `doc_sources` is already in the metadata.json
schema, and the whole object is valid `compare-hashes` input.  Exit 0 on any
well-formed input; exit 2 on malformed args or JSON.

---------------------------------------------------------------------------
Subcommand: readme-entry
---------------------------------------------------------------------------

The README entry create-skill step 5a adds to `doc_sources[]` when detection
found none.  The helper picks the README, builds its URL and hashes it with
the `hash-urls` primitive, so the model never parses the repository or
builds the URL by hand.

  uv run skills/bmod-skf/scripts/skf-detect-docs.py readme-entry \\
      --source-repo <repo> --ref <ref> [--local-root <path>]

Input:
  --source-repo  the brief's source_repo
  --ref          the ref the skill was built from: a tag, branch or commit,
                 `HEAD` for the default branch (also for an empty, `null` or
                 `none` value), `local` for a local source
  --local-root   the folder the source was read from, when it is a local
                 folder (a local source, or the tree create-skill read a
                 remote one into); the README is picked from its files

A local source (`--ref local`) records `file://` and the path of its
README, with `/` separators and no percent-encoding, as
`_fetch_and_hash` reads it back; its folder is --local-root, else
--source-repo.  The path takes the form skf-source-root.py records, so it
never names the home folder: `file://./vendor/zod/README.md` inside the
current folder (the project root), else `file://~/src/lib/README.md`
under the home folder, else absolute.  A GitHub source (an https, ssh or git URL, the scp-like
`git@github.com:owner/repo`, or the `owner/repo` shorthand; a trailing
`.git` is dropped) records the raw file at --ref:
`https://raw.githubusercontent.com/<owner>/<repo>/<ref>/<README>`.  The
README is picked from the top-level files of --local-root, or, without a
local folder, from the repository's top level at --ref through the GitHub
API: `README.md` in any letter case first, then a README with no language
suffix (`README.rst`, `README.markdown`, `README`), then the first other
README in name order (a translation such as `README-ja.md`, which sorts
before `README.md`).  With none listed it is `README.md`.  Any other source
gets no entry.

Output (JSON object on stdout): the `hash-urls` object for the one URL,
with `detected_via: "readme_always"` on its entry, plus
  "skip_reason": null | "not-github"  (no entry: a source on another host)

Exit 0 once JSON is printed; exit 2 on malformed args.

---------------------------------------------------------------------------
Subcommand: page-metrics
---------------------------------------------------------------------------

create-skill step 3c fetches each `doc_urls` page and looks for its
subpages when the page is a documentation root with little API content of
its own (a Mintlify, Docusaurus, ReadTheDocs or GitBook landing page). This
subcommand measures a fetched page, saved as markdown, so the step reads the
decision instead of counting words and link lines by eye.

  uv run skills/bmod-skf/scripts/skf-detect-docs.py page-metrics \\
      --url <url> <file>

Input: --url is the page's URL; <file> is its markdown, or `-` for stdin.

Output (JSON object on stdout):
  {
    "url": "<url>",
    "path_segments":   N,     # non-empty segments of the URL path
    "root_like":       bool,  # N <= 1, or the path ends in `/`, `/index`
                              #   or `/index.html`
    "code_fences":     N,     # fenced code blocks (``` or ~~~)
    "table_rows":      N,     # table separator rows (`|---|`), one a table
    "signature_hits":  N,     # `def `, `function `, `fn `, `func `,
                              #   `export ` as words
    "link_lines":      N,     # non-empty lines holding only markdown links
    "non_empty_lines": N,
    "link_line_ratio": 0.0-1.0,  # link_lines / non_empty_lines, 4 places
    "word_count":      N,     # words, link targets left out
    "trigger1":        bool,  # root_like, no code fence, table row or
                              #   signature, and link_line_ratio > 0.7
    "trigger2":        bool,  # root_like and word_count < 2000
    "discover_subpages": bool # trigger1 or trigger2
  }

A link line is a line whose text, once its list marker, quote marker or
heading marks and its `[text](url)` links are taken out, holds no letter or
digit. Exit 0 once JSON is printed; exit 2 on malformed args or an input
that cannot be read or decoded as UTF-8.

---------------------------------------------------------------------------
Subcommand: filter-urls
---------------------------------------------------------------------------

The subpages step 3c may fetch for a root page: the URLs an llms.txt, a
site map, a sitemap.xml or a crawl found, cut to the root page's own site.

  uv run skills/bmod-skf/scripts/skf-detect-docs.py filter-urls \\
      --root <url> [--robots <file>] [--user-agent <agent>] \\
      [--from <url>] <source>

Input `<source>` (a file, or `-` for stdin), read as UTF-8 and gunzipped
first when it is gzip compressed (a `.xml.gz` sitemap):
  - a sitemap.xml (its `<loc>` values), or
  - a JSON array of URL strings or `{url, title?}` objects, or an object
    with such an array under `links` or `urls` (a map tool's result), or
  - one URL per line;
  - with --from naming an llms.txt, a Markdown text: its links, the link
    text as each one's title, and none inside a code span or a fenced
    code block, where a link is example text.
A URL given as a path from the site root (`/docs/api`) is read against
the root URL.

--robots names the root site's robots.txt as fetched (a missing, empty or
unreadable file reads as none): a URL on that site its rules disallow is
dropped, as docs-ladder reads them, for the --user-agent given, else `*`.
A URL is on that site when its scheme, host and port are the root's (80
for http and 443 for https when none is written), whatever userinfo it
holds: `https://docs.example.com:443/x` and `https://u@docs.example.com/x`
are on the site of `https://docs.example.com/`, and
`https://docs.example.com:8443/x` is not.

--from names the URL the input was fetched from. An llms-full.txt or
llms.txt is used only when it is neither empty nor an HTML page (a site
that answers every path with its app) and, when it sits outside the
root's docs folder (the host root's, for docs under /docs/), names at
least one page on the root's registrable domain with every such page
under that folder on the root's host, a path from the site root read
against the root and `.` and `..` segments resolved: a host-root file
can be another corpus, such as a blog's. An llms-full.txt is used only
when it also has a Markdown title (`# ` in its first 16 KiB), holds at
most 512 KiB (LLMS_FULL_MAX_BYTES: a larger one would not fit the
context as one page, and llms.txt is tried next) and was not gzip
compressed as fetched (step 3c copies the file as it is). An unused file
gives no URL, an llms-full.txt never does (the file is itself the page),
and an llms.txt that keeps no URL is not used.

Each URL is printed with any character a shell reads inside quotes
(whitespace, a control character, a quote, a backtick, `$` or a
backslash) percent-encoded, `$` as `%24` and a space as `%20`: step 3c
types each URL into a shell command, and a crafted sitemap or llms file
can name `https://h/$(...)`, while a real page can hold a `$` (Svelte's
`/docs/svelte/$state`). A backslash in an http or https URL's path is
first read as `/`, as browsers and fetch tools read it (`/docs\\api` is
the page `/docs/api`). Every other URL is printed as before, and the
printed URL is the one compared, checked against robots.txt and kept.

A URL is kept when it is http or https, on the root URL's registrable
domain (any subdomain of it), not the root page itself, not a repeat once
its `#fragment` is dropped (scheme and host compared in any letter case,
and a default port read as none, as a WHATWG URL parser prints it),
and has no path segment, less its file extension, that is one of
SUBPAGE_EXCLUDED_WORDS (`blog`, `changelog`, `pricing`, `about`,
`careers`): such a segment names a section with no API content, while a
longer one (`about-the-rest-api`) can head a section of API pages. The
registrable domain is worked out without a public suffix list: the last two
labels of the host, or the last three when the last two are a hosting
suffix (HOSTED_SUFFIXES: `github.io`, `readthedocs.io` and the like, where
each subdomain is another owner's site) or a country-code second level
(`co.uk`, `com.au`). An IP address or a one-label host is its own domain.

Output (JSON object on stdout):
  {
    "root": "<url>",
    "registrable_domain": "example.com",
    "kept": [{"url", "title": "..." | null,
              "terms": ["api", "reference", ...]}],   # input order
    "sitemaps": ["<url>", ...],   # same-site .xml / .xml.gz URLs
    "stats": {"input", "kept", "other_domain", "excluded_path",
              "not_http", "duplicate", "root", "sitemap"},
    "disallowed": ["<url>", ...],  # with a robots.txt read; stats then
                                   # count them as "disallowed" too
    "from": {"url", "kind": "llms-full" | "llms" | "other",
             "used": true | false, "reason": "..." | null}   # with --from
  }

`terms` lists the API words (API_TERMS) the URL path or title holds, to
help choose the most relevant subpages; choosing them is the caller's call.
A same-site URL ending in `.xml` or `.xml.gz` is a sitemap, not a page (a
sitemap index lists them): it goes to `sitemaps`, for the caller to fetch
and filter in turn.
Exit 0 once JSON is printed; exit 2 on malformed args, an input that
cannot be read or decoded as UTF-8, malformed JSON or a root URL that is
not http or https.

---------------------------------------------------------------------------
Subcommand: docs-ladder
---------------------------------------------------------------------------

The files step 3c tries for a documentation root before it reads a
sitemap, cheapest first, and the sitemaps it reads then, each one the
site's robots.txt allows.

  uv run skills/bmod-skf/scripts/skf-detect-docs.py docs-ladder \\
      --root <url> [--user-agent <agent>] [<robots>]

<robots> is the site's robots.txt (`<scheme>://<host>/robots.txt`) as
fetched, a file or `-` for stdin. A missing, empty or unreadable one reads
as none, and lists the files with nothing left out. Its rules are those
of the groups that name a product token of --user-agent (`Claude-User`,
or each `name/version` of a full string such as `Mozilla/5.0
(compatible; ClaudeBot/1.0)`), else of the `*` groups, as RFC 9309 reads
them: the rule with the longest path that matches a URL's path (its `.`
and `..` segments resolved) and query decides, an Allow winning a tie,
`*` matching any run of characters and a final `$` the end; a URL no rule
matches is allowed. Only the first 500 KiB are read (of the gunzipped
text, when the file is gzip compressed), as UTF-8 with any byte that is
not replaced, and a line the limit cuts is dropped.

The docs folder is the root's path when it ends with `/`, the folder
above a last segment with a page extension (`.html`, `.htm`, `.md`,
`.mdx`, `.php`, `.asp`, `.aspx`, `.txt`: `/docs/index.html`), else the
path read as a folder (`/docs`, `/intro`, `/3.12`, `/v2.3`).

Output (JSON object on stdout):
  {
    "root": "<url>",
    "docs_folder": "/docs/",
    "robots": {"url", "read": true | false, "user_agent": "*" | "<token>",
               "rules": [{"allow": true | false, "path": "/..."}]},
    "llms": ["<url>", ...],      # in the order to try them
    "sitemaps": ["<url>", ...],  # to read, each through filter-urls
    "disallowed": ["<url>", ...]  # left out of llms and sitemaps
  }

Each URL is printed as filter-urls prints it, with any character a shell
reads inside quotes percent-encoded.

`llms` lists `llms-full.txt`, then `llms.txt`, in the docs folder, then
at the host root when the docs folder is not the root (filter-urls
--from checks a host-root file before it is used). `sitemaps` lists the
docs folder's `sitemap.xml` (the one step 3c read before this ladder),
then up to five (ROBOTS_SITEMAPS_MAX) Sitemap URLs robots.txt names on
the root's registrable domain, those under the docs folder first.
Exit 0 once JSON is printed; exit 2 on malformed args or a root URL that
is not http or https.
"""

from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import importlib.util
import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True

# A repository's name in the characters GitHub allows, dots included (next.js).
_GITHUB_NAME = r"[A-Za-z0-9._-]+?"
# A final `.git` is no part of the name, and `.` and `..` are no names.
_GITHUB_URL_RE = re.compile(
    r"https?://(?:www\.)?github\.com/([^/\s]+)/"
    rf"(?!\.{{0,2}}(?:\.git)?/?$)([^/\s.]+?|{_GITHUB_NAME})(?:\.git)?/?$",
    re.IGNORECASE | re.ASCII,  # Host names are ASCII.
)

USER_AGENT = "skf-detect-docs/1.0 (+https://github.com/armelhbobdad/bmad-module-skill-forge)"

_FETCH_TIMEOUT = 15

# ---------------------------------------------------------------------------
# URL exclusion patterns (AC #5)
# ---------------------------------------------------------------------------

_EXCLUSION_PATTERNS = re.compile(
    r"(?:^|/)(?:"
    r"CHANGELOG|CHANGES|HISTORY"
    r"|MIGRATION|MIGRATING|UPGRADE"
    r"|RELEASE|release-notes|releases"
    r"|CONTRIBUTING|CODE_OF_CONDUCT"
    r"|LICENSE|SECURITY"
    r")(?:\.|/|$)",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# README link scanning patterns
# ---------------------------------------------------------------------------

_BACKTICKS_RE = re.compile(r"`+")
# A tag's attributes stop at the next `<`, so a README of unclosed `<a `
# costs one pass, not a pass from each.
_HTML_LINK_RE = re.compile(r'<a\s[^<>]*href=["\']([^"\']+)["\']', re.IGNORECASE)
_BARE_URL_RE = re.compile(r"^(https?://\S+)$", re.MULTILINE)

# `docs?\.` (not `docs\.`) so a `doc.` subdomain matches too: language doc
# sites use the singular form (doc.rust-lang.org, doc.qt.io).
_DOC_DOMAIN_RE = re.compile(
    r"(?:docs?\.|\.readthedocs\.|wiki\.|documentation\.)",
    re.IGNORECASE,
)

# Language reference/guide path segments (a Book, a std/library API, a tutorial)
# are doc URLs even on a bare domain (doc.rust-lang.org/book/, .../std/).
_DOC_PATH_RE = re.compile(
    r"(?:/docs/|/documentation/|/api/|/reference/|/guide/|/wiki/"
    r"|/book/|/std/|/library/|/tutorial/)",
    re.IGNORECASE,
)

_DOC_TEXT_RE = re.compile(
    r"(?:documentation|docs|api\s+reference|guide|wiki)",
    re.IGNORECASE,
)

_REJECT_URL_RE = re.compile(
    r"(?:"
    r"github\.com/[^/]+/[^/]+/(?:issues|pull|actions)"
    r"|img\.shields\.io"
    r"|badge"
    r"|\.(?:svg|png|gif|jpg|jpeg)(?:\?|$)"
    r"|travis-ci\."
    r"|circleci\."
    r"|npmjs\.com"
    r"|pypi\.org"
    r"|crates\.io"
    r"|twitter\.com|x\.com"
    r"|discord\.(?:gg|com)"
    r"|slack\.com"
    r")",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# Content type classification
# ---------------------------------------------------------------------------

_API_DOCS_RE = re.compile(r"(?:/api/|/reference/|/sdk/|api-docs|api\.)", re.IGNORECASE)
_GUIDE_RE = re.compile(
    r"(?:/guide/|/tutorial/|/getting-started|/quickstart|/howto)",
    re.IGNORECASE,
)


def _classify_content_type(url: str) -> str:
    if _API_DOCS_RE.search(url):
        return "api-docs"
    if _GUIDE_RE.search(url):
        return "guide"
    return "reference"


# ---------------------------------------------------------------------------
# URL helpers
# ---------------------------------------------------------------------------

def _is_excluded(url: str) -> bool:
    return bool(_EXCLUSION_PATTERNS.search(url))


def _page_path(url: str, owner: str, repo: str, ref: Optional[str] = None) -> str:
    """What _is_excluded reads of a link: for a page of the repository, its
    path inside it, since a repository named `history` or a ref such as
    `release/1.2` says nothing about the page; for any other URL, the URL.
    The ref ends where `ref` does when the link names it, else at the first
    `/`: a link does not say how many segments its ref has."""
    m = re.match(
        rf"https?://(?:(?P<raw>raw\.githubusercontent)|(?:www\.)?github)\.com/{re.escape(owner)}/{re.escape(repo)}(?=[/?#]|$)",
        url,
        re.IGNORECASE,
    )
    if not m:
        return url
    rest = urllib.parse.unquote(url[m.end():]).lstrip("/")
    if not m["raw"]:
        view, _, at_ref = rest.partition("/")
        if view not in ("blob", "tree", "raw"):
            return rest
        rest = at_ref
    rest = re.sub(r"^refs/(?:heads|tags)/", "", rest)
    ref = (ref or "").strip()
    if ref and f"{rest}/".startswith(f"{ref}/"):
        return rest[len(ref):].lstrip("/")
    return rest.partition("/")[2]


def _is_github_self_url(url: str, owner: str, repo: str) -> bool:
    return bool(re.match(
        rf"https?://(?:www\.)?github\.com/{re.escape(owner)}/{re.escape(repo)}/?$",
        url,
        re.IGNORECASE,
    ))


def _is_doc_url(url: str, link_text: str = "") -> bool:
    if _REJECT_URL_RE.search(url):
        return False
    if _DOC_DOMAIN_RE.search(url):
        return True
    if _DOC_PATH_RE.search(url):
        return True
    if link_text and _DOC_TEXT_RE.search(link_text):
        return True
    return False


# ---------------------------------------------------------------------------
# gh CLI helper
# ---------------------------------------------------------------------------

def _ref_query(ref: Optional[str]) -> str:
    """`?ref=<ref>` for a GitHub contents or readme call at `ref`; "" (the
    default branch) for None, an empty value, null, none, HEAD or local."""
    ref = (ref or "").strip()
    if ref.lower() in ("", "null", "none", "head", "local"):
        return ""
    return "?ref=" + urllib.parse.quote(ref, safe="")


# The one host this helper reads, whatever host gh is set up for (its GH_HOST
# variable, or a login to another host alone).
GH_HOST = "github.com"

# What gh prints when the API answers that a ref is no commit of the
# repository: `gh: Not Found (HTTP 404)`, `gh: No commit found for SHA: x (HTTP 422)`.
_REF_NOT_FOUND = re.compile(r"\(HTTP (?:404|422)\)")


def _gh_api_error(path: str) -> Optional[str]:
    """None when `gh api <path>` succeeds, else what gh printed on stderr
    ("" when gh is not installed)."""
    try:
        result = subprocess.run(["gh", "api", "--hostname", GH_HOST, path, "--silent"], capture_output=True, text=True)
    except FileNotFoundError:
        return ""
    return None if result.returncode == 0 else (result.stderr or "")


def _ref_resolves(owner: str, repo: str, ref: Optional[str]) -> bool:
    """False only when the GitHub API answers that `ref` is no commit of
    the repository (HTTP 404 or 422) while it answers for the repository
    itself: a garbled or unfilled ref, which detect() then reads on the
    default branch. True when `ref` reads the default branch (_ref_query
    gives ""), when it resolves, when the check itself fails some other
    way (no gh, no auth, a network error, a rate limit), and when the
    repository does not answer either (GitHub answers 404 for a private
    repository the token cannot see, whatever the ref), so the README and
    docs/ are read at the ref and fail there as they would without this
    check."""
    if not _ref_query(ref):
        return True
    path = f"repos/{owner}/{repo}/commits/{urllib.parse.quote((ref or '').strip(), safe='')}"
    error = _gh_api_error(path)
    if error is None or not _REF_NOT_FOUND.search(error):
        return True
    return _gh_api_error(f"repos/{owner}/{repo}") is not None


def _run_gh(args: List[str]) -> Optional[str]:
    """What `gh <args>` prints, else None. `args` is an `api` call: every one asks GH_HOST."""
    try:
        result = subprocess.run(
            ["gh", args[0], "--hostname", GH_HOST, *args[1:]],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            return result.stdout.strip()
        return None
    except FileNotFoundError:
        return None


def _check_gh_available() -> bool:
    try:
        subprocess.run(
            ["gh", "--version"],
            capture_output=True,
            text=True,
        )
        return True
    except FileNotFoundError:
        return False


# ---------------------------------------------------------------------------
# Content hashing
# ---------------------------------------------------------------------------

_SOURCE_ROOT = None


def _source_root_helper():
    """skf-source-root.py beside this script: the form the path of a recorded file:// URL takes, and back."""
    global _SOURCE_ROOT
    if _SOURCE_ROOT is None:
        path = Path(__file__).resolve().parent / "skf-source-root.py"
        spec = importlib.util.spec_from_file_location("skf_source_root", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _SOURCE_ROOT = module
    return _SOURCE_ROOT


def _brief_reader():
    """skf-resolve-authoritative-files.py beside this script, whose parse_brief_yaml reads a skill brief."""
    path = Path(__file__).resolve().parent / "skf-resolve-authoritative-files.py"
    spec = importlib.util.spec_from_file_location("skf_resolve_authoritative_files", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fetch_and_hash(url: str) -> Optional[str]:
    if url.startswith("file://"):
        try:
            local_path = _source_root_helper().resolve(url[7:], os.getcwd())
            with open(local_path, "rb") as fh:
                content = fh.read()
            return "sha256:" + hashlib.sha256(content).hexdigest()
        except (OSError, IOError):
            return None
    try:
        # Request() itself raises ValueError on a scheme-less or relative URL;
        # it must sit inside the guard so a bad entry degrades to None.
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=_FETCH_TIMEOUT) as resp:
            content = resp.read()
        return "sha256:" + hashlib.sha256(content).hexdigest()
    except Exception:
        return None


# Leading algorithm-name prefix on a stored hash (`sha256:`, `sha1:`, ...) so a
# bare-hex writer form and the prefixed form compare equal.
_HASH_PREFIX_RE = re.compile(r"^[a-z0-9]+:")


def _normalize_hash(value: Optional[str]) -> Optional[str]:
    """Strip a leading `algo:` prefix from a hash so bare-hex and prefixed
    forms compare equal. Returns None for non-string input. Idempotent."""
    if not isinstance(value, str):
        return None
    return _HASH_PREFIX_RE.sub("", value, count=1)


def _fetch_and_hash_reason(url: str) -> Tuple[Optional[str], Optional[str]]:
    """Byte-symmetric sibling of `_fetch_and_hash` that surfaces WHY a fetch
    failed for drift reporting.

    Uses the identical fetch+sha256 primitive as the compile side (same
    `USER_AGENT`, same `_FETCH_TIMEOUT`, sha256 of the raw response bytes with
    the `sha256:` prefix), so a hash produced here compares byte-for-byte
    against a `content_hash` written by `_fetch_and_hash` at compile time.

    Returns `(content_hash, None)` on success or `(None, reason)` on failure.
    Never raises: the doc-drift audit must never abort on a bad URL.
    """
    if url.startswith("file://"):
        local_path = _source_root_helper().resolve(url[7:], os.getcwd())
        try:
            with open(local_path, "rb") as fh:
                content = fh.read()
        except OSError as exc:
            return None, f"local read failed: {exc}"
        return "sha256:" + hashlib.sha256(content).hexdigest(), None
    try:
        # Request() raises ValueError ("unknown url type") on a scheme-less or
        # relative URL, a legal brief entry, since the brief schema only
        # requires a non-empty string. Keep it inside the guard so one bad
        # entry lands in fetch_failed instead of aborting the whole run.
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    except ValueError as exc:
        return None, f"invalid URL: {exc}"
    try:
        with urllib.request.urlopen(req, timeout=_FETCH_TIMEOUT) as resp:
            content = resp.read()
    except urllib.error.HTTPError as exc:
        return None, f"HTTP {exc.code}"
    except (socket.timeout, TimeoutError):
        return None, f"timeout after {_FETCH_TIMEOUT}s"
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, (socket.timeout, TimeoutError)):
            return None, f"timeout after {_FETCH_TIMEOUT}s"
        return None, f"URL error: {reason}"
    except Exception as exc:  # never let a malformed URL crash the audit
        return None, f"fetch failed: {exc}"
    return "sha256:" + hashlib.sha256(content).hexdigest(), None


# ---------------------------------------------------------------------------
# Detection method 1: homepageUrl
# ---------------------------------------------------------------------------

def _detect_homepage_url(owner: str, repo: str) -> List[Dict[str, Any]]:
    raw = _run_gh(["api", f"repos/{owner}/{repo}", "--jq", ".homepage"])
    if not raw or raw == "null":
        return []
    url = raw.strip()
    if not url:
        return []
    if _is_github_self_url(url, owner, repo):
        return []
    return [{"url": url, "detected_via": "homepageUrl", "content_type": _classify_content_type(url)}]


# ---------------------------------------------------------------------------
# Detection method 2: README link scanning
# ---------------------------------------------------------------------------

# What a code span keeps of its text: its words, less the characters a
# link is written with, so `[API](https://...)` shown in one reads as no
# link while [`API reference`](url) keeps the words its link text holds.
_SPAN_LINK_CHARS = str.maketrans("[]()<>", "      ")
_LIST_ITEM_RE = re.compile(r"( *)([-*+]|\d{1,9}[.)])( +|$)")
_CODE_FENCE_RE = re.compile(r" {0,3}(`{3,}|~{3,})")
_HEADING_RE = re.compile(r" {0,3}#{1,6}(?:\s|$)")
_QUOTE_RE = re.compile(r" {0,3}>")
_TABLE_CELL_SPLIT_RE = re.compile(r"(?<!\\)\|")
# Both are possessive: a space or a dash run has one place in them, so a line
# that is neither a delimiter row nor a quote fence fails in one pass.
_TABLE_DELIMITER_RE = re.compile(r" {0,3}\|?[ \t]*+:?-++:?[ \t]*+(?:\|[ \t]*+:?-++:?[ \t]*+)*+\|?[ \t]*+\r?$")
_QUOTE_FENCE_RE = re.compile(r"(?: {0,3}> ?)++ {0,3}(?:`{3,}|~{3,})")
# A thematic break or a setext heading's underline: either ends a paragraph.
_BREAK_RE = re.compile(r" {0,3}(?:(?:[-*_][ \t]*){3,}|=+[ \t]*|-+[ \t]*)\r?$")
# The start of a CommonMark HTML block: kinds 1 to 6 may interrupt a
# paragraph, kind 7 (a lone open or closing tag) only starts one after a
# blank line. Kinds 1 to 5 end at their own end mark, 6 and 7 at a blank line.
_HTML_BLOCK_END_RE = {
    "1": re.compile(r"</(?:script|pre|style|textarea)>", re.IGNORECASE),
    "2": re.compile(r"-->"), "3": re.compile(r"\?>"), "4": re.compile(r">"), "5": re.compile(r"\]\]>"),
}
_HTML_BLOCK_RE = re.compile(
    r" {0,3}(?:(?P<k1><(?:script|pre|style|textarea)(?:\s|>|$))|(?P<k2><!--)|(?P<k3><\?)|(?P<k5><!\[CDATA\[)"
    r"|(?P<k4><![A-Za-z])|(?P<k6></?(?:address|article|aside|base|basefont|blockquote|body|caption|center|col"
    r"|colgroup|dd|details|dialog|dir|div|dl|dt|fieldset|figcaption|figure|footer|form|frame|frameset|h[1-6]"
    r"|head|header|hr|html|iframe|legend|li|link|main|menu|menuitem|nav|noframes|ol|optgroup|option|p|param"
    r"|search|section|summary|table|tbody|td|tfoot|th|thead|title|tr|track|ul)(?:\s|/?>|$))"
    r"|(?P<k7>(?:<[A-Za-z][A-Za-z0-9-]*(?:\s[^<>]*)?/?>|</[A-Za-z][A-Za-z0-9-]*\s*>)\s*$))",
    re.IGNORECASE)


def _blank_code_spans(text: str) -> str:
    """`text` (one paragraph, its lines joined by newlines) with each inline
    code span's backticks blanked and its text kept less `[ ] ( ) < >` and
    `://`. A run of backticks opens a span and the next run of the same
    length closes it, on the same line or a later one; a run no such run
    follows stays as it is, and a backtick after an odd number of
    backslashes is escaped, so it opens nothing. One pass over the text's
    backtick runs, so a text of many unclosed runs costs no more than its
    length."""
    runs = [(m.start(), m.end()) for m in _BACKTICKS_RE.finditer(text)]
    opens: List[int] = []  # where each run starts as an opener
    previous_end = 0
    for start, end in runs:
        slash = start
        while slash > previous_end and text[slash - 1] == "\\":
            slash -= 1
        opens.append(start + (start - slash) % 2)
        previous_end = end
    following: List[Optional[int]] = [None] * len(runs)
    last: Dict[int, int] = {}
    for i in range(len(runs) - 1, -1, -1):
        start, end = runs[i]
        if end > opens[i]:
            following[i] = last.get(end - opens[i])
        last[end - start] = i
    pieces, kept_from, i = [], 0, 0
    while i < len(runs):
        close = following[i]
        if close is None:
            i += 1
            continue
        inner = text[runs[i][1]:runs[close][0]].replace("://", "   ").translate(_SPAN_LINK_CHARS)
        pieces += [text[kept_from:opens[i]], " ", inner, " "]
        kept_from, i = runs[close][1], close + 1
    pieces.append(text[kept_from:])
    return "".join(pieces)


def _outside_code(markdown: str) -> str:
    """`markdown`, line for line, with its fenced code blocks and inline code
    spans blanked, so a code literal shaped like a link (`[API](https://...)`
    shown as an example, or `Key[Pool]("db")`) is never read as one.

    A fence opens on a line of three or more backticks or tildes, indented
    at most 3 spaces at the top level or within a list item (after its
    marker, as in `1. ```bash`); a line indented 4 spaces or more outside a
    list item is an indented code block, which is not read as code here. A
    backtick fence whose info string holds a backtick is not a fence. The
    fence closes on a line of its character, at least as long, and nothing
    else; one opened in a list item also ends with the item, at the first
    line indented less than the item's text, and one left open at the top
    level runs to the end. Its info string is kept. A fence inside a
    blockquote is not read as code.

    Code spans are paired within a paragraph, so a span can wrap from one
    line to the next. A paragraph ends at a blank line, a fence (in a
    blockquote too), an HTML block, an indented code block, a list item, a
    heading, a thematic break or setext underline, a table, or a blockquote
    that starts after it. A table (a header row with a pipe, a delimiter
    row under it, then each line up to a blank line or another block) has
    each cell of each row read on its own, as GitHub reads it, unless the
    header row would continue a list item's or a quote's paragraph; an unquoted line after a quoted one
    continues the quoted paragraph, as a lazy line does. An HTML block (from
    a line that starts one, as CommonMark says, to its end) and an indented
    code block are read as they are, as main read them: CommonMark reads no
    Markdown in the first, and the second is left for later. The text is split on `\\n` alone, so a `\\r` stays on its line."""
    out: List[str] = []
    paragraph: List[str] = []
    paragraph_quoted = False

    def flush() -> None:
        if paragraph:
            out.extend(_blank_code_spans("\n".join(paragraph)).split("\n"))
            paragraph.clear()

    def cells(row: str) -> str:
        return "|".join(_blank_code_spans(cell) for cell in _TABLE_CELL_SPLIT_RE.split(row))

    paragraph_lazy = False  # the paragraph is in a list item or a blockquote, so a line can continue it lazily
    fence: Optional[str] = None
    fence_item: Optional[int] = None  # the text column of the item a fence opened in
    item: Optional[int] = None  # the text column of the last list item
    html_end: Optional[Any] = None  # "blank", or the end mark of the HTML block the line is in
    table = False
    lines = markdown.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        blank = not line.strip()
        indent = len(line) - len(line.lstrip(" "))
        if html_end is not None:
            if html_end == "blank" and blank:
                html_end = None
                continue
            if html_end != "blank" and html_end.search(line):
                html_end = None
            out.append(line)  # an HTML block is read as it is
            i += 1
            continue
        if fence is not None:
            if fence_item is not None and not blank and indent < fence_item:
                fence = fence_item = item = None  # the list item, and the fence with it, ended
                continue
            stripped = line.strip()
            if stripped and set(stripped) == {fence[0]} and len(stripped) >= len(fence):
                fence = fence_item = None
            out.append("")
            i += 1
            continue
        marker = _LIST_ITEM_RE.match(line)
        if marker:
            item = len(marker.group(0)) if len(marker.group(3)) < 5 else marker.end(2) + 1
            base = item
        elif item is not None and indent >= item:
            base = item
        else:
            base = 0
            if item is not None and not blank and indent < item and not (paragraph and paragraph_lazy):
                item = None  # a lazy line continues the item's paragraph; any other line ends the item
        opener = _CODE_FENCE_RE.match(line, base) if base or indent <= 3 else None
        if opener and not (opener.group(1)[0] == "`" and "`" in line[opener.end():]):
            flush()
            table = False
            item = item if base else None
            fence, fence_item = opener.group(1), (item if base else None)
            out.append(_blank_code_spans(line[opener.end():]))
            i += 1
            continue
        html = _HTML_BLOCK_RE.match(line, base) if base or indent <= 3 else None
        if html and (html.lastgroup != "k7" or not paragraph):
            flush()
            table = False
            item = item if base else None
            kind = html.lastgroup[1]
            html_end = "blank" if kind in "67" else _HTML_BLOCK_END_RE[kind]
            if html_end != "blank" and html_end.search(line, html.end()):
                html_end = None
            out.append(line)
            i += 1
            continue
        quoted = bool(_QUOTE_RE.match(line))
        alone = bool(_HEADING_RE.match(line) or _BREAK_RE.match(line) or _QUOTE_FENCE_RE.match(line))
        if table and not (blank or marker or alone or quoted):
            out.append(cells(line))  # a table row, as GitHub reads it: each cell on its own
            i += 1
            continue
        table = False
        if blank or (not base and indent >= 4 and not paragraph):
            flush()
            out.append(line)  # a blank line, or an indented code block read as it is
            i += 1
            continue
        lazy = bool(paragraph) and paragraph_lazy and not base and not quoted
        if ("|" in line and not lazy and i + 1 < len(lines) and "|" in lines[i + 1]
                and _TABLE_DELIMITER_RE.match(lines[i + 1])):
            flush()  # a table's header row, which may end a paragraph
            table = True
            item = item if base else None
            out.append(cells(line))
            i += 1
            continue
        if marker or alone or (quoted and not paragraph_quoted):
            flush()
            item = item if base else None
        if not paragraph:
            paragraph_lazy = bool(base) or quoted
        # An unquoted line after a quoted one continues its paragraph, as a lazy line does.
        paragraph_quoted = (paragraph_quoted and bool(paragraph)) or quoted
        paragraph.append(line)
        if alone:
            flush()
        i += 1
    flush()
    return "\n".join(out)


def _readme_markdown_links(text: str) -> List[Tuple[str, str]]:
    """(text, target) of each `[text](target)` in `text`: what the pattern
    `\\[([^\\]]*)\\]\\(([^)]+)\\)` finds, in one pass. The text runs from a `[`
    to the next `]`, which must be followed by `(`, and the target from
    there to the next `)`, at least one character long. As the pattern, it
    scans from each `[` to the next `]` and `)`, but those two are found
    once for all the `[` before them, so a README of unclosed `[` or `](`
    costs one pass, not a pass from each."""
    found: List[Tuple[str, str]] = []
    close = paren = -1  # the next `]` after the current `[`, and the next `)` after its `](`
    at = text.find("[")
    while at >= 0:
        if close <= at:
            close = text.find("]", at + 1)
            if close < 0:
                break
        if text.startswith("(", close + 1):
            if paren < close + 2:
                paren = text.find(")", close + 2)
                if paren < 0:
                    break
            if paren > close + 2:
                found.append((text[at + 1:close], text[close + 2:paren]))
                at = text.find("[", paren + 1)
                continue
        at = text.find("[", at + 1)
    return found


def _detect_readme_links(owner: str, repo: str, ref: Optional[str] = None) -> List[Dict[str, Any]]:
    raw = _run_gh(["api", f"repos/{owner}/{repo}/readme{_ref_query(ref)}"])
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    encoded = data.get("content", "")
    if not encoded:
        return []
    try:
        readme_text = base64.b64decode(encoded).decode("utf-8", errors="replace")
    except Exception:
        return []

    readme_text = _outside_code(readme_text)
    urls_with_text: List[tuple] = []
    for text, url in _readme_markdown_links(readme_text):
        urls_with_text.append((url.strip(), text.strip()))
    for url in _HTML_LINK_RE.findall(readme_text):
        urls_with_text.append((url.strip(), ""))
    for url in _BARE_URL_RE.findall(readme_text):
        urls_with_text.append((url.strip(), ""))

    results: List[Dict[str, Any]] = []
    seen: set = set()
    for url, text in urls_with_text:
        if not url.startswith("http"):
            continue
        if url in seen:
            continue
        if _is_doc_url(url, text):
            seen.add(url)
            results.append({
                "url": url,
                "detected_via": "readme_link",
                "content_type": _classify_content_type(url),
            })
    return results


# ---------------------------------------------------------------------------
# Detection method 3: Pages API
# ---------------------------------------------------------------------------

def _detect_pages_api(owner: str, repo: str) -> List[Dict[str, Any]]:
    raw = _run_gh(["api", f"repos/{owner}/{repo}/pages", "--jq", ".html_url"])
    if not raw or raw == "null":
        return []
    url = raw.strip()
    if not url:
        return []
    return [{"url": url, "detected_via": "pages_api", "content_type": _classify_content_type(url)}]


# ---------------------------------------------------------------------------
# Detection method 4: docs/ folder
# ---------------------------------------------------------------------------

def _detect_docs_folder(
    owner: str, repo: str, local_path: Optional[str] = None, ref: Optional[str] = None
) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    if local_path:
        docs_dir = Path(local_path) / "docs"
        if docs_dir.is_dir():
            for md_file in sorted(docs_dir.rglob("*.md")):
                if _is_excluded(md_file.relative_to(local_path).as_posix()):
                    continue
                file_url = "file://" + md_file.as_posix()
                results.append({
                    "url": file_url,
                    "detected_via": "docs_folder",
                    "content_type": _classify_content_type(md_file.as_posix()),
                })
    else:
        raw = _run_gh(["api", f"repos/{owner}/{repo}/contents/docs{_ref_query(ref)}"])
        if not raw:
            return []
        try:
            entries = json.loads(raw)
        except json.JSONDecodeError:
            return []
        if not isinstance(entries, list):
            return []
        for entry in entries:
            name = entry.get("name", "")
            if not name.lower().endswith(".md") or _is_excluded(f"docs/{name}"):
                continue
            download_url = entry.get("download_url", "")
            if download_url:
                results.append({
                    "url": download_url,
                    "detected_via": "docs_folder",
                    "content_type": _classify_content_type(download_url),
                })
    return results


# ---------------------------------------------------------------------------
# Main detection orchestrator
# ---------------------------------------------------------------------------

def detect(
    repo_url: str,
    local_path: Optional[str] = None,
    skip_pages_api: bool = False,
    ref: Optional[str] = None,
    warnings: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Every doc source of the repository. A `ref` the GitHub API answers
    is no commit of a repository it can read (_ref_resolves) reads the
    README and docs/ on the default branch instead, and appends a
    REF_FALLBACK warning to `warnings` when given. The repository writes
    its homepage and its README's links, so each URL is given as
    shell_encoded prints it, save the `file://` path of a local docs/ file,
    which is read back as it is written."""
    m = _GITHUB_URL_RE.match(repo_url.strip())
    if not m:
        return []

    owner, repo = m.group(1), m.group(2)
    if not _ref_resolves(owner, repo, ref):
        if warnings is not None:
            warnings.append({
                "warning": f"the GitHub API could not resolve ref {ref} in {owner}/{repo}: "
                           "the README and docs/ were read on the default branch",
                "code": "REF_FALLBACK", "ref": ref,
            })
        ref = None

    all_results: List[Dict[str, Any]] = []
    all_results.extend(_detect_homepage_url(owner, repo))
    all_results.extend(_detect_readme_links(owner, repo, ref))
    if not skip_pages_api:
        all_results.extend(_detect_pages_api(owner, repo))
    all_results.extend(_detect_docs_folder(owner, repo, local_path, ref))
    for entry in all_results:
        if not (local_path and entry["detected_via"] == "docs_folder"):
            entry["url"] = shell_encoded(entry["url"])

    # _detect_docs_folder left its own out by their path in the repository.
    filtered = [r for r in all_results if r["detected_via"] == "docs_folder"
                or not _is_excluded(_page_path(r["url"], owner, repo, ref))]

    seen: set = set()
    deduped: List[Dict[str, Any]] = []
    for r in filtered:
        if r["url"] not in seen:
            seen.add(r["url"])
            deduped.append(r)

    for entry in deduped:
        entry["content_hash"] = _fetch_and_hash(entry["url"])

    return deduped


# ---------------------------------------------------------------------------
# compare-hashes subcommand: doc-drift detection for audit-skill
# ---------------------------------------------------------------------------

def _load_doc_sources(raw_text: str, source_label: str) -> List[Any]:
    """Parse a compare-hashes input blob into a list of doc-source entries.

    Accepts either a top-level JSON array of `{url, content_hash}` entries or a
    top-level object with a `doc_sources` array (e.g. a skill's metadata.json).
    An object without `doc_sources` yields an empty list (nothing tracked).

    Raises ValueError on malformed JSON or an unexpected top-level shape.
    """
    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"malformed JSON in {source_label}: {exc}") from exc
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        entries = data.get("doc_sources")
        if entries is None:
            return []
        if not isinstance(entries, list):
            raise ValueError(f"`doc_sources` in {source_label} is not an array")
        return entries
    raise ValueError(
        f"{source_label} must be a JSON array or an object with a "
        f"`doc_sources` array; got {type(data).__name__}"
    )


def compare_doc_hashes(doc_sources: List[Any], fetch_null: bool = False) -> Dict[str, Any]:
    """Fetch/hash/compare each tracked doc source and categorize it.

    Deterministic: the same entries served the same upstream bytes always
    yield the same categorization. Every entry lands in exactly one bucket, so
    `stats.total_tracked` == the sum of the four category counts.

    With fetch_null, an entry with a null or missing content_hash is fetched
    too, so skipped_null_hash stays empty (#1267).
    """
    changed: List[Dict[str, Any]] = []
    unchanged: List[Dict[str, Any]] = []
    fetch_failed: List[Dict[str, Any]] = []
    skipped_null_hash: List[Dict[str, Any]] = []

    for entry in doc_sources:
        if not isinstance(entry, dict):
            fetch_failed.append(
                {"url": "", "old_hash": None, "reason": "invalid entry: not an object"}
            )
            continue
        url = entry.get("url")
        if not isinstance(url, str) or not url:
            fetch_failed.append({
                "url": url if isinstance(url, str) else "",
                "old_hash": entry.get("content_hash"),
                "reason": "invalid entry: missing url",
            })
            continue
        stored = entry.get("content_hash")
        if stored is None and not fetch_null:
            # No hash was recorded, so audit-skill skips the fetch; update-skill
            # passes fetch_null to compare it (#1267).
            skipped_null_hash.append({"url": url})
            continue
        new_hash, reason = _fetch_and_hash_reason(url)
        if new_hash is None:
            fetch_failed.append({"url": url, "old_hash": stored, "reason": reason})
        elif stored is not None and _normalize_hash(new_hash) == _normalize_hash(stored):
            unchanged.append({"url": url})
        else:
            changed.append({"url": url, "old_hash": stored, "new_hash": new_hash})

    changed.sort(key=lambda e: e["url"])
    unchanged.sort(key=lambda e: e["url"])
    fetch_failed.sort(key=lambda e: e["url"])
    skipped_null_hash.sort(key=lambda e: e["url"])

    total = len(changed) + len(unchanged) + len(fetch_failed) + len(skipped_null_hash)
    return {
        "changed": changed,
        "unchanged": unchanged,
        "fetch_failed": fetch_failed,
        "skipped_null_hash": skipped_null_hash,
        "stats": {
            "total_tracked": total,
            "changed": len(changed),
            "unchanged": len(unchanged),
            "fetch_failed": len(fetch_failed),
            "skipped_null_hash": len(skipped_null_hash),
        },
    }


def _cmd_compare_hashes(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="skf-detect-docs.py compare-hashes",
        description=(
            "Re-fetch each tracked doc URL, hash the response bytes, and "
            "compare against the stored content_hash to detect doc drift."
        ),
    )
    parser.add_argument(
        "source",
        help=(
            "path to a JSON file (array of {url, content_hash} entries, or an "
            "object with a doc_sources array such as metadata.json), or - to "
            "read that JSON from stdin"
        ),
    )
    parser.add_argument(
        "--fetch-null",
        action="store_true",
        help=(
            "fetch an entry recorded with a null content_hash too: changed "
            "(old_hash null) when it can be read, fetch_failed when not; "
            "update-skill passes it, audit-skill does not"
        ),
    )
    args = parser.parse_args(argv)

    if args.source == "-":
        raw = sys.stdin.read()
        label = "<stdin>"
    else:
        path = Path(args.source)
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError as exc:
            json.dump({"error": f"cannot read {path}: {exc}", "code": "READ_ERROR"}, sys.stderr)
            sys.stderr.write("\n")
            return 2
        label = str(path)

    try:
        doc_sources = _load_doc_sources(raw, label)
    except ValueError as exc:
        json.dump({"error": str(exc), "code": "INVALID_JSON"}, sys.stderr)
        sys.stderr.write("\n")
        return 2

    result = compare_doc_hashes(doc_sources, fetch_null=args.fetch_null)
    json.dump(result, sys.stdout, separators=(",", ":"))
    sys.stdout.write("\n")
    return 0


# ---------------------------------------------------------------------------
# Subcommand: refresh-hashes: record the hashes compare-hashes found changed
# ---------------------------------------------------------------------------

def refresh_doc_hashes(
    metadata: Dict[str, Any], comparison: Dict[str, Any], recorded_at: Optional[str] = None
) -> Tuple[Dict[str, Any], List[str], List[str]]:
    """(metadata with the changed documents' new hashes, refreshed urls, urls it does not track).

    Raises ValueError when `doc_sources` or `changed` is not an array.
    """
    entries = metadata.get("doc_sources")
    if entries is None:
        entries = []
    if not isinstance(entries, list):
        raise ValueError("`doc_sources` in the metadata is not an array")
    changed = comparison.get("changed")
    if not isinstance(changed, list):
        raise ValueError("the comparison has no `changed` array: is it compare-hashes output?")
    new_hashes = {
        e["url"]: e["new_hash"] for e in changed
        if isinstance(e, dict) and isinstance(e.get("url"), str) and isinstance(e.get("new_hash"), str)
    }
    stamp = recorded_at or datetime.now(timezone.utc).isoformat()
    refreshed: List[str] = []
    out: List[Any] = []
    for entry in entries:
        if isinstance(entry, dict) and entry.get("url") in new_hashes:
            entry = {**entry, "content_hash": new_hashes[entry["url"]], "recorded_at": stamp}
            refreshed.append(entry["url"])
        out.append(entry)
    not_found = sorted(url for url in new_hashes if url not in refreshed)
    return {**metadata, "doc_sources": out}, refreshed, not_found


def add_cited_sources(
    metadata: Dict[str, Any], records: Dict[str, Any], recorded_at: Optional[str] = None
) -> Tuple[Dict[str, Any], List[str], List[Dict[str, Any]]]:
    """(metadata with an entry appended for each document the records cite that `doc_sources` does not hold, the
    urls appended, the `{url, reason}` of each it could not fetch).

    The records cite each non-empty string of their `changed_urls`, then each export's non-empty `url`, compared
    as exact strings and the first of each kept. Each new one is fetched and hashed by `hash_urls`, the
    `compare-hashes` primitive, so the next comparison reads it too: `detected_via` `brief_doc_urls`,
    `content_hash` null when it cannot be fetched.

    Raises ValueError when `doc_sources`, `changed_urls` or `exports` is present and not an array.
    """
    entries = metadata.get("doc_sources")
    if entries is None:
        entries = []
    if not isinstance(entries, list):
        raise ValueError("`doc_sources` in the metadata is not an array")
    for key in ("changed_urls", "exports"):
        if records.get(key) is not None and not isinstance(records[key], list):
            raise ValueError(f"`{key}` in the records is not an array")
    cited = [u for u in records.get("changed_urls") or [] if isinstance(u, str) and u]
    cited += [e["url"] for e in records.get("exports") or []
              if isinstance(e, dict) and isinstance(e.get("url"), str) and e["url"]]
    tracked = {e.get("url") for e in entries if isinstance(e, dict)}
    new = list(dict.fromkeys(url for url in cited if url not in tracked))
    if not new:
        return {**metadata, "doc_sources": entries}, [], []
    hashed = hash_urls(new, recorded_at)
    added = [e["url"] for e in hashed["doc_sources"]]
    return {**metadata, "doc_sources": [*entries, *hashed["doc_sources"]]}, added, hashed["fetch_failed"]


def _cmd_refresh_hashes(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="skf-detect-docs.py refresh-hashes",
        description=(
            "Record in metadata.json's doc_sources the new content_hash of each "
            "document a compare-hashes run found changed, and start tracking "
            "each document the re-extraction records cite that it does not."
        ),
    )
    parser.add_argument("metadata", help="the skill's metadata.json, rewritten in place")
    parser.add_argument("--compare", required=True, help="the compare-hashes output for that metadata.json")
    parser.add_argument(
        "--records",
        help=(
            "update-skill's docs-only re-extraction records: each URL of their changed_urls and "
            "exports[].url that doc_sources does not hold is hashed and appended"
        ),
    )
    args = parser.parse_args(argv)

    path = Path(args.metadata)
    tmp = path.with_name(f".{path.name}.skf-{os.getpid()}-tmp")
    added: List[str] = []
    fetch_failed: List[Dict[str, Any]] = []
    try:
        metadata = json.loads(path.read_text(encoding="utf-8"))
        comparison = json.loads(Path(args.compare).read_text(encoding="utf-8"))
        if not isinstance(metadata, dict) or not isinstance(comparison, dict):
            raise ValueError("metadata.json and the comparison must each hold a JSON object")
        records = None
        if args.records is not None:
            records = json.loads(Path(args.records).read_text(encoding="utf-8"))
            if not isinstance(records, dict):
                raise ValueError("the records must hold a JSON object")
        stamp = datetime.now(timezone.utc).isoformat()
        updated, refreshed, not_found = refresh_doc_hashes(metadata, comparison, stamp)
        if records is not None:
            updated, added, fetch_failed = add_cited_sources(updated, records, stamp)
        tmp.write_bytes((json.dumps(updated, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
        os.replace(tmp, path)
    except (OSError, ValueError) as exc:
        if tmp.exists():
            tmp.unlink()
        json.dump({"error": str(exc), "code": "REFRESH_FAILED"}, sys.stderr)
        sys.stderr.write("\n")
        return 2
    json.dump({"metadata": path.as_posix(), "refreshed": refreshed, "not_found": not_found, "added": added,
               "fetch_failed": fetch_failed}, sys.stdout)
    sys.stdout.write("\n")
    return 0


# ---------------------------------------------------------------------------
# Subcommand: hash-urls (docs-only doc_sources from the brief's doc_urls)
# ---------------------------------------------------------------------------

# `doc_sources[].detected_via` value for entries that come from the brief's
# `doc_urls` (and the subpages step 3c fetched from them, and the documents an
# update-skill run cites first) rather than from repository detection. Listed
# in shared/references/skill-sections.md.
BRIEF_DOC_URLS_DETECTED_VIA = "brief_doc_urls"


def _load_url_list(raw_text: str, source_label: str) -> List[Any]:
    """Parse a hash-urls input blob into a list of URL entries.

    Accepts a top-level JSON array whose items are URL strings or objects
    with a `url` key (the brief's `doc_urls[]` entry shape), or a top-level
    object with a `doc_urls` array (the brief block itself). An object without
    `doc_urls` yields an empty list (nothing to hash).

    Raises ValueError on malformed JSON or an unexpected top-level shape.
    """
    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"malformed JSON in {source_label}: {exc}") from exc
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        entries = data.get("doc_urls")
        if entries is None:
            return []
        if not isinstance(entries, list):
            raise ValueError(f"`doc_urls` in {source_label} is not an array")
        return entries
    raise ValueError(
        f"{source_label} must be a JSON array or an object with a "
        f"`doc_urls` array; got {type(data).__name__}"
    )


def hash_urls(entries: List[Any], recorded_at: Optional[str] = None) -> Dict[str, Any]:
    """Fetch and hash each URL into a compile-time `doc_sources[]` entry.

    Byte-symmetric with `compare_doc_hashes`: both go through
    `_fetch_and_hash_reason`, so a hash recorded here reads as `unchanged` at
    audit time for unchanged bytes. URLs keep their input order (brief order,
    then discovered subpages) and are deduplicated on first occurrence. A URL
    that cannot be fetched still gets an entry with `content_hash: None`, which
    the audit side skips rather than reporting as drift.
    """
    stamp = recorded_at or datetime.now(timezone.utc).isoformat()
    doc_sources: List[Dict[str, Any]] = []
    fetch_failed: List[Dict[str, Any]] = []
    seen: set = set()
    invalid = 0
    for entry in entries:
        url = entry.get("url") if isinstance(entry, dict) else entry
        if not isinstance(url, str) or not url.strip():
            invalid += 1
            continue
        if url in seen:
            continue
        seen.add(url)
        content_hash, reason = _fetch_and_hash_reason(url)
        doc_sources.append({
            "url": url,
            "detected_via": BRIEF_DOC_URLS_DETECTED_VIA,
            "content_hash": content_hash,
            "recorded_at": stamp,
        })
        if content_hash is None:
            fetch_failed.append({"url": url, "reason": reason})
    return {
        "doc_sources": doc_sources,
        "fetch_failed": fetch_failed,
        "stats": {
            "total": len(doc_sources),
            "hashed": len(doc_sources) - len(fetch_failed),
            "fetch_failed": len(fetch_failed),
            "invalid": invalid,
        },
    }


def _cmd_hash_urls(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="skf-detect-docs.py hash-urls",
        description=(
            "Fetch each documentation URL, hash the response bytes, and emit "
            "compile-time doc_sources entries (detected_via: brief_doc_urls) "
            "for a docs-only skill."
        ),
    )
    parser.add_argument(
        "source",
        help=(
            "path to a JSON file (array of URL strings or {url, ...} objects, "
            "or an object with a doc_urls array such as the brief's block), "
            "or - to read that JSON from stdin"
        ),
    )
    args = parser.parse_args(argv)

    if args.source == "-":
        raw = sys.stdin.read()
        label = "<stdin>"
    else:
        path = Path(args.source)
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError as exc:
            json.dump({"error": f"cannot read {path}: {exc}", "code": "READ_ERROR"}, sys.stderr)
            sys.stderr.write("\n")
            return 2
        label = str(path)

    try:
        entries = _load_url_list(raw, label)
    except ValueError as exc:
        json.dump({"error": str(exc), "code": "INVALID_JSON"}, sys.stderr)
        sys.stderr.write("\n")
        return 2

    result = hash_urls(entries)
    json.dump(result, sys.stdout, separators=(",", ":"))
    sys.stdout.write("\n")
    return 0


# ---------------------------------------------------------------------------
# Subcommand: readme-entry, the README entry create-skill step 5a adds
# ---------------------------------------------------------------------------

# `doc_sources[].detected_via` of that entry. Listed in
# shared/references/skill-sections.md.
README_ALWAYS_DETECTED_VIA = "readme_always"

# Serves a GitHub repository's files as they are, one path per ref.
RAW_GITHUB = "https://raw.githubusercontent.com"

# A GitHub repository as a brief's source_repo names it: an https, ssh or git
# URL, the scp-like `git@github.com:owner/repo`, `github.com/owner/repo`, or
# the `owner/repo` shorthand. A trailing `.git` or `/` is not part of the
# name, which may itself hold dots (`vercel/next.js`).
_GITHUB_REPO_RE = re.compile(
    r"^(?:(?:https?|ssh|git)://(?:[^@/\s]+@)?(?:www\.)?github\.com(?::\d+)?/"
    r"|[^@/\s:]+@github\.com:"
    r"|(?:www\.)?github\.com/)?"
    rf"([A-Za-z0-9][A-Za-z0-9_-]*)/({_GITHUB_NAME})(?:\.git)?/?$",
    re.IGNORECASE | re.ASCII,
)

# The README a folder shows, in the order it is picked: README.md in any
# letter case, then a README with no language suffix (README.rst,
# README.markdown, README), then any other README, such as a translation
# (README-ja.md), which sorts before README.md by name.
_README_PREFERENCE = (
    re.compile(r"^readme\.md$", re.IGNORECASE),
    re.compile(r"^readme(?:\.[A-Za-z0-9]+)?$", re.IGNORECASE),
    re.compile(r"^readme", re.IGNORECASE),
)


def parse_github_repo(source_repo: str) -> Optional[Tuple[str, str]]:
    """(owner, repo) of the GitHub repository `source_repo` names, else None."""
    m = _GITHUB_REPO_RE.match((source_repo or "").strip())
    if not m or m.group(2) in (".", ".."):
        return None
    return m.group(1), m.group(2)


def pick_readme(names: List[str]) -> Optional[str]:
    """The README among a folder's top-level file names, by _README_PREFERENCE."""
    ordered = sorted(names)
    for pattern in _README_PREFERENCE:
        for name in ordered:
            if pattern.match(name):
                return name
    return None


def _local_files(folder: Path) -> List[str]:
    try:
        return [p.name for p in folder.iterdir() if p.is_file()]
    except OSError:
        return []


def _github_files(owner: str, repo: str, ref: str) -> List[str]:
    """Names of the files at the top of the repository at `ref`; [] when gh cannot list them."""
    query = "" if ref == "HEAD" else "?ref=" + urllib.parse.quote(ref, safe="")
    raw = _run_gh(["api", f"repos/{owner}/{repo}/contents{query}",
                   "--jq", '.[] | select(.type == "file") | .name'])
    return raw.splitlines() if raw else []


def brief_source(path: str) -> Tuple[str, Optional[str]]:
    """The source_repo and the target_ref (None when it has none) of the skill brief at `path`, as
    skf-resolve-authoritative-files.py's parse_brief_yaml reads a brief. Raises ValueError for a file that cannot be
    read or parsed, and for a brief that names no source_repo."""
    label = Path(path).as_posix()
    resolver = _brief_reader()
    try:
        brief = resolver.parse_brief_yaml(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, resolver.yaml.YAMLError) as exc:
        raise ValueError(f"cannot read {label}: {exc}") from exc
    source_repo = brief.get("source_repo") if isinstance(brief, dict) else None
    if not isinstance(source_repo, str) or not source_repo.strip():
        raise ValueError(f"{label} names no source_repo")
    target_ref = brief.get("target_ref")
    return source_repo, target_ref if isinstance(target_ref, str) else None


def brief_source_repo(path: str) -> str:
    """brief_source's source_repo alone."""
    return brief_source(path)[0]


def readme_url(source_repo: str, ref: str, local_root: Optional[str] = None) -> Optional[str]:
    """The URL of the README entry, or None for a source that is neither local nor on GitHub.

    See the readme-entry section of the module docstring.
    """
    ref = (ref or "").strip()
    if ref.lower() in ("", "null", "none", "head"):
        ref = "HEAD"
    root = Path(local_root.strip()) if local_root and local_root.strip() else None
    if ref.lower() == "local":
        # Written as _fetch_and_hash reads it back: `file://` and the path, never percent-encoded, in the form
        # that leaves the home folder's name out of the metadata.json it ships in.
        folder = Path(os.path.abspath(root if root is not None else (source_repo or "").strip()))
        readme = folder / (pick_readme(_local_files(folder)) or "README.md")
        return _source_root_helper().record("file://" + readme.as_posix(), os.getcwd())
    parsed = parse_github_repo(source_repo)
    if parsed is None:
        return None
    owner, repo = parsed
    names = _local_files(root) if root is not None and root.is_dir() else _github_files(owner, repo, ref)
    name = pick_readme(names) or "README.md"
    return (f"{RAW_GITHUB}/{owner}/{repo}/{urllib.parse.quote(ref, safe='/@+')}/"
            f"{urllib.parse.quote(name, safe='')}")


def readme_entry(source_repo: str, ref: str, local_root: Optional[str] = None,
                 recorded_at: Optional[str] = None) -> Dict[str, Any]:
    """The readme-entry output: hash_urls for the README URL, its entry marked readme_always."""
    url = readme_url(source_repo, ref, local_root)
    if url is None:
        result = hash_urls([], recorded_at)
        result["skip_reason"] = "not-github"
        return result
    result = hash_urls([url], recorded_at)
    for entry in result["doc_sources"]:
        entry["detected_via"] = README_ALWAYS_DETECTED_VIA
    result["skip_reason"] = None
    return result


def _cmd_readme_entry(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="skf-detect-docs.py readme-entry",
        description=(
            "Pick a skill source's README and emit its doc_sources entry "
            "(detected_via: readme_always): the raw GitHub file at --ref, or a "
            "file:// URL for a local source, hashed as compare-hashes hashes it."
        ),
    )
    parser.add_argument("--source-repo", required=True, help="the brief's source_repo")
    parser.add_argument(
        "--ref", required=True,
        help="the ref the skill was built from: a tag, branch or commit, HEAD "
             "for the default branch, local for a local source",
    )
    parser.add_argument(
        "--local-root", default=None,
        help="the folder the source was read from, when it is a local folder; "
             "the README is picked from its files",
    )
    args = parser.parse_args(argv)

    result = readme_entry(args.source_repo, args.ref, args.local_root)
    json.dump(result, sys.stdout, separators=(",", ":"))
    sys.stdout.write("\n")
    return 0


# ---------------------------------------------------------------------------
# Subcommand: record-sources, the doc_sources write create-skill step 5a runs
# ---------------------------------------------------------------------------

# The keys each recorded doc_sources[] entry holds, in this order.
DOC_SOURCE_KEYS = ("url", "detected_via", "content_hash", "recorded_at")


class RecordSourcesError(Exception):
    """A record-sources failure: `code` is the error code printed with the message."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _is_readme_url(url: str) -> bool:
    """True when the URL's last path segment is README.md in any letter case."""
    path = urllib.parse.urlsplit(url).path
    return path.rsplit("/", 1)[-1].lower() == "readme.md"


def _recorded_entries(entries: List[Any], stamp: str) -> List[Dict[str, Any]]:
    """Each entry cut to DOC_SOURCE_KEYS, recorded_at stamped where missing, first of each url kept."""
    out: List[Dict[str, Any]] = []
    seen: set = set()
    for index, entry in enumerate(entries):
        url = entry.get("url") if isinstance(entry, dict) else None
        if not isinstance(url, str) or not url.strip():
            raise RecordSourcesError("INVALID_INPUT", f"doc source entry {index} has no url string")
        url = _source_root_helper().without_login(url, page=True)
        if url in seen:
            continue
        seen.add(url)
        recorded = {**{key: entry.get(key) for key in DOC_SOURCE_KEYS}, "url": url}
        if not recorded["recorded_at"]:
            recorded["recorded_at"] = stamp
        out.append(recorded)
    return out


def _with_doc_sources(metadata: Dict[str, Any], doc_sources: List[Dict[str, Any]]) -> Dict[str, Any]:
    """metadata with doc_sources replaced where it stands, else before generated_by, else last."""
    if "doc_sources" in metadata:
        return {key: (doc_sources if key == "doc_sources" else value) for key, value in metadata.items()}
    out: Dict[str, Any] = {}
    for key, value in metadata.items():
        if key == "generated_by":
            out["doc_sources"] = doc_sources
        out[key] = value
    out.setdefault("doc_sources", doc_sources)
    return out


def record_sources(
    metadata: Dict[str, Any],
    detected: List[Any],
    source_repo: Optional[str] = None,
    ref: Optional[str] = None,
    local_root: Optional[str] = None,
    recorded_at: Optional[str] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """(metadata with its new doc_sources, the summary fields of the output).

    See the record-sources section of the module docstring. Raises
    RecordSourcesError (INVALID_INPUT) for an entry with no url string.
    """
    stamp = recorded_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    entries = _recorded_entries(detected, stamp)
    skip_reason = None
    if source_repo is not None and not any(_is_readme_url(e["url"]) for e in entries):
        readme = readme_entry(source_repo, ref or "", local_root, stamp)
        skip_reason = readme.get("skip_reason")
        known = {e["url"] for e in entries}
        entries.extend(e for e in _recorded_entries(readme["doc_sources"], stamp) if e["url"] not in known)
    readme_tracked = any(
        _is_readme_url(e["url"]) or e.get("detected_via") == README_ALWAYS_DETECTED_VIA for e in entries
    )
    summary = {"count": len(entries), "readme_tracked": readme_tracked, "skip_reason": skip_reason}
    return _with_doc_sources(metadata, entries), summary


def _write_json(path: Path, data: Dict[str, Any]) -> None:
    """Write `data` as the extraction inventory writes metadata.json: a temporary file, then one rename."""
    tmp = path.with_name(f".{path.name}.skf-{os.getpid()}-tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, path)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def _cmd_record_sources(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="skf-detect-docs.py record-sources",
        description=(
            "Write a skill's doc_sources (the detected entries, plus the README "
            "entry when --source-repo is given) into its metadata.json."
        ),
        epilog=_doc_section("record-sources"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("metadata", help="the staged metadata.json, rewritten in place")
    parser.add_argument(
        "--detected", default=None,
        help="the detect array, or the hash-urls object, whose entries are recorded",
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--source-repo", default=None, help="the brief's source_repo, to track its README")
    source.add_argument("--brief", default=None, help="the skill brief, whose source_repo is read in place of "
                                                      "--source-repo")
    parser.add_argument("--ref", default=None,
                        help="the ref the skill was built from (with --source-repo or --brief)")
    parser.add_argument("--local-root", default=None,
                        help="the folder the source was read from (with --source-repo or --brief)")
    args = parser.parse_args(argv)
    has_source = args.source_repo is not None or args.brief is not None
    if not has_source and (args.ref is not None or args.local_root is not None):
        parser.error("--ref and --local-root need --source-repo or --brief")
    if has_source and args.ref is None:
        parser.error("--source-repo and --brief need --ref")

    path = Path(args.metadata)
    try:
        try:
            metadata = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            raise RecordSourcesError("METADATA_UNREADABLE", f"cannot read {path.as_posix()}: {exc}") from exc
        if not isinstance(metadata, dict):
            raise RecordSourcesError("METADATA_UNREADABLE", f"{path.as_posix()} does not hold a JSON object")
        detected: List[Any] = []
        if args.detected is not None:
            label = Path(args.detected).as_posix()
            try:
                detected = _load_doc_sources(Path(args.detected).read_text(encoding="utf-8"), label)
            except (OSError, UnicodeDecodeError, ValueError) as exc:
                raise RecordSourcesError("INVALID_INPUT", f"cannot read {label}: {exc}") from exc
        source_repo = args.source_repo
        if args.brief is not None:
            try:
                source_repo = brief_source_repo(args.brief)
            except ValueError as exc:
                raise RecordSourcesError("INVALID_INPUT", str(exc)) from exc
        updated, summary = record_sources(metadata, detected, source_repo, args.ref, args.local_root)
        try:
            _write_json(path, updated)
        except OSError as exc:
            raise RecordSourcesError("WRITE_FAILED", f"cannot write {path.as_posix()}: {exc}") from exc
    except RecordSourcesError as exc:
        json.dump({"error": str(exc), "code": exc.code}, sys.stderr)
        sys.stderr.write("\n")
        return 2
    json.dump({"metadata": path.as_posix(), **summary}, sys.stdout)
    sys.stdout.write("\n")
    return 0


# ---------------------------------------------------------------------------
# Subcommand: page-metrics, the root-page test create-skill step 3c runs
# ---------------------------------------------------------------------------

# A page is a navigation hub when more than this share of its non-empty
# lines are links (trigger 1), or a landing page when it has fewer words
# than ROOT_WORD_LIMIT (trigger 2).
LINK_RATIO_THRESHOLD = 0.7
ROOT_WORD_LIMIT = 2000

_FENCE_OPEN_RE = re.compile(r"^\s*(`{3,}|~{3,})")
_SIGNATURE_RE = re.compile(r"(?<![A-Za-z0-9_])(?:def|function|fn|func|export) ")
# A markdown link that is not an image: `[text](target)`, the target
# optionally followed by a quoted title.
_LINK_RE = re.compile(r"(?<!!)\[([^\]]*)\]\(\s*[^)\s]*(?:\s+\"[^\"]*\")?\s*\)")
_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
_LINE_MARKER_RE = re.compile(r"^(?:>\s*)*(?:#{1,6}\s+|[-*+]\s+|\d+[.)]\s+)?")
_WORD_RE = re.compile(r"[^\W_]+(?:['’-][^\W_]+)*")


def _table_separator(line: str) -> bool:
    """A markdown table's separator row: pipes, dashes, colons and spaces
    only, with at least one pipe and three dashes in a row."""
    text = line.strip()
    return "|" in text and "---" in text and set(text) <= set("|-: \t")


def _link_line(line: str) -> bool:
    """True for a line that holds markdown links and no other text."""
    text = _LINE_MARKER_RE.sub("", line.strip(), count=1)
    if not _LINK_RE.search(text):
        return False
    return not re.search(r"[^\W_]", _LINK_RE.sub("", text))


def _root_like(path: str) -> Tuple[int, bool]:
    """(path segments, root-like) for a URL path."""
    segments = [s for s in path.split("/") if s]
    return len(segments), len(segments) <= 1 or path.endswith(("/", "/index", "/index.html"))


def page_metrics(url: str, markdown: str) -> Dict[str, Any]:
    """Measure a fetched page for the step 3c subpage decision."""
    segments, root_like = _root_like(urllib.parse.urlsplit(url.strip()).path)
    lines = markdown.splitlines()
    fences = 0
    open_fence: Optional[str] = None
    for line in lines:
        m = _FENCE_OPEN_RE.match(line)
        if not m:
            continue
        mark = m.group(1)
        if open_fence is None:
            open_fence = mark
            fences += 1
        elif mark[0] == open_fence[0] and len(mark) >= len(open_fence):
            open_fence = None
    table_rows = sum(1 for line in lines if _table_separator(line))
    signature_hits = len(_SIGNATURE_RE.findall(markdown))
    non_empty = [line for line in lines if line.strip()]
    link_lines = sum(1 for line in non_empty if _link_line(line))
    ratio = link_lines / len(non_empty) if non_empty else 0.0
    visible = _LINK_RE.sub(lambda m: " " + m.group(1) + " ", _IMAGE_RE.sub(lambda m: " " + m.group(1) + " ", markdown))
    words = len(_WORD_RE.findall(visible))
    trigger1 = (root_like and fences == 0 and table_rows == 0 and signature_hits == 0
                and ratio > LINK_RATIO_THRESHOLD)
    trigger2 = root_like and words < ROOT_WORD_LIMIT
    return {
        "url": url,
        "path_segments": segments,
        "root_like": root_like,
        "code_fences": fences,
        "table_rows": table_rows,
        "signature_hits": signature_hits,
        "link_lines": link_lines,
        "non_empty_lines": len(non_empty),
        "link_line_ratio": round(ratio, 4),
        "word_count": words,
        "trigger1": trigger1,
        "trigger2": trigger2,
        "discover_subpages": trigger1 or trigger2,
    }


def _read_source(source: str) -> Tuple[Optional[str], Optional[str]]:
    """(text, None) of a file or of stdin for `-`, gunzipped first when it is
    gzip compressed (a `.xml.gz` sitemap); (None, error) when it cannot be
    read or decoded as UTF-8."""
    text, error, _ = _read_source_gzip(source)
    return text, error


def _read_source_gzip(source: str) -> Tuple[Optional[str], Optional[str], bool]:
    """_read_source's (text, error), and whether the input was gzip compressed."""
    label = "<stdin>" if source == "-" else source
    gzipped = False
    try:
        if source == "-":
            stream = getattr(sys.stdin, "buffer", None)  # an in-process test double has none
            data = stream.read() if stream is not None else sys.stdin.read().encode("utf-8")
        else:
            data = Path(source).read_bytes()
        if data[:2] == b"\x1f\x8b":
            data, gzipped = gzip.decompress(data), True
        return data.decode("utf-8-sig"), None, gzipped
    except (OSError, EOFError, zlib.error, UnicodeDecodeError) as exc:
        return None, f"cannot read {label}: {exc}", gzipped


def _doc_section(name: str) -> str:
    """The module docstring's section on one subcommand, shown by its --help."""
    m = re.search(rf"^Subcommand: {re.escape(name)}\n-+\n(.*?)(?=^-{{10,}}\n|\Z)", __doc__ or "", re.S | re.M)
    return m.group(1).strip() if m else ""


def _cmd_page_metrics(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="skf-detect-docs.py page-metrics",
        description=(
            "Measure a fetched documentation page (saved as markdown) and say "
            "whether create-skill step 3c should look for its subpages."
        ),
        epilog=_doc_section("page-metrics"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--url", required=True, help="the URL the page was fetched from")
    parser.add_argument("source", help="the page's markdown file, or - to read it from stdin")
    args = parser.parse_args(argv)

    text, error = _read_source(args.source)
    if text is None:
        json.dump({"error": error, "code": "READ_ERROR"}, sys.stderr)
        sys.stderr.write("\n")
        return 2
    json.dump(page_metrics(args.url, text), sys.stdout, separators=(",", ":"))
    sys.stdout.write("\n")
    return 0


# ---------------------------------------------------------------------------
# Subcommand: filter-urls, the subpages step 3c may fetch for a root page
# ---------------------------------------------------------------------------

# Multi-label suffixes a documentation site is often hosted under: each name
# directly below one of them is another owner's site
# (`project.readthedocs.io` and `other.readthedocs.io` are two sites). A
# small stand-in for the public suffix list, which the script does not ship.
HOSTED_SUFFIXES = frozenset({
    "github.io", "gitlab.io", "codeberg.page", "readthedocs.io", "readthedocs-hosted.com",
    "netlify.app", "vercel.app", "pages.dev", "workers.dev", "web.app", "firebaseapp.com",
    "herokuapp.com", "gitbook.io", "mintlify.app", "azurewebsites.net", "cloudfront.net",
    "surge.sh", "fly.dev", "onrender.com", "blogspot.com", "appspot.com", "hf.space",
    "streamlit.app", "glitch.me", "sourceforge.io",
})
# Second-level labels country-code domains register names under (`co.uk`,
# `com.au`): the registrable name is one label further left.
_CCTLD_SECOND_LEVELS = frozenset({
    "ac", "co", "com", "edu", "go", "gob", "gov", "ltd", "mil", "ne", "net", "nom", "or", "org", "plc",
})
# Path segments that name a page with no API content.
SUBPAGE_EXCLUDED_WORDS = ("blog", "changelog", "pricing", "about", "careers")
# Words in a URL path or title that point at API documentation. A word
# matches when it starts with one (`configuration`, `methods`).
API_TERMS = ("api", "reference", "quickstart", "setup", "config", "getting-started", "guide", "sdk",
             "method", "function")

_LOC_RE = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.IGNORECASE)
_IPV4_RE = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")


def registrable_domain(host: str) -> str:
    """The registrable domain of a host name, by the heuristic in the
    filter-urls section of the module docstring."""
    host = (host or "").strip().lower().rstrip(".")
    labels = host.split(".")
    if ":" in host or _IPV4_RE.match(host) or len(labels) <= 2:
        return host
    last_two = ".".join(labels[-2:])
    if last_two in HOSTED_SUFFIXES or (len(labels[-1]) == 2 and labels[-2] in _CCTLD_SECOND_LEVELS):
        return ".".join(labels[-3:])
    return last_two


def _excluded_path(path: str) -> bool:
    """True when a path segment, less its file extension, is one of SUBPAGE_EXCLUDED_WORDS."""
    for segment in path.lower().split("/"):
        stem = segment.rsplit(".", 1)[0] if "." in segment else segment
        if stem in SUBPAGE_EXCLUDED_WORDS:
            return True
    return False


def _api_terms(path: str, title: str) -> List[str]:
    """The API_TERMS a URL path or title holds, as whole words (a word may go on: `configuration`)."""
    words = re.findall(r"[a-z0-9]+", (path + " " + title).lower())
    found = []
    for term in API_TERMS:
        parts = term.split("-")
        for i in range(len(words) - len(parts) + 1):
            head = words[i:i + len(parts)]
            if head[:-1] == parts[:-1] and head[-1].startswith(parts[-1]):
                found.append(term)
                break
    return found


def _candidate_urls(text: str, source_label: str, markdown: bool = False) -> List[Tuple[str, Optional[str]]]:
    """(url, title) pairs from a sitemap, a JSON list or map result, or one
    URL per line; with `markdown` (an llms.txt), from a Markdown text's links
    (none inside its code) instead, or its lines when it has no link.

    Raises ValueError on malformed JSON or a JSON shape with no URL list.
    """
    if markdown:
        return _markdown_links(text) or [(line.strip(), None) for line in text.splitlines() if line.strip()]
    stripped = text.lstrip()
    if stripped.startswith("<"):
        return [(m.group(1).replace("&amp;", "&"), None) for m in _LOC_RE.finditer(text)]
    if stripped.startswith(("[", "{")):
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"malformed JSON in {source_label}: {exc}") from exc
        if isinstance(data, dict):
            items = next((data[k] for k in ("links", "urls") if isinstance(data.get(k), list)), None)
            if items is None:
                raise ValueError(f"{source_label} holds no `links` or `urls` array")
            data = items
        if not isinstance(data, list):
            raise ValueError(f"{source_label} must be a JSON array of URLs")
        out: List[Tuple[str, Optional[str]]] = []
        for item in data:
            if isinstance(item, str):
                out.append((item, None))
            elif isinstance(item, dict) and isinstance(item.get("url"), str):
                title = item.get("title")
                out.append((item["url"], title if isinstance(title, str) else None))
        return out
    return [(line.strip(), None) for line in text.splitlines() if line.strip()]


def _whatwg_path(parts: urllib.parse.SplitResult) -> urllib.parse.SplitResult:
    """An http(s) URL's parts with each backslash in its path read as `/`,
    as a WHATWG URL parser (a browser, Node's fetch, Firecrawl) reads it:
    `/docs\\api` is the page `/docs/api`. A backslash anywhere else stays,
    for shell_encoded to percent-encode."""
    if parts.scheme.lower() in ("http", "https") and "\\" in parts.path:
        return parts._replace(path=parts.path.replace("\\", "/"))
    return parts


def _whatwg_url(url: str) -> str:
    """A URL with its path read as _whatwg_path reads it, else as it was."""
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return url
    read = _whatwg_path(parts)
    return url if read is parts else urllib.parse.urlunsplit(read)


def _url_key(parts: urllib.parse.SplitResult) -> str:
    """A URL as filter-urls compares it: scheme and host in lower case, no
    default port, no `#fragment`."""
    return parts._replace(scheme=parts.scheme.lower(), netloc=_netloc_key(parts), fragment="").geturl()


def filter_urls(root: str, candidates: List[Tuple[str, Optional[str]]],
                robots: Optional["_Robots"] = None) -> Dict[str, Any]:
    """Cut subpage candidates to the root page's site, drop non-API pages and,
    when a robots.txt was read, each URL on its site it disallows."""
    root_parts = _whatwg_path(urllib.parse.urlsplit(root.strip()))
    if root_parts.scheme.lower() not in ("http", "https") or not root_parts.hostname:
        raise ValueError(f"root is not an http or https URL: {root!r}")
    domain = registrable_domain(root_parts.hostname)
    root_key = shell_encoded(_url_key(root_parts)).rstrip("/")
    stats = {"input": len(candidates), "kept": 0, "other_domain": 0, "excluded_path": 0,
             "not_http": 0, "duplicate": 0, "root": 0, "sitemap": 0}
    kept: List[Dict[str, Any]] = []
    sitemaps: List[str] = []
    disallowed: List[str] = []
    read_robots = robots is not None and robots.read
    if read_robots:
        stats["disallowed"] = 0
    seen: set = set()
    for url, title in candidates:
        url = url.strip()
        if url.startswith("/"):
            # A crawl may list a page by its path: read it against the root.
            url = urllib.parse.urljoin(root.strip(), url)
        try:
            parts = _whatwg_path(urllib.parse.urlsplit(url))
            host = parts.hostname
        except ValueError:
            parts, host = None, None
        if parts is None or parts.scheme.lower() not in ("http", "https") or not host:
            stats["not_http"] += 1
            continue
        # The URL as printed: each check below reads this key alone, so a
        # variant (`api#$x`, `a b`) is a repeat of the page it names.
        key = shell_encoded(_url_key(parts))
        if key.rstrip("/") == root_key:
            stats["root"] += 1
            continue
        if key in seen:
            stats["duplicate"] += 1
            continue
        seen.add(key)
        if registrable_domain(host) != domain:
            stats["other_domain"] += 1
            continue
        if read_robots and not robots.allows(key):
            stats["disallowed"] += 1
            disallowed.append(key)
            continue
        if parts.path.lower().endswith((".xml", ".xml.gz")):
            # A sitemap index lists sitemaps, not pages.
            sitemaps.append(key)
            stats["sitemap"] += 1
            continue
        if _excluded_path(parts.path):
            stats["excluded_path"] += 1
            continue
        kept.append({"url": key, "title": title, "terms": _api_terms(parts.path, title or "")})
    stats["kept"] = len(kept)
    result = {"root": root, "registrable_domain": domain, "kept": kept, "sitemaps": sitemaps, "stats": stats}
    if read_robots:
        result["disallowed"] = disallowed
    return result


def _cmd_filter_urls(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="skf-detect-docs.py filter-urls",
        description=(
            "Keep the subpage URLs on a documentation root page's own site "
            "(its registrable domain) and drop pages with no API content."
        ),
        epilog=_doc_section("filter-urls"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--root", required=True, help="the root page's URL")
    parser.add_argument("--robots", default=None,
                        help="the root site's robots.txt as fetched (a file): a URL on that site it disallows is "
                             "dropped; a missing, empty or unreadable one reads as none")
    parser.add_argument("--user-agent", default=None,
                        help="the user agent the fetch tool sends: robots.txt's rules for it apply, else those for *")
    parser.add_argument("--from", dest="from_url", default=None,
                        help="the URL the input was fetched from: an llms-full.txt or llms.txt there is checked "
                             "before it is used")
    parser.add_argument(
        "source",
        help=(
            "a sitemap.xml, a JSON array of URLs or {url, title} objects (or an "
            "object with a links or urls array), an llms.txt (read as Markdown "
            "with --from naming it), or one URL per line; - for stdin"
        ),
    )
    args = parser.parse_args(argv)

    text, error, gzipped = _read_source_gzip(args.source)
    if text is None:
        json.dump({"error": error, "code": "READ_ERROR"}, sys.stderr)
        sys.stderr.write("\n")
        return 2
    label = "<stdin>" if args.source == "-" else args.source
    try:
        source = llms_source(args.root, args.from_url, text, gzipped) if args.from_url else None
        unread = source is not None and (not source["used"] or source["kind"] == "llms-full")
        markdown = source is not None and source["kind"] == "llms"
        robots = _Robots(args.root, _robots_text(args.robots), args.user_agent)
        result = filter_urls(args.root, [] if unread else _candidate_urls(text, label, markdown), robots)
    except ValueError as exc:
        json.dump({"error": str(exc), "code": "INVALID_INPUT"}, sys.stderr)
        sys.stderr.write("\n")
        return 2
    if source is not None:
        if source["kind"] == "llms" and source["used"] and not result["kept"]:
            source.update(used=False, reason="keeps no page")
        result["from"] = source
    json.dump(result, sys.stdout, separators=(",", ":"))
    sys.stdout.write("\n")
    return 0


# ---------------------------------------------------------------------------
# Subcommand: docs-ladder, the cheap discovery files tried before a sitemap
# ---------------------------------------------------------------------------

# The llms files tried for a documentation root, full text first.
LLMS_FILES = ("llms-full.txt", "llms.txt")
# A larger llms-full.txt is not used: step 3c would copy it whole as one
# page, and past about ten pages' worth it no longer fits the context a
# skill is compiled in. The ladder then tries llms.txt, whose pages step 3c
# chooses from.
LLMS_FULL_MAX_BYTES = 512 * 1024
# The last segment of a root's path is a page, not a folder, only with one
# of these extensions: `/docs/index.html` is a page, `/3.12` a folder.
PAGE_EXTENSIONS = frozenset({"html", "htm", "md", "mdx", "php", "asp", "aspx", "txt"})

# robots.txt is read up to this size, the least RFC 9309 asks a crawler to read.
ROBOTS_MAX_BYTES = 500 * 1024
# The Sitemap URLs of a robots.txt the ladder lists, those under the docs
# folder first: step 3c fetches each one.
ROBOTS_SITEMAPS_MAX = 5
# The wildcard rule pieces one robots.txt may cost to read, all URLs of a
# call together: about ten seconds of finds. A sitemap of 5,000 URLs under
# 100 rules that start with `/*` costs 1,000,000 (measured).
ROBOTS_MATCH_BUDGET = 20_000_000

_ROBOTS_LINE_RE = re.compile(r"^\s*([A-Za-z-]+)\s*:(.*)$")
# A Markdown link that is not an image: its text (on one line) and its
# target, less any <> and title. The text holds no `[`, so a scan from a `[`
# stops at the next one, and the target is read whole or not at all
# (possessive), so a file of unclosed brackets costs one pass, not a scan of
# each target from each `[` before it.
_MD_TARGET_RE = re.compile(
    r"(?<!!)\[([^\[\]\n]{0,500})\]\(\s*<?([^\s()<>]{1,2048}+)>?(?:\s+(?:\"[^\"\n]{0,1000}\"|'[^'\n]{0,1000}'))?\s*\)")
_NAMED_URL_RE = re.compile(r"https?://[^\s<>()\[\]\"'`]+")
# What a shell reads inside the quotes step 3c types a URL in: a quote, a
# backtick, `$`, a backslash, whitespace (`\s` is str.isspace) and the
# control characters (Unicode category Cc).
_SHELL_READ_RE = re.compile(r"[\"'`$\\\s\x00-\x1f\x7f-\x9f]")


def docs_folder(root: str) -> str:
    """The folder a documentation root's pages sit under: the root's path
    when it ends with `/`, the folder above a last segment with a page
    extension (PAGE_EXTENSIONS: `/docs/index.html`), else the path read as
    a folder (`/docs`, `/intro`, and a version such as `/3.12` or `/v2.3`)."""
    path = _whatwg_path(urllib.parse.urlsplit(root.strip())).path or "/"
    if path.endswith("/"):
        return path
    head, _, last = path.rpartition("/")
    _, dot, extension = last.rpartition(".")
    return head + "/" if dot and extension.lower() in PAGE_EXTENSIONS else path + "/"


def _percent(match: "re.Match[str]") -> str:
    return urllib.parse.quote(match.group(), safe="")


def shell_encoded(url: str) -> str:
    """A URL as the helper prints it: each character a shell reads inside
    the quotes step 3c types a URL in (whitespace, a control character, a
    quote, a backtick, `$` or a backslash) percent-encoded, `$` as `%24`
    and a space as `%20`, and every other character as it was. A crafted
    robots.txt, llms file or sitemap can name `https://h/$(...)`, and a real
    page can hold a `$` (`/docs/svelte/$state`): printed so, either is a
    page to fetch, never a command."""
    return _SHELL_READ_RE.sub(_percent, url)


def _dot_free(path: str) -> str:
    """A URL path with its `.` and `..` segments resolved (RFC 3986 5.2.4),
    a segment spelled `%2e` counted as a dot, as a fetch tool resolves it."""
    out: List[str] = []
    segments = path.split("/")[1:] if path.startswith("/") else path.split("/")
    for seg in segments:
        dots = seg.lower().replace("%2e", ".")
        if dots == "..":
            if out:
                out.pop()
        elif dots != ".":
            out.append(seg)
    if segments and segments[-1].lower().replace("%2e", ".") in (".", ".."):
        out.append("")
    return "/" + "/".join(out)


_DEFAULT_PORTS = {"http": 80, "https": 443}


def _split_netloc(netloc: str) -> Tuple[str, str, Optional[str]]:
    """A netloc's userinfo (with its `@`), host and port text, split as
    urllib splits them: the port is all that follows the first `:` after
    the host, or the `:` right after the `]` of an IPv6 literal (`""` for a
    bare `:`), so `host:8443:443` writes the port `8443:443`, which is no
    port; None when no port is written."""
    userinfo, at, hostport = netloc.rpartition("@")
    before, bracket, bracketed = hostport.partition("[")
    if bracket:
        inside, close, rest = bracketed.partition("]")
        return userinfo + at, before + bracket + inside + close, rest[1:] if rest.startswith(":") else None
    host, colon, port = hostport.partition(":")
    return userinfo + at, host, port if colon else None


def _port_number(scheme: str, port: Optional[str]) -> Optional[int]:
    """The port a fetch tool connects to: the scheme's default when none or
    an empty one is written, else the written digits (`0443` is 443); None
    when they are not ASCII digits or name no port (above 65535, read
    without int() past five digits, which a long run would make raise)."""
    if not port:
        return _DEFAULT_PORTS.get(scheme)
    digits = port.lstrip("0") or "0"
    if not (port.isascii() and port.isdigit()) or len(digits) > 5 or int(digits) > 65535:
        return None
    return int(digits)


def _netloc_key(parts: urllib.parse.SplitResult) -> str:
    """A URL's netloc with its host in lower case and its userinfo as
    written, and with no port when it writes its scheme's default one or an
    empty one, as a WHATWG URL parser prints it."""
    userinfo, host, port = _split_netloc(parts.netloc)
    tail = parts.netloc[len(userinfo) + len(host):]
    scheme = parts.scheme.lower()
    if port is not None and _port_number(scheme, port) == _DEFAULT_PORTS.get(scheme):
        tail = ""
    return userinfo + host.lower() + tail


def _origin(parts: urllib.parse.SplitResult) -> str:
    """A URL's scheme and netloc, for the URLs built on it: the scheme and
    host in lower case, with a port only when it is not the default one."""
    return f"{parts.scheme.lower()}://{_netloc_key(parts)}"


def _origin_key(parts: urllib.parse.SplitResult) -> Tuple[str, str, Optional[int]]:
    """A URL's origin as robots.txt is scoped to it (RFC 9309): its scheme,
    its host in lower case (an IPv6 literal in its shortest form) and the
    port a fetch tool connects to, 80 or 443 when none is written, None
    when it cannot be read. Userinfo is not part of it."""
    scheme, host = parts.scheme.lower(), parts.hostname or ""
    if ":" in host:
        try:
            host = ipaddress.IPv6Address(host).compressed
        except ValueError:
            pass
    return scheme, host, _port_number(scheme, _split_netloc(parts.netloc)[2])


def parse_robots(text: str) -> Dict[str, Any]:
    """robots.txt as RFC 9309 reads it: its groups (the user agents that open
    each, in lower case, and its allow and disallow rules) and the Sitemap
    URLs it names. A rule before any User-agent line, and an empty rule, is
    ignored; lines of any other key neither open nor close a group."""
    groups: List[Dict[str, Any]] = []
    sitemaps: List[str] = []
    current: Optional[Dict[str, Any]] = None
    opening = False
    for raw in text.splitlines():
        m = _ROBOTS_LINE_RE.match(raw.split("#", 1)[0])
        if not m:
            continue
        key, value = m.group(1).lower(), m.group(2).strip()
        if key == "user-agent":
            if not opening:
                current = {"agents": [], "rules": []}
                groups.append(current)
                opening = True
            current["agents"].append(_product_token(value))
        elif key in ("allow", "disallow"):
            opening = False
            if current is not None and value:
                current["rules"].append({"allow": key == "allow", "path": value})
        elif key == "sitemap" and value:
            sitemaps.append(value)
    return {"groups": groups, "sitemaps": sitemaps}


def _product_token(user_agent: Optional[str]) -> str:
    """The product token of a user agent (`Claude-User/1.0` gives
    `claude-user`), in lower case; `*` for none."""
    words = (user_agent or "").strip().split()
    return words[0].split("/", 1)[0].lower() if words and words[0].split("/", 1)[0] else "*"


def _agent_tokens(user_agent: Optional[str]) -> List[str]:
    """The product tokens a user agent names, in lower case: `Claude-User`
    alone, or each `name/version` of a full string (`Mozilla/5.0
    (compatible; ClaudeBot/1.0)` names `mozilla` and `claudebot`)."""
    text = (user_agent or "").strip()
    if not text:
        return []
    tokens = [t.lower() for t in re.findall(r"([A-Za-z][\w.-]*)/", text)]
    first = _product_token(text)
    return tokens if first in tokens or first == "*" else [first] + tokens


def robots_rules(robots: Dict[str, Any], user_agent: Optional[str]) -> Tuple[str, List[Dict[str, Any]]]:
    """(the user agent whose rules apply, the rules): those of every group
    that names the first of `user_agent`'s product tokens any group names,
    else of every `*` group, else none."""
    for token in _agent_tokens(user_agent):
        named = [g for g in robots["groups"] if token in g["agents"]]
        if named:
            return token, [r for g in named for r in g["rules"]]
    return "*", [r for g in robots["groups"] if "*" in g["agents"] for r in g["rules"]]


def _robots_match(pattern: str, target: str) -> bool:
    """True when a robots.txt path pattern matches the start of `target`
    (all of it when the pattern ends with `$`); `*` stands for any run of
    characters. Each literal piece is found with one str.find, leftmost
    first, which finds a match whenever one exists; no regular expression
    is built, so no pattern can make the match backtrack."""
    anchored = pattern.endswith("$")
    pieces = (pattern[:-1] if anchored else pattern).split("*")
    if not target.startswith(pieces[0]):
        return False
    at = len(pieces[0])
    if len(pieces) == 1:
        return not anchored or at == len(target)
    for piece in pieces[1:-1]:
        found = target.find(piece, at)
        if found < 0:
            return False
        at = found + len(piece)
    last = pieces[-1]
    if anchored:
        return target.endswith(last) and len(target) - len(last) >= at
    return target.find(last, at) >= 0


class _RobotsRules:
    """One user agent's robots.txt rules, read for many URLs. The plain
    rules sit in dicts looked up by the target's own prefixes; the wildcard
    rules are tried only when the piece before their first `*` starts the
    target, longest first, and stop at the first match. Their pieces cost
    at most ROBOTS_MATCH_BUDGET finds in all: past that, every URL reads as
    disallowed, so a robots.txt too costly to read never lets a URL through
    unchecked."""

    def __init__(self, rules: List[Dict[str, Any]]):
        self.plain: Dict[str, bool] = {}
        self.exact: Dict[str, bool] = {}
        wild: Dict[Tuple[str, bool], None] = {}
        for rule in rules:
            path, allow = rule["path"], rule["allow"]
            if "*" in path:
                wild[(path, allow)] = None
            elif path.endswith("$"):
                self.exact[path[:-1]] = self.exact.get(path[:-1], False) or allow
            else:
                self.plain[path] = self.plain.get(path, False) or allow
        self.lengths = sorted({len(p) for p in self.plain}, reverse=True)
        self.wild: Dict[str, List[Tuple[int, bool, str]]] = {}
        for path, allow in wild:
            self.wild.setdefault(path.split("*", 1)[0], []).append((len(path), allow, path))
        for bucket in self.wild.values():
            bucket.sort(reverse=True)  # the longest first, an allow before a disallow of its length
        self.wild_lengths = sorted({len(k) for k in self.wild}, reverse=True)
        self.budget = ROBOTS_MATCH_BUDGET

    def allows(self, target: str) -> bool:
        if target == "/robots.txt":
            return True
        best: Optional[Tuple[int, bool]] = None
        for size in self.lengths:
            if size <= len(target) and target[:size] in self.plain:
                best = (size, self.plain[target[:size]])
                break
        if target in self.exact:
            key = (len(target) + 1, self.exact[target])
            best = key if best is None or key > best else best
        for size in self.wild_lengths:
            if size > len(target) or target[:size] not in self.wild:
                continue
            for length, allow, pattern in self.wild[target[:size]]:
                if best is not None and (length, allow) <= best:
                    break
                self.budget -= pattern.count("*") + 1
                if self.budget < 0:
                    return False
                if _robots_match(pattern, target):
                    best = (length, allow)
                    break
        return best is None or best[1]


def _robots_target(url: str) -> str:
    """The part of a URL robots.txt rules match: its path, dot segments
    resolved as the fetch will resolve them, and query."""
    parts = urllib.parse.urlsplit(url)
    return _dot_free(parts.path or "/") + ("?" + parts.query if parts.query else "")


def robots_allows(rules: List[Dict[str, Any]], url: str) -> bool:
    """True when the rules let `url` be fetched: the rule with the longest
    path that matches the URL's path and query decides, an allow winning a
    tie; no matching rule allows it, and /robots.txt is always allowed."""
    return _RobotsRules(rules).allows(_robots_target(url))


class _Robots:
    """The robots.txt rules of one site for one user agent: `allows(url)` is
    False for a URL on that site the rules disallow, and True for any other.
    A URL is on the site when its scheme, host and port are the root's,
    whatever userinfo it holds; a port either cannot read keeps it there."""

    def __init__(self, root: str, text: Optional[str], user_agent: Optional[str]):
        parts = urllib.parse.urlsplit(root.strip())
        self.origin = _origin(parts)
        self.site = _origin_key(parts)
        self.read = bool(text and text.strip())
        parsed = parse_robots(text) if self.read else {"groups": [], "sitemaps": []}
        self.user_agent, self.rules = robots_rules(parsed, user_agent)
        self.sitemaps = parsed["sitemaps"]
        self._matcher = _RobotsRules(self.rules)

    def allows(self, url: str) -> bool:
        try:
            scheme, host, port = _origin_key(urllib.parse.urlsplit(url))
        except ValueError:
            return True
        if (scheme, host) != self.site[:2]:
            return True
        if port is not None and self.site[2] is not None and port != self.site[2]:
            return True  # another port is another site
        return self._matcher.allows(_robots_target(url))


def docs_ladder(root: str, robots_text: Optional[str], user_agent: Optional[str] = None) -> Dict[str, Any]:
    """The files step 3c tries for a documentation root before its sitemap,
    and the sitemaps it reads then, each robots.txt allows."""
    parts = urllib.parse.urlsplit(root.strip())
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        raise ValueError(f"root is not an http or https URL: {root!r}")
    robots = _Robots(root, robots_text, user_agent)
    origin, folder = robots.origin, docs_folder(root)
    llms = [origin + folder + name for name in LLMS_FILES]
    if folder != "/":
        llms += [origin + "/" + name for name in LLMS_FILES]
    llms = [shell_encoded(u) for u in llms]
    domain = registrable_domain(parts.hostname)
    sitemaps = [shell_encoded(origin + folder + "sitemap.xml")]
    named: List[Tuple[bool, str]] = []
    seen = set(sitemaps)
    for url in robots.sitemaps:
        url = _whatwg_url(url)
        try:
            parsed = urllib.parse.urlsplit(url)
            host = parsed.hostname
        except ValueError:
            continue
        shown = shell_encoded(_url_key(parsed))
        if parsed.scheme.lower() in ("http", "https") and host and registrable_domain(host) == domain \
                and shown not in seen:
            seen.add(shown)
            named.append((not _under(_dot_free(parsed.path), folder), shown))
    named.sort(key=lambda item: item[0])  # those under the docs folder first, each kind in robots.txt's order
    sitemaps += [url for _, url in named[:ROBOTS_SITEMAPS_MAX]]
    disallowed = [u for u in llms + sitemaps if not robots.allows(u)]
    return {
        "root": root,
        "docs_folder": folder,
        "robots": {"url": shell_encoded(origin + "/robots.txt"), "read": robots.read, "user_agent": robots.user_agent,
                   "rules": robots.rules},
        "llms": [u for u in llms if robots.allows(u)],
        "sitemaps": [u for u in sitemaps if robots.allows(u)],
        "disallowed": disallowed,
    }


def _markdown_links(text: str) -> List[Tuple[str, Optional[str]]]:
    """(target, link text or None) of each Markdown link outside the text's
    code spans and fenced blocks, images left out."""
    return [(m.group(2), m.group(1).strip() or None) for m in _MD_TARGET_RE.finditer(_outside_code(text))]


def _under(path: str, folder: str) -> bool:
    """True when a URL path is the docs folder or a path under it."""
    return path.startswith(folder) or path == folder.rstrip("/")


# The start of an HTML page, first thing in the file, blank lines aside.
_HTML_START_RE = re.compile(r"\s*<(?:!doctype\s+html|html|head|body)\b", re.IGNORECASE)
# A Markdown title line, which an llms file opens with (llms.txt's format),
# looked for in its first LLMS_TITLE_SCAN characters, after any preamble.
_MD_TITLE_RE = re.compile(r"^#[ \t]+\S", re.MULTILINE)
LLMS_TITLE_SCAN = 16 * 1024


def _site_pages(root: str, text: str) -> List[Tuple[str, bool]]:
    """Each URL an llms file names on the root's registrable domain, read as
    filter-urls and a fetch tool read it (a link target from the site root
    joined to the root, dot segments resolved), and whether it falls under
    the root's docs folder on the root's own host."""
    root_parts = urllib.parse.urlsplit(root.strip())
    folder, host = docs_folder(root), (root_parts.hostname or "").lower()
    domain = registrable_domain(host)
    prose = _outside_code(text)
    named = [m.group(0).rstrip(".,;:!?") for m in _NAMED_URL_RE.finditer(prose)]
    named += [urllib.parse.urljoin(root.strip(), m.group(2)) if m.group(2).startswith("/") else m.group(2)
              for m in _MD_TARGET_RE.finditer(prose)]
    pages: List[Tuple[str, bool]] = []
    for url in dict.fromkeys(_whatwg_url(u) for u in named):
        try:
            parts = urllib.parse.urlsplit(url)
            page_host = (parts.hostname or "").lower()
        except ValueError:
            continue
        if parts.scheme.lower() in ("http", "https") and page_host and registrable_domain(page_host) == domain:
            pages.append((url, page_host == host and _under(_dot_free(parts.path), folder)))
    return pages


def llms_source(root: str, source_url: str, text: str, gzipped: bool = False) -> Dict[str, Any]:
    """What filter-urls says of an input it read from `source_url`: its kind
    and whether step 3c uses it. Any file but an llms file is used. An llms
    file is not used when it is empty or an HTML page (a site that answers
    every path with its app); an llms-full.txt neither when it has no
    Markdown title, is larger than LLMS_FULL_MAX_BYTES or came gzip
    compressed (step 3c copies the file as it was fetched). Nor, when it sits
    outside the root's docs folder (the host root's, for docs under /docs/),
    unless it names at least one page on the root's registrable domain and
    every such page is under that folder on the root's host."""
    parts = urllib.parse.urlsplit(source_url.strip())
    name = parts.path.rsplit("/", 1)[-1].lower()
    kind = {"llms-full.txt": "llms-full", "llms.txt": "llms"}.get(name, "other")
    info: Dict[str, Any] = {"url": source_url, "kind": kind, "used": True, "reason": None}
    if kind == "other":
        return info
    if not text.strip() or _HTML_START_RE.match(text):
        info.update(used=False, reason="empty, or an HTML page rather than an llms file")
        return info
    if kind == "llms-full":
        size = len(text.encode("utf-8"))
        if size > LLMS_FULL_MAX_BYTES:
            info.update(used=False, reason=f"too large: {size} bytes, over {LLMS_FULL_MAX_BYTES}")
            return info
        if gzipped:
            info.update(used=False, reason="gzip compressed as fetched")
            return info
        if not _MD_TITLE_RE.search(text[:LLMS_TITLE_SCAN]):
            info.update(used=False, reason="no Markdown title, so not an llms file")
            return info
    root_parts = urllib.parse.urlsplit(root.strip())
    folder, host = docs_folder(root), (root_parts.hostname or "").lower()
    if (parts.hostname or "").lower() == host and _under(_dot_free(parts.path), folder):
        return info
    pages = _site_pages(root, text)
    outside = [url for url, under in pages if not under]
    if not pages:
        info.update(used=False, reason=f"outside {folder} and names no page on {registrable_domain(host)}")
    elif outside:
        info.update(used=False, reason=f"outside {folder} and names {len(outside)} page(s) outside it, "
                                       f"such as {shell_encoded(outside[0])}")
    return info


def _robots_text(path: Optional[str]) -> Optional[str]:
    """The robots.txt a --robots path names: its first ROBOTS_MAX_BYTES,
    gunzipped first (no further) when it is gzip compressed, decoded as
    UTF-8 with any byte that is not replaced. A line the limit cuts is
    dropped: a rule cut short would match more than the rule. None when no
    path is given or the file is missing or cannot be read, which reads as
    no robots.txt at all."""
    if path is None or (path != "-" and not Path(path).is_file()):
        return None
    try:
        if path == "-":
            stream = getattr(sys.stdin, "buffer", None)  # an in-process test double has none
            data = stream.read(ROBOTS_MAX_BYTES + 1) if stream is not None \
                else sys.stdin.read(ROBOTS_MAX_BYTES + 1).encode("utf-8")
        else:
            with open(path, "rb") as handle:
                data = handle.read(ROBOTS_MAX_BYTES + 1)
        cut = len(data) > ROBOTS_MAX_BYTES
        data = data[:ROBOTS_MAX_BYTES]
        if data[:2] == b"\x1f\x8b":
            inflate = zlib.decompressobj(wbits=31)
            data = inflate.decompress(data, ROBOTS_MAX_BYTES)
            cut = not inflate.eof
    except (OSError, EOFError, zlib.error):
        return None
    text = data.decode("utf-8-sig", errors="replace")
    if cut:
        text = text[:max(text.rfind("\n"), text.rfind("\r")) + 1]
    return text


def _cmd_docs_ladder(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="skf-detect-docs.py docs-ladder",
        description=(
            "List the llms files and sitemaps create-skill step 3c tries for a "
            "documentation root, each one the site's robots.txt allows."
        ),
        epilog=_doc_section("docs-ladder"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--root", required=True, help="the root page's URL")
    parser.add_argument("--user-agent", default=None,
                        help="the user agent the fetch tool sends: robots.txt's rules for it apply, else those for *")
    parser.add_argument("robots", nargs="?", default=None,
                        help="the site's robots.txt as fetched (a file, or - for stdin); a missing, empty or "
                             "unreadable one reads as none")
    args = parser.parse_args(argv)
    try:
        result = docs_ladder(args.root, _robots_text(args.robots), args.user_agent)
    except ValueError as exc:
        json.dump({"error": str(exc), "code": "INVALID_INPUT"}, sys.stderr)
        sys.stderr.write("\n")
        return 2
    json.dump(result, sys.stdout, separators=(",", ":"))
    sys.stdout.write("\n")
    return 0


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def _force_utf8(*streams) -> None:
    """Reconfigure JSON-carrying streams to UTF-8 (issue #465).

    A default Windows console decodes stdio as cp1252, which cannot carry
    non-ASCII JSON (raw UTF-8 input on stdin for `compare-hashes -` and
    `hash-urls -`). Preserves each stream's existing error handler:
    reconfigure(encoding=...) alone would reset it to 'strict', downgrading
    e.g. an already-UTF-8 stderr on Linux. For stdin this must run before the
    first read. Skips in-process test doubles without reconfigure().
    """
    for stream in streams:
        if hasattr(stream, "reconfigure"):
            errors = getattr(stream, "errors", None)
            if errors is None:
                stream.reconfigure(encoding="utf-8")
            else:
                stream.reconfigure(encoding="utf-8", errors=errors)


def main() -> int:
    _force_utf8(sys.stdin, sys.stdout)
    # Additive subcommand: route `compare-hashes ...` to the doc-drift path
    # before the existing detect parser runs. The default (no subcommand)
    # invocation `--repo-url <url> ...` is unchanged.
    if len(sys.argv) > 1 and sys.argv[1] == "compare-hashes":
        return _cmd_compare_hashes(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] == "refresh-hashes":
        return _cmd_refresh_hashes(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] == "record-sources":
        return _cmd_record_sources(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] == "hash-urls":
        return _cmd_hash_urls(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] == "readme-entry":
        return _cmd_readme_entry(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] == "page-metrics":
        return _cmd_page_metrics(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] == "filter-urls":
        return _cmd_filter_urls(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] == "docs-ladder":
        return _cmd_docs_ladder(sys.argv[2:])

    parser = argparse.ArgumentParser(
        description="Detect documentation URLs for a GitHub repository.",
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--repo-url", help="GitHub repository URL")
    source.add_argument("--brief", help="the skill brief, whose source_repo is that URL")
    parser.add_argument("--local-path", default=None, help="Local clone path for docs/ folder scan")
    parser.add_argument("--skip-pages-api", action="store_true", help="Skip GitHub Pages API detection")
    at = parser.add_mutually_exclusive_group()
    at.add_argument(
        "--ref", default=None,
        help="the tag, branch or commit the skill is built from: the README and docs/ folder are read at it "
             "(default: the default branch; HEAD, local or an empty value mean the same)",
    )
    at.add_argument("--at-target-ref", action="store_true", help="with --brief: its target_ref is the ref")
    args = parser.parse_args()
    if args.at_target_ref and args.brief is None:
        parser.error("--at-target-ref needs --brief")

    if not _check_gh_available():
        json.dump({"error": "gh CLI not found", "code": "GH_NOT_FOUND"}, sys.stderr)
        sys.stderr.write("\n")
        return 2

    repo_url, target_ref = args.repo_url, None
    if args.brief is not None:
        try:
            repo_url, target_ref = brief_source(args.brief)
        except ValueError as exc:
            json.dump({"error": str(exc), "code": "INVALID_BRIEF"}, sys.stderr)
            sys.stderr.write("\n")
            return 2

    m = _GITHUB_URL_RE.match(repo_url.strip())
    if not m:
        json.dump({"error": f"Not a GitHub URL: {repo_url}", "code": "INVALID_URL"}, sys.stderr)
        sys.stderr.write("\n")
        return 2

    warnings: List[Dict[str, Any]] = []
    try:
        results = detect(repo_url, args.local_path, args.skip_pages_api, target_ref if args.at_target_ref else args.ref,
                         warnings)
    except Exception as exc:
        json.dump({"error": str(exc), "code": "DETECTION_ERROR"}, sys.stderr)
        sys.stderr.write("\n")
        return 2
    for warning in warnings:
        json.dump(warning, sys.stderr)
        sys.stderr.write("\n")

    json.dump(results, sys.stdout, separators=(",", ":"))
    sys.stdout.write("\n")

    return 0 if results else 1


if __name__ == "__main__":
    raise SystemExit(main())
