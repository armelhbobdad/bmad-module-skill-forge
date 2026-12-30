# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""SKF Source Tree: read a remote skill's source at one commit.

A skill forged from a remote repository at Forge tier or above records, as
its `source_root`, the clone SKF keeps for that repository (the Compute
workspace path rule of shared/references/source-resolution-protocols.md:
`{SKF_WORKSPACE or ~/.skf/workspace}/repos/<host>/<owner...>/<repo>`). Every
SKF run on the repository shares that clone and leaves it at the commit it
needed, so update-skill never reads it as it stands. This helper gives each
update-skill run a private tree at one commit, moves the shared clone to
the commit the update recorded, and removes the tree at the end. resolve
does the same for a run that starts from a brief or a chosen ref
(create-skill, audit-skill): it turns a version into a tag, reads that
tag into a private tree, and moves the shared clone there when asked. When
git cannot read a github.com repository, ref finds the ref resolve would
have read through GitHub, so that the run reads its files at that ref.

CLI:

  uv run skf-source-tree.py open --source-root <path> \\
      --metadata <metadata.json> | --source-repo <repo> --source-ref <ref> --pinned-commit <sha> \\
      [--target-ref <ref>] [--timeout <seconds>]
  uv run skf-source-tree.py resolve \\
      --brief <skill-brief.yaml> | --metadata <metadata.json> | --source-repo <repo> \\
      [--source-root <path>] [--target-ref <ref>] \\
      [--version <version> [--name <name>] [--implicit]] \\
      [--update-clone] [--keep-login] [--hygiene-helper <path>] \\
      [--lock-timeout <seconds>] [--timeout <seconds>]
  uv run skf-source-tree.py ref --brief <skill-brief.yaml> | --source-repo <repo> \\
      [--target-ref <ref>] \\
      [--version <version> [--name <name>] [--implicit]] [--timeout <seconds>]
  uv run skf-source-tree.py advance --clone <path> --target <sha> \\
      --metadata <metadata.json> | --source-repo <repo> [--expect-commit <sha>] \\
      [--target-ref <ref>] [--tree <path>] [--hygiene-helper <path>] [--drift-helper <path>] \\
      [--lock-timeout <seconds>] [--timeout <seconds>]
  uv run skf-source-tree.py close --tree <path>
  uv run skf-source-tree.py clone --repo-url=<repo> --to <folder> [--branch=<ref>] [--no-checkout] [--timeout <seconds>]
  uv run skf-source-tree.py classify --metadata <metadata.json> | --source-repo <repo> --source-root <path>

--tree (advance and close) takes the `tree` path open or resolve printed,
or the run folder that holds it.

A caller passes the file that records a repository, a ref, a commit or a
version, so no command holds the value: --metadata and --brief give the
file's `source_repo` where --source-repo (below) is not given, an empty one
when the file names none. --metadata gives open the skill's `source_ref` and
`source_commit` too (--source-ref and --pinned-commit below), and advance the
`source_commit` the clone must still hold (--expect-commit); --brief gives
resolve and ref the brief's `target_ref`, and its `target_version` with its
`name`, else its `version` as an --implicit one. A --target-ref, or a
--version, on the command line stands in place of the ref and the version
--brief gives.

Time limit. open, resolve and advance finish within --timeout seconds
(100 by default, so a shell tool that stops commands after two minutes
still gets the JSON): every git call and sibling helper is cut to the
time left, a network call leaves the last 15 seconds to the local steps
after it, a local call leaves the last 5 to the final read of the clone's
HEAD, and a step that runs out of time reports `timed-out`. A call the limit stops is
stopped with everything it started (git's transport, a filter it runs):
on POSIX SIGTERM to its process group first, so git removes its lock
files, then SIGKILL; on Windows `taskkill /T /F`. Its output goes to
temporary files, never pipes, so a child that outlives it cannot hold the
helper past the limit.

open

  Takes a source only when --source-repo names a remote repository and
  --source-root is SKF's clone of it: the workspace path computed from
  --source-repo (compared as resolved paths, so a trailing slash or `~`
  does not matter), or a clone of the same repository under
  `repos/<host>/<owner...>/<repo>` of any SKF workspace folder, whatever
  the letter case of those folder names. The clone's `remote.origin.url`
  must name the same repository (read with `git config`, so `insteadOf`
  does not apply). Anything else is `skipped`.

  git reads the remote at --source-repo as it is. When the server then asks
  for a login, refuses the one it got or shows that account no repository
  (`not found`, 403, or what ssh says), open, resolve and advance try the
  address without its login, which git's credential helper answers, and then
  the login of SKF's clone, when that was made at the same address (scheme,
  host, port and path). Until the last of them, git starts no program that
  asks the user. When none works, the first error is reported. A password from
  --source-repo or the clone never reaches that helper before the server
  took it, and the clone's never does. No other file of SKF's holds a login:
  run.json and every message have the address without it.

  The target ref is --target-ref when given, else --source-ref; an empty,
  `null`, `none` or `HEAD` ref means the remote's default branch. `git
  ls-remote` names the commit the ref points to now: a tag wins over a
  branch of the same name, and an annotated tag resolves to its commit. A
  full 40-character commit is used as given. The helper then creates a
  private git repository in a run folder of its own, fetches that one
  commit into it (from the shared clone when the clone holds it, which
  only reads the clone, otherwise from the remote), checks it out and lists
  the files git changed between --pinned-commit and that commit.

  open never writes to the shared clone: it never fetches into it, checks
  it out, creates it, locks it or runs the hygiene helper there.

  When the remote cannot be reached or the commit cannot be fetched,
  --target-ref was not given and the clone holds --pinned-commit, the tree
  is built at the pinned commit instead (`offline`).

  Output (one ASCII line; every key is always present):
    status          "ready" | "offline" | "skipped" | "unavailable"
    skip_reason     null | "not-remote" | "not-workspace-clone"
    reason          null | "invalid-ref" | "git-unavailable" |
                    "upstream-unreachable" | "ref-not-found" |
                    "fetch-failed" | "checkout-failed" |
                    "tree-folder-failed" | "timed-out"  (OPEN_REASONS)
    message         one line for the user (offline and unavailable), else null
    tree            absolute path of this run's tree (ready, offline), else null
    clone           the workspace clone advance may update (SKF's clone of
                    --source-repo, present or missing); null when skipped or
                    when that folder is not SKF's clone
    target_ref      the ref compared ("HEAD" for the default branch)
    ref_kind        "tag" | "branch" | "head" | "commit" | "pinned" | null
    target_commit   40-hex commit the tree holds, else null
    moved           true | false | null (null without a pinned commit: an
                    empty, `local`, `null` or `none` --pinned-commit)
    diff_status     "ok" | "unavailable" | null (null unless ready or offline)
    changed_files   path of changed-files.json, else null
    changed_counts  {"added": n, "modified": n, "deleted": n}, else null
    warnings        list of strings

  Run folder: `skf-tree-<UTC stamp>-<8 characters>/` under
  `{SKF_WORKSPACE or ~/.skf/workspace}/trees/`, or under the system temp
  folder when that folder cannot be created. It holds:
    run.json            {tool, created, tree, source_repo, clone, target_commit,
                         login_worked}: whether git read --source-repo as it is
    <repo>/             the tree: a private repository whose refs/skf/target
                        (and refs/skf/base) hold the commits it fetched
    changed-files.json  {"base": sha, "target": sha,
                         "files": [{"status": "A"|"M"|"D", "path": "a/b"}]}

  Every open first removes run folders an earlier run left behind whose
  name stamp is seven days old or more: only folders whose name matches,
  never a link, and on POSIX only folders the current user owns. Folder
  times are never used.

resolve

  Takes a source when --source-repo names a remote repository (anything
  else is `skipped` with `not-remote`: read the local path as it is), and
  picks the ref to read:

  1. --target-ref: `HEAD` (any letter case) for the remote's default
     branch, a 40-character commit, or a tag or branch. A commit is taken
     as given, without `git ls-remote`, and one the remote does not have
     ends `unavailable` with `fetch-failed`. A tag or branch is looked up
     with `git ls-remote` (a tag wins over a branch of the same name); one
     it does not find adds a warning and falls through.
  2. --version, matched against the remote's tags. --implicit (a version
     the brief only carries as a hint) tries two forms, the version as
     given and `v<version>`; otherwise seven, adding, with --name,
     `<name>@<version>`, `@<scope>/<name>@<version>` (any scope),
     `<name>/v<version>`, `<name>/<version>` and `<name>-v<version>` (a
     leading `v` of --version is dropped in the forms after the first).
     One match is read. Several are `ambiguous`: nothing is read, and
     tag_resolution.candidates lists them in that order; run resolve again
     with the chosen one as --target-ref. None falls back to `HEAD`, with
     the five tags nearest the version in tag_resolution.nearest.
  3. Otherwise `HEAD`, the remote's default branch.

  An empty, `null` or `none` value (any letter case: a JSON null written
  out) of --target-ref, --version, --name or --source-root counts as not
  given, so a brief's `target_ref: null` falls through to its version.
  Only `HEAD` asks for the default branch.

  It then builds a private tree at that commit exactly as open does (same
  run folder, run.json and refs/skf/target; no changed-files.json), from
  SKF's clone when the clone holds the commit, else from the remote.
  Without --source-root, the clone is the workspace path computed from
  --source-repo. With --source-root, the clone is that folder when it is
  SKF's clone of --source-repo as open decides (the workspace path,
  present or missing, or a clone of the same repository under another
  workspace folder). A folder that is not SKF's clone, at either place,
  is never used: the tree comes from the remote and --update-clone skips
  with `not-a-clone`.

  With --update-clone it then moves that clone to the commit, as advance
  does but without --expect-commit (this run owns the move): inside one
  process it clones a missing clone, takes `.skf-workspace.lock`, runs
  --hygiene-helper, leaves a clone with local changes to tracked files
  alone and never forces a checkout. It also leaves alone a clone whose
  HEAD does not resolve (`head-unverified`): that may be another run's
  clone still being written, since create-skill clones before it locks.
  The tree is read either way, so a clone that could not be moved never
  changes what the run reads. Whatever the outcome, the clone then keeps
  the login of --source-repo, as advance says below.

  --keep-login is for an address as a user typed it, or as an older release
  wrote it, before a file of the project takes it. It prints
  {"status", "source_repo", "warnings"} alone: `source_repo` is the address
  without its login, the form for every file, message and later command. When
  the address held one, SKF's clone is made or moved at the default branch
  and keeps it, no tree is left, `status` is resolve's and `warnings` holds
  its message too. Any other address is not read: `status` is "no-login".

  Output (one ASCII line; every key is always present):
    status             "ready" | "ambiguous" | "skipped" | "unavailable"
    skip_reason        null | "not-remote"
    reason             null | one of OPEN_REASONS (unavailable)
    message            one line for the user (ambiguous, unavailable), else null
    workspace_path     SKF's clone path for --source-repo (the Compute
                       workspace path rule), null when skipped
    clone              SKF's clone it read from or moved, present or
                       missing; null when that folder is not SKF's clone
    source_ref         the ref picked ("HEAD" for the default branch), else null
    ref_kind           "tag" | "branch" | "head" | "commit" | null
    source_commit      40-hex commit the tree holds, else null
    tree               absolute path of this run's tree (ready), else null
    tag_resolution     {"status": "target-ref" | "matched" | "ambiguous" |
                        "fallback-head" | "none",
                        "mode": "explicit" | "implicit" | null,
                        "requested": the --version (or --target-ref) or null,
                        "candidates": [matching tags],
                        "nearest": [up to five tags, newest first],
                        (neither holds a tag with a character a shell reads
                        inside quotes, or one that starts with `-`)
                        "reason": null | "no-matching-tag" |
                                  "target-ref-not-found"}
    clone_status       null (no --update-clone) | "advanced" | "ok" | "skipped"
    clone_skip_reason  null | one of ADVANCE_SKIP_REASONS
    clone_created      true when this call cloned the missing clone
    warnings           list of strings

  Remove the tree with close once the run no longer reads it.

clone

  `git clone` into the folder --to, for a repository that git just failed
  to clone at --repo-url as it is: at the address without its login, then
  with the login of SKF's clone, as open tries them. The copy is shallow
  (`--depth 1`) and does not hold the login, so nothing is left to fetch
  later. Exit 1 when there is no other address, or none works.

ref

  Says which ref of a github.com repository resolve would read, for a run
  whose resolve was `unavailable` and that reads the files through GitHub
  instead. It reads the same arguments by the same rules as resolve, but
  asks GitHub through skf-github-probe.py (the sibling in this folder). It
  needs no git, makes no tree and moves no clone.

  A --target-ref is what resolve takes: HEAD, a full commit, or the name of
  a tag or a branch, looked up by that name. A short commit, `tags/<name>`,
  `heads/<name>`, `refs/...` and `@` are none of these, though GitHub reads
  some of them: a brief names the same ref whether git or GitHub is asked.
  One input differs: a full commit the repository does not have is a missing
  ref here (a warning, then the version or HEAD), where resolve stops with
  `fetch-failed`.

  A --version is looked up by the names its tag can have, one short call
  for each. The tag list, which can take minutes, is read in the time left,
  and only when it can change the answer: when no name was found (for the
  nearest tags), or with --name (for a scoped `@<scope>/<name>@<v>` tag). A
  list read to its end decides, as in resolve, together with the names found.
  Otherwise the names found decide, with a warning. When none was found and
  GitHub answered for every name the tag can have, no tag matches, and the
  warning says that the nearest tags are not known.

  Output (one ASCII line; every key is always present):
    status          "found" | "ambiguous" | "skipped" | "unavailable"
    skip_reason     null | "not-github" (--source-repo is no github.com
                    repository: GitHub's repository of that name is another
                    one)
    message         one line for the user (ambiguous, unavailable), else null
    source_ref      the ref to read: the --target-ref, the version's tag, or
                    "HEAD" (the default branch) when neither is there, none
                    was given or GitHub did not say (unavailable); null when
                    ambiguous or skipped
    tag_resolution  as resolve prints it; `reason` is "not-read" when
                    GitHub did not say: a name got no answer, or a scoped
                    tag could match and the list was not read
    via             the probe that found the ref or listed the tags ("gh",
                    "api" or "git"), else null
    warnings        list of strings: every fallback to a version or to
                    `HEAD` names the ref that was asked for, and a tag list
                    that was not read to its end is named when another tag
                    could match too

  It gives no commit. metadata.json then keeps `source_commit` null, as in
  every run that read no tree: skf-drift-sentinel.py would ask git for a
  skill that records one, and git could not read this repository.

advance

  Moves the shared clone (--clone) to --target, the commit the update
  recorded, so test-skill and audit-skill read that commit there. It takes
  the clone's `.skf-workspace.lock`, the lock create-skill takes
  (`fcntl.flock` on POSIX, the lock `flock -x` takes, and
  `msvcrt.locking` on Windows), waiting up to --lock-timeout seconds, and
  runs the hygiene helper inside it. It then does nothing when the clone
  already holds --target; otherwise it checks the clone out at --target
  only when the drift helper confirms the clone still holds --expect-commit
  and no tracked file has local changes, taking the commit from the tree
  --tree names before the remote. It never forces a checkout. A missing
  clone is cloned first, as create-skill does (clone first, lock after),
  into a folder beside it that is renamed to --clone once the clone is
  complete: no other run sees it half made, and when another run made
  --clone meanwhile, this call removes only its own folder
  (`clone-failed`). Moved or not, a clone made at the address of
  --source-repo takes its login into `remote.origin.url` when git read the
  remote with it in this run, so a later run whose file holds none can use
  it. Another login that the server still takes stays. A warning says when
  the clone could not take it.

  refs/skf/advance, the ref a fetch into the clone writes, is always
  deleted again. When the time limit stops a fetch or the checkout in the
  clone and git has to be killed, so it cannot remove the lock file it
  held there (`shallow.lock`, `index.lock`), that file is removed; a
  checkout stopped part way reports `checkout-interrupted`, since the
  clone's files may then belong to both commits, and its warning gives
  the fetch and the forced checkout that finish it (the clone had no
  local changes when it began, and no ref keeps the commit there).

  Output (one ASCII line):
    status       "advanced" | "ok" | "skipped"
    skip_reason  null | "invalid-target" | "not-a-clone" | "clone-failed" |
                 "lock-busy" | "head-moved" | "head-unverified" |
                 "local-changes" | "target-missing" | "checkout-failed" |
                 "checkout-interrupted" | "timed-out"  (ADVANCE_SKIP_REASONS)
    head_sha     the clone's HEAD after the call, or null
    created      true when this call cloned the missing clone
    lock         "held" | "busy" | "unavailable" | "not-taken"
    hygiene      "ran" | "failed" | "skipped"
    log_message  one line
    warnings     list of strings

close

  Removes the run folder that holds the tree --tree names, or the run
  folder --tree names, only when its name matches the run-folder pattern,
  it is not a link, on POSIX the current user owns it, and its run.json
  names this tool and a tree inside it (the one --tree names, when --tree
  names a tree).

  Output (one ASCII line):
    {"status": "removed" | "missing" | "left" | "refused",
     "tree": <--tree>, "warnings": [...]}

classify

  Says, with no network call and no tree, how open would take the source:
  classify()'s verdict, which open reads first. update-skill runs it to
  refuse a --source-root override for a skill read from a remote
  repository (load-baseline.md §6), in every mode, before any tree is read.

  Output (one ASCII line):
    {"remote": true | false,   true when --source-repo names a remote
                               repository (parse_remote), whatever
                               --source-root holds; an address without
                               its scheme (`github.com/owner/repo`) counts
                               only with a --source-root named as SKF's
                               clone of it
     "skip_reason": null | "not-remote" | "not-workspace-clone"  (as open)
     "clone": SKF's clone of --source-repo, as open reports it, else null
     "usable": true when that clone is on disk with the same origin
     "warnings": [...]}

Exit codes:
  0  open: ready, offline or skipped; resolve: ready, ambiguous or
     skipped; ref: found, ambiguous or skipped; advance, close and classify: always once JSON is printed
     (they never gate)
  3  open, resolve, ref: unavailable (JSON on stdout; the caller halts, or
     reads the files another way)
  1  unexpected error: {"status": "error", "message": ...} on stderr,
     nothing on stdout
  2  usage error (argparse)

git runs with the git location variables (GIT_DIR, GIT_INDEX_FILE, ...)
removed from its environment. A git hook or `git rebase --exec` exports
them (GIT_DIR too when run in a linked worktree); inherited by
`git -C <clone>`, they would make the helper read or write another
repository. git also runs with LC_ALL=C, no terminal prompt, no
credential-manager prompt and no hooks. It needs git 2.15 or newer.
"""

from __future__ import annotations

import argparse
import bisect
import contextlib
import errno
import functools
import importlib.util
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

if os.name == "nt":
    import msvcrt
else:
    import fcntl

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True

TOOL = "skf-source-tree"
TREE_PREFIX = "skf-tree-"
TREE_NAME_RE = re.compile(r"^skf-tree-(\d{8}T\d{6}Z)-[a-z0-9_]{8}$")
RUN_FILE = "run.json"
CHANGED_FILE = "changed-files.json"
LOCK_NAME = ".skf-workspace.lock"
ADVANCE_REF = "refs/skf/advance"
STALE_TREE_DAYS = 7
LOCK_WAIT_SEC = 60.0
LOCK_POLL_SEC = 0.25
LOCAL_TIMEOUT_SEC = 60
LS_REMOTE_TIMEOUT_SEC = 120
NETWORK_TIMEOUT_SEC = 600  # also used for checkout and clone
SIBLING_TIMEOUT_SEC = 120
# open and advance finish within --timeout seconds; a network call leaves
# the last NETWORK_RESERVE_SEC of it to the local steps that follow, and a
# local call the last FINAL_READ_SEC to the unlimited final reads.
DEFAULT_TIMEOUT_SEC = 100.0
NETWORK_RESERVE_SEC = 15.0
FINAL_READ_SEC = 5.0
KILL_WAIT_SEC = 2.0  # each wait after the time limit stops a call: SIGTERM or taskkill, then the child
OPEN_REASONS = ("invalid-ref", "git-unavailable", "upstream-unreachable", "ref-not-found",
                "fetch-failed", "checkout-failed", "tree-folder-failed", "timed-out")
ADVANCE_SKIP_REASONS = ("invalid-target", "not-a-clone", "clone-failed", "lock-busy", "head-moved",
                        "head-unverified", "local-changes", "target-missing", "checkout-failed",
                        "checkout-interrupted", "timed-out")
# The failures a call cut short by the time limit can cause: by a network
# call (cut NETWORK_RESERVE_SEC early) or by a local one.
_OPEN_NETWORK_LATE = ("upstream-unreachable", "fetch-failed")
_OPEN_LOCAL_LATE = ("invalid-ref", "checkout-failed")
_ADVANCE_NETWORK_LATE = ("clone-failed", "target-missing")
_ADVANCE_LOCAL_LATE = ("not-a-clone", "lock-busy", "head-unverified", "local-changes", "checkout-failed")
SHA40_RE = re.compile(r"^[0-9a-f]{40}$")
# No leading `-`; a scoped `@scope/pkg@1.0.0` tag is allowed.
REF_RE = re.compile(r"^[A-Za-z0-9_@][A-Za-z0-9._/+@-]*$")
HEAD_ALIASES = {"", "null", "none", "head"}
# What a shell still reads inside quotes. Keep identical to _SHELL_ACTIVE_RE in the scripts
# tests/bmod-skf/test_skf_source_tree.py names, which pins the copies.
_SHELL_ACTIVE_RE = re.compile(r"[\"'`$\\\x00-\x1f\x7f\u2018-\u201f]")
STAMP_FORMAT = "%Y%m%dT%H%M%SZ"
# Every git call that writes a checkout (checkout, clone) passes these.
CHECKOUT_OPTS = ("-c", "core.longpaths=true", "-c", "advice.detachedHead=false")

_URL_RE = re.compile(
    r"^(?:https?|ssh|git)://(?:[^@/]+@)?(?P<host>[^/:]+)(?::\d+)?/(?P<path>.+?)/?$",
    re.IGNORECASE,
)
_SCP_RE = re.compile(r"^(?:[^@/:]+@)?(?P<host>[^/:]{2,}):(?P<path>[^/].*?)/?$")
# `owner/repo`. A GitHub owner has no dot, so `<host>/<name>` never matches.
_SHORTHAND_RE = re.compile(r"^[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+$")
# An address without its scheme: a host name with a dot, a port or none, then
# at least an owner and a repository.
_HOST_PATH_RE = re.compile(
    r"^(?P<host>[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)(?::\d{1,5})?/(?P<path>[^/\s]+(?:/[^/\s]+)+)/?$")
_DRIVE_RE = re.compile(r"^[A-Za-z]:[\\/]")
# Characters that stop a host, owner or repository name from naming one
# folder: Windows reads `\` as a separator and `C:` as a drive.
_NOT_A_NAME_RE = re.compile(r"[\\:\x00-\x1f\x7f]")
_VERSION_TAIL_RE = re.compile(
    r"(?P<nums>\d+(?:\.\d+)*)(?P<pre>(?:-|(?=[A-Za-z]))[0-9A-Za-z][0-9A-Za-z.-]*)?(?:\+[0-9A-Za-z.-]+)?")
NEAREST_TAGS = 5

# Keep identical to GIT_LOCATION_VARS in skf-check-workspace-drift.py.
GIT_LOCATION_VARS = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_PREFIX",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_NAMESPACE",
)


# --------------------------------------------------------------------------
# Pinned copies
# --------------------------------------------------------------------------


# Keep identical to _is_link_or_junction in skf-skill-inventory.py
# (tests/bmod-skf/test_skf_skill_inventory.py pins the copies).
def _is_link_or_junction(p: Path) -> bool:
    """True for POSIX symlinks AND Windows junctions/symlinks.

    `Path.is_symlink()` is False for Windows junctions; os.readlink succeeds
    for both symlinks and junctions (since CPython 3.8 on Windows). A regular
    directory raises OSError on readlink, which is the signal we want to
    refuse replacement. On Windows, any other reparse point (a cloud-sync
    placeholder, a deduplicated file, an app execution alias) raises
    ValueError: it does not redirect to another path, so it is not a link.
    """
    if p.is_symlink():
        return True
    if not p.exists() and not p.is_symlink():
        return False
    try:
        os.readlink(p)
        return True
    except (OSError, ValueError):
        return False


# Keep identical to _acquire_lock in skf-atomic-write.py
# (tests/bmod-skf/test_skf_source_tree.py pins the copy).
def _acquire_lock(fd: int) -> None:
    """Acquire an exclusive non-blocking lock on fd (auto-released on close/exit)."""
    if os.name == "nt":
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError as e:
            if e.errno in (errno.EAGAIN, errno.EACCES, errno.EDEADLK):
                raise OSError(errno.EAGAIN, "lock held") from e
            raise
    else:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            if e.errno in (errno.EAGAIN, errno.EACCES):
                raise OSError(errno.EAGAIN, "lock held") from e
            raise


# Keep identical to _release_lock in skf-atomic-write.py
# (tests/bmod-skf/test_skf_source_tree.py pins the copy).
def _release_lock(fd: int) -> None:
    if os.name == "nt":
        try:
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
    else:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass


# Keep identical to _same_path in skf-ccc-git-hygiene.py
# (tests/bmod-skf/test_skf_source_tree.py pins the copy).
def _same_path(a: str | Path, b: str | Path) -> bool:
    """Path identity that covers Windows case and 8.3 names, forward-slash
    git output and macOS /private."""
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def _resolve_outside_cwd(command: str) -> str | None:
    """shutil.which with a CWD-shim guard. Returns the resolved path or None.

    shutil.which on Windows searches the current directory ahead of PATH,
    and CWD here may be a repository SKF does not control; a bare-name
    lookup resolving into CWD would execute a planted shim (e.g. git.exe).
    Such a resolution is treated as not-found. Explicit paths supplied by
    callers (containing a separator) are honored as-is. Keep the code
    identical to the sibling guards in skf-merge-ccc-exclusions.py,
    skf-detect-tools.py, skf-qmd-classify-collections.py,
    skf-ccc-git-hygiene.py, skf-tessl-review.py and
    skf-verify-provenance-completeness.py
    (tests/bmod-skf/test_skf_source_tree.py pins it against
    skf-merge-ccc-exclusions.py).
    """
    resolved = shutil.which(command)
    if resolved is None:
        return None
    if os.sep in command or (os.altsep and os.altsep in command):
        return resolved
    resolved_dir = os.path.dirname(resolved)
    if resolved_dir:
        cwd = os.path.normcase(os.path.abspath(os.getcwd()))
        if os.path.normcase(os.path.abspath(resolved_dir)) == cwd:
            return None
    return resolved


# skf-check-workspace-drift.py (upstream), skf-github-probe.py and
# skf-classify-changed-files.py load this file for split_version, match_tags,
# nearest_tags, _run, _resolve_outside_cwd, _last_error, _stat_dir, SHA40_RE
# and REF_RE (skf-github-fetch.py reaches it through skf-github-probe.py's
# _sibling() for _run, _resolve_outside_cwd and REF_RE), skf-fetch-temporal.py
# for parse_remote, _run, _resolve_outside_cwd, _rmtree and
# _is_link_or_junction, skf-check-workspace-drift.py for _git, _out and
# _login_options too, skf-source-root.py for parse_remote,
# skf-detect-registry.py and skf-disqualify-candidates.py for _git, the
# second for _addresses too,
# skf-extract-public-api.py for _git and _resolve_outside_cwd,
# skf-extraction-inventory.py for _resolve_outside_cwd,
# skf-health-check-seen.py for _run and _resolve_outside_cwd,
# skf-extraction-snapshot.py for parse_remote, skf-drift-sentinel.py for
# resolve, close, parse_remote, clone_path, another_login_may_read,
# login_remedy, remote_of, _build_parser, _git, _ok, _start_clock,
# _new_run_dir, _rmtree and, with skf-check-workspace-drift.py, _run
# stopping the call on a subprocess.TimeoutExpired, and skf-campaign's
# campaign-validate-pins.py for match_tags: keep those names and what they take
# and return.
# tests/bmod-skf/test_skf_source_tree.py checks that this comment names every
# script that loads this file.
def split_version(name: str) -> tuple[str, tuple] | None:
    """(prefix, sort key) of a tag name that ends in a version, else None.

    The version is a dotted number with an optional pre-release (`-rc.1`,
    `rc1`) and build (`+build`) after it; the prefix is what comes before
    it and never ends in a digit or a dot (`v`, `pkg@`, `tokio/v`). When a
    name holds several, the one with the most numbers wins, then the first
    (`lib2-v1.0` is `lib2-v` and 1.0, `v1.0.0-rc1` is `v` and 1.0.0-rc1).
    Keys sort by version: trailing zeros do not count (1.2 == 1.2.0), a
    release sorts after its pre-releases, pre-release numbers compare as
    numbers. key[1] is 0 for a pre-release, 1 for a release.
    """
    best = None
    for i, ch in enumerate(name):
        if not ch.isdigit() or (i and name[i - 1] in "0123456789."):
            continue
        m = _VERSION_TAIL_RE.fullmatch(name, i)
        if m is None:
            continue
        nums = [int(part) for part in m.group("nums").split(".")]
        if best is None or len(nums) > len(best[1]):
            best = (name[:i], nums, m.group("pre"))
    if best is None:
        return None
    prefix, nums, pre = best
    while len(nums) > 1 and nums[-1] == 0:
        nums.pop()
    if pre is None:
        return prefix, (tuple(nums), 1, ())
    ids = tuple((0, int(tok), "") if tok.isdigit() else (1, 0, tok.lower())
                for tok in re.findall(r"\d+|[A-Za-z]+", pre))
    return prefix, (tuple(nums), 0, ids)


# Keep identical to is_skippable_pinned in skf-check-workspace-drift.py
# (tests/bmod-skf/test_skf_source_tree.py pins the copy).
def is_skippable_pinned(pinned_commit: str) -> bool:
    """Recognize the scalar values that mean 'no pinned commit'."""
    if pinned_commit is None:
        return True
    stripped = pinned_commit.strip()
    return stripped == "" or stripped.lower() == "local"


# Keep identical to classify_match in skf-check-workspace-drift.py
# (tests/bmod-skf/test_skf_source_tree.py pins the copy).
def classify_match(pinned: str, head: str) -> str | None:
    """Return 'full' if pinned == head, 'short-prefix' if pinned is a prefix
    of head (≥ 7 chars to avoid coincidental collisions on short SHAs).
    Returns None on no match."""
    if pinned == head:
        return "full"
    if len(pinned) >= 7 and head.startswith(pinned):
        return "short-prefix"
    return None


# --------------------------------------------------------------------------
# git
# --------------------------------------------------------------------------


def _child_env() -> dict:
    """os.environ without the git location variables, and with no prompts."""
    env = {k: v for k, v in os.environ.items() if k not in GIT_LOCATION_VARS}
    env["LC_ALL"] = "C"
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GCM_INTERACTIVE"] = "never"
    return env


_deadline: float | None = None


def _start_clock(seconds: float | None) -> None:
    """Start the time limit of this open or advance (None: no limit)."""
    global _deadline
    _deadline = None if seconds is None else time.monotonic() + max(0.0, seconds)


def _cap(timeout: float, network: bool = False) -> float | None:
    """timeout cut to the time the limit leaves; None when none is left.

    A network call leaves the last NETWORK_RESERVE_SEC to the local steps,
    a local call the last FINAL_READ_SEC to the final reads.
    """
    if _deadline is None:
        return timeout
    left = _deadline - time.monotonic() - (NETWORK_RESERVE_SEC if network else FINAL_READ_SEC)
    return min(timeout, left) if left > 0 else None


def _expired() -> bool:
    """True once no network call may start: the time limit is (nearly) spent."""
    return _cap(1.0, network=True) is None


def _out_of_time() -> bool:
    """True once no call at all may start."""
    return _cap(1.0) is None


def _late(reason: str | None, network_reasons: tuple, local_reasons: tuple, said: str = "") -> bool:
    """True when the time limit, not the reason itself or a refusal that `said` holds, explains a failure."""
    return not another_login_may_read(said) and (
        (reason in network_reasons and _expired()) or (reason in local_reasons and _out_of_time()))


def _stop(proc: subprocess.Popen, windows: bool = os.name == "nt") -> bool:
    """Stop proc and everything it started once the time limit runs out.

    POSIX sends SIGTERM to its process group first, so git removes its lock
    files, then SIGKILL to whatever is left; Windows runs taskkill /T /F.
    Returns True when proc itself had to be killed (taskkill /F, or SIGKILL
    once SIGTERM had not ended it) and has ended: the lock files it held
    stay behind. False when SIGTERM ended it, or when it has not ended.
    """
    killed = windows
    try:
        if windows:
            taskkill = _resolve_outside_cwd("taskkill")
            if taskkill:
                subprocess.run([taskkill, "/F", "/T", "/PID", str(proc.pid)], stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=KILL_WAIT_SEC, check=False)
            proc.kill()
        else:
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=KILL_WAIT_SEC)
                ended = True
            except subprocess.TimeoutExpired:
                ended = False
            os.killpg(proc.pid, signal.SIGKILL)
            killed = not ended
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    try:
        proc.wait(timeout=KILL_WAIT_SEC)
    except subprocess.TimeoutExpired:
        return False
    return killed


def _run(argv: list[str], timeout: float | None, env: dict | None = None) -> tuple[int | None, bytes, bytes, bool]:
    """Run argv with no stdin and _child_env(), the variables of `env` added; (returncode, stdout, stderr, killed).

    returncode is None when the time limit stopped the call, and killed is
    True when it then had to be killed (see _stop). Output goes to
    temporary files, not pipes: on Windows a child git starts (ssh, the
    https transport) inherits the pipes and keeps them open after git is
    stopped, and reading a pipe to its end would wait for it. The call gets
    a process group (a POSIX session) of its own, so _stop reaches all it
    started. Raises OSError or ValueError when argv cannot start.
    """
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        kwargs["start_new_session"] = True
    with tempfile.TemporaryFile() as out_f, tempfile.TemporaryFile() as err_f:
        proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=out_f, stderr=err_f,
                                env={**_child_env(), **(env or {})}, **kwargs)
        killed = False
        try:
            returncode = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            killed = _stop(proc)
            returncode = None
        out_f.seek(0)
        err_f.seek(0)
        return returncode, out_f.read(), err_f.read(), killed


# _git's returncode for a call the time limit stopped once it had started:
# STOPPED when SIGTERM ended it, so git removed its lock files itself, and
# KILLED when it had to be killed (see _stop), so they stay behind.
STOPPED = -2
KILLED = -3


def _git(cwd: str | Path, *args: str, timeout: float = LOCAL_TIMEOUT_SEC, network: bool = False,
         limited: bool = True, env: dict | None = None) -> tuple[int, bytes, str] | None:
    """Run `git -C <cwd> <args>` with no hooks and the git location variables removed, those of `env` added.

    Returns None when git cannot be found (or only as a shim in CWD) or
    cannot start, (-1, b"", "timeout") when the time limit leaves no time
    to start the call (`limited`; see _cap), (STOPPED or KILLED, stdout
    bytes, "timeout") when the limit stopped it, and otherwise (returncode,
    stdout bytes, stderr text). stdout is not stripped: the `-z` outputs
    need the raw bytes.
    """
    exe = _resolve_outside_cwd("git")
    if exe is None:
        return None
    if limited:
        timeout = _cap(timeout, network)
        if timeout is None:
            return -1, b"", "timeout"
    else:
        timeout = min(timeout, FINAL_READ_SEC)
    try:
        returncode, stdout, stderr, killed = _run([exe, "-c", f"core.hooksPath={os.devnull}", "-C", str(cwd),
                                                   *args], timeout, env)
    except (OSError, ValueError):
        return None
    if returncode is None:
        return (KILLED if killed else STOPPED), stdout, "timeout"
    return returncode, stdout, stderr.decode("utf-8", errors="replace")


def _ok(res: tuple[int, bytes, str] | None) -> bool:
    return res is not None and res[0] == 0


def _out(res: tuple[int, bytes, str] | None) -> str:
    """The first stdout line of a successful call, else ""."""
    if not _ok(res):
        return ""
    lines = res[1].decode("utf-8", errors="replace").strip().splitlines()
    return lines[0].strip() if lines else ""


def _last_error(stderr: str | None) -> str:
    """The last `fatal:`/`error:` line of git's stderr, else its last line, with no login of an address in it."""
    lines = [_addresses().in_message(line.strip()) for line in (stderr or "").splitlines() if line.strip()]
    for line in reversed(lines):
        if line.startswith(("fatal:", "error:")):
            return line
    return lines[-1] if lines else "git failed"


def _err(res: tuple[int, bytes, str] | None) -> str:
    if res is None:
        return "git could not run"
    return _last_error(res[2])


def _rev(cwd: str | Path, rev: str, limited: bool = True) -> str | None:
    """The full commit `rev` names in the repository at cwd, else None."""
    sha = _out(_git(cwd, "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}", limited=limited))
    return sha if SHA40_RE.match(sha) else None


# --------------------------------------------------------------------------
# Which sources this helper takes
# --------------------------------------------------------------------------


@functools.cache
def _addresses():
    """skf-source-root.py from this folder: its without_login gives the form of an address that files and messages
    hold."""
    path = Path(__file__).resolve().parent / "skf-source-root.py"
    spec = importlib.util.spec_from_file_location("skf_source_root_for_source_tree", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _one_name(part: str) -> bool:
    """True when part names one folder inside its parent on every platform.

    Not `\\`, `:` or a control character, and not only dots and spaces:
    Windows drops a name's trailing dots and spaces, so `.. ` is `..` there.
    """
    return bool(part.rstrip(". ")) and not _NOT_A_NAME_RE.search(part)


def _host_path(value: str) -> re.Match | None:
    """The match of an https address without its scheme, else None.

    `github.com/owner/repo`, `gitlab.com/group/sub/repo` and
    `git.example.com:8443/owner/repo` are such addresses. As with the
    `owner/repo` shorthand, a local path of that name comes first: a Go
    workspace holds folders named `github.com/owner/repo`. Analyze Source
    reads the same form by the same rule (clone_url in
    skf-skill-inventory.py), and its briefs keep it as it was typed.
    """
    m = _HOST_PATH_RE.match(value)
    return m if m and not os.path.exists(value) else None


def parse_remote(value: str | None) -> tuple[str, tuple[str, ...], str] | None:
    """(host, owner_parts, repo) for a remote repository, else None.

    Accepts https/http/ssh/git URLs, scp-like `user@host:owner/repo`, an
    https address without its scheme (see _host_path) and the `owner/repo`
    shorthand (github.com); the last two only when no such local path
    exists. A local path, `file:` URL or `<transport>::` address is None,
    and so is a host, owner or repository part that is not one folder name
    (see _one_name): SKF's clone and this run's tree are folders named
    after them.
    """
    if not value:
        return None
    value = value.strip()
    if re.search("[@?#]", value):  # neither a login nor a `?token=...` is a part of a folder's name
        bare = _addresses().without_login(value, page=False)
        value = bare if "://" in value or not _SCP_RE.match(bare) else value  # ssh takes no password in `git:pw@host:`
    if (
        not value
        or value.startswith(("-", "/", "./", "../", "~"))
        or value.lower().startswith("file:")
        or "::" in value
        or _DRIVE_RE.match(value)
    ):
        return None
    m = _URL_RE.match(value) or _host_path(value)
    if m:
        host, path = m.group("host"), m.group("path")
    else:
        m = _SCP_RE.match(value)
        if m:
            host, path = m.group("host"), m.group("path")
        elif _SHORTHAND_RE.match(value) and not os.path.exists(value):
            host, path = "github.com", value
        else:
            return None
    parts = path.split("/")
    if parts and parts[-1].endswith(".git"):
        parts[-1] = parts[-1][: -len(".git")]
    if len(parts) < 2 or not all(_one_name(part) for part in (host, *parts)):
        return None
    return host.lower(), tuple(parts[:-1]), parts[-1]


def _key(parsed: tuple[str, tuple[str, ...], str]) -> tuple:
    host, owner, repo = parsed
    return host.casefold(), tuple(part.casefold() for part in owner), repo.casefold()


def _url(source_repo: str, parsed: tuple[str, tuple[str, ...], str]) -> str:
    """The URL git reads: source_repo itself, or https for the shorthand and an address without its scheme."""
    value = source_repo.strip()
    front, login, rest = _addresses()._parts(value)
    if _host_path(value if front else rest):  # `<user>:<password>@<host>/<owner>/<repo>` is no address of ssh
        return f"https://{login}{rest.rstrip('/')}"
    if "://" in value or (_SCP_RE.match(value) and not _SHORTHAND_RE.match(value)):
        return value
    host, owner, repo = parsed
    return f"https://{host}/{'/'.join(owner)}/{repo}"


def _one_address(url: str) -> str:
    """`url` without its login, as two spellings of one address compare: scheme, host, port and path must be the same,
    for another port or scheme can be another server."""
    scheme, _, rest = _addresses().without_login(url, page=False).partition("://")
    host, _, path = re.split("[?#]", rest)[0].partition("/")
    return f"{scheme.lower()}://{host.lower()}/{path.rstrip('/').removesuffix('.git')}"


def _login(url: str) -> str:
    """The login before the host of an address, with its `@`, or ""."""
    return _addresses()._parts(url)[1]


def another_login_may_read(message: str) -> bool:
    """True when git says that the server wants a login git does not have, refused the one it got, or answers as it does
    to an account that may not see the repository."""
    return bool(_ASKS_LOGIN_RE.search(message) or _NOT_SEEN_RE.search(message))


def _refused(answer: tuple[int, bytes, str] | None) -> bool:
    return answer is not None and answer[0] > 0 and another_login_may_read(answer[2])


def _login_options(url: str) -> list[str]:
    """git's options for a call with a password out of a file or of the clone, which stays away from the user's helper:
    git would store it there, and has it forget the user's own login when the server refuses this one."""
    return ["-c", "credential.helper="] if ":" in _login(url) else []


class _Remote:
    """The remote a run reads, and the login git reads it with.

    git is asked at the address as given, as if there were no other. Only when the server then wants another login come
    the same address without its login, for which git asks the user's credential helper, and the one SKF's clone was
    made with. The first that works serves the rest of the run."""

    def __init__(self, source_repo: str, parsed: tuple[str, tuple[str, ...], str], clone: str | None) -> None:
        self.given = self.url = _url(source_repo, parsed)
        self.clone = clone
        self.worked = self.refused = False  # what git answered at `url`, and at `given`

    @functools.cached_property
    def _left(self) -> list[str]:
        """The other addresses that are still to try."""
        return list(self._others())

    def _others(self):
        bare = _addresses().without_login(self.given, page=False)
        if bare != self.given:
            yield bare
        origin = _out(_git(self.clone, "config", "--get", "remote.origin.url")) if self.clone else ""
        if _login(origin) and _login(origin) != _login(self.given) and _one_address(origin) == _one_address(bare):
            # An `insteadOf` of the user can send this address to another server, the login in its path.
            sent = _out(_git(tempfile.gettempdir(), "ls-remote", "--get-url", "--", origin))
            if _one_address(sent) == _one_address(origin):
                yield origin

    def next(self) -> bool:
        """Turn to the next address, once the server refused this one; False, and back to the first, when none is
        left."""
        self.refused, self.worked = True, False
        self.url = self._left.pop(0) if self._left else self.given
        return self.url != self.given

    def options(self) -> list[str]:
        """git's options for a call at `url`. A password that was given and works is stored, as git does for any
        command."""
        return [] if self.worked and self.url == self.given else _login_options(self.url)

    def git(self, cwd: str | Path, *args, timeout: float) -> tuple[int, bytes, str] | None:
        """git's answer to a call on the network; this remote among `args` stands for its address. The first error when
        no address works. Nobody is asked for a password while another address is left, which may need none: an empty
        GIT_ASKPASS keeps git from core.askPass too, and ssh reads the other."""
        def ask():
            silent = {"GIT_ASKPASS": "", "SSH_ASKPASS": ""} if self._left else None
            return _git(cwd, *self.options(), *(self.url if arg is self else arg for arg in args), timeout=timeout,
                        network=True, env=silent)
        first = answer = ask()
        if _refused(first):
            while self.next():
                answer = ask()
                if answer is None or answer[0] <= 0:  # it worked, or the time limit ended it
                    break
            if not _ok(answer):
                answer = first
        self.worked |= _ok(answer)
        return answer


def remote_of(source_repo: str) -> _Remote | None:
    """The remote with the login of SKF's clone of it, for a helper that asks git itself."""
    parsed = parse_remote(source_repo)
    return _Remote(source_repo, parsed, str(clone_path(parsed))) if parsed else None


def workspace_root() -> Path:
    return Path(os.path.expanduser(os.environ.get("SKF_WORKSPACE") or "~/.skf/workspace"))


def clone_path(parsed: tuple[str, tuple[str, ...], str]) -> Path:
    host, owner, repo = parsed
    return workspace_root().joinpath("repos", host, *owner, repo)


def _stays_inside(parsed: tuple[str, tuple[str, ...], str]) -> bool:
    """A second guard behind parse_remote: SKF's clone path for parsed lies
    inside `repos/` of the workspace, and the repository name, which names
    this run's tree inside its run folder, is one folder name."""
    repos = os.path.normcase(os.path.abspath(workspace_root() / "repos"))
    clone = os.path.normcase(os.path.abspath(clone_path(parsed)))
    try:
        inside = clone != repos and os.path.commonpath([repos, clone]) == repos
    except ValueError:  # another drive
        return False
    repo = parsed[2]
    return inside and repo not in (".", "..") and os.path.dirname(os.path.join("run", repo)) == "run"


def _stat_dir(p: str | Path) -> bool | None:
    """True for a folder, False when nothing is there, None when unreadable.

    os.stat, not pathlib: from Python 3.14 pathlib answers False inside a
    folder it cannot search instead of raising.
    """
    try:
        st = os.stat(p)
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError:
        return None
    return stat.S_ISDIR(st.st_mode)


def _clone_matches(path: str | Path, parsed: tuple[str, tuple[str, ...], str]) -> bool:
    """True when path is the top of a clone whose origin is the same repository."""
    top = _out(_git(path, "rev-parse", "--show-toplevel"))
    if not top or not _same_path(top, path):
        return False
    origin = parse_remote(_out(_git(path, "config", "--get", "remote.origin.url")))
    return origin is not None and _key(origin) == _key(parsed)


def _named_as_clone(root: str, parsed: tuple[str, tuple[str, ...], str]) -> bool:
    """True when root ends as SKF's clone of parsed does: `repos/<host>/<owner...>/<repo>`.

    Letter case never matters: create-skill copies the host as the URL
    spells it, and _clone_matches checks the origin.
    """
    host, owner, repo = parsed
    tail = tuple(p.casefold() for p in ("repos", host, *owner, repo))
    return tuple(p.casefold() for p in Path(os.path.abspath(root)).parts[-len(tail):]) == tail


def classify(source_repo: str, source_root: str) -> dict:
    """Decide whether source_root is SKF's clone of source_repo."""
    out = {"parsed": None, "clone": None, "usable": False, "skip_reason": None, "warnings": []}
    parsed = parse_remote(source_repo)
    if parsed is None or not _stays_inside(parsed):
        out["skip_reason"] = "not-remote"
        return out
    root = os.path.expanduser(source_root.strip()) if source_root else ""
    if _host_path(source_repo.strip()) and not (root and _named_as_clone(root, parsed)):
        # Through 14.4.0 SKF read this form as a local folder: a skill from
        # then has no clone, and `--source-root` says where its source is.
        out["skip_reason"] = "not-remote"
        return out
    out["parsed"] = parsed
    if not root:
        out["skip_reason"] = "not-workspace-clone"
        return out
    workspace_clone = clone_path(parsed)
    if _same_path(root, workspace_clone):
        state = _stat_dir(workspace_clone)
        if state is False:
            out["clone"] = str(workspace_clone)
        elif state is True and _clone_matches(workspace_clone, parsed):
            out["clone"] = str(workspace_clone)
            out["usable"] = True
        else:
            out["warnings"].append(
                f"{workspace_clone} is not SKF's clone of {source_repo}; "
                "this run reads a fresh copy and leaves that folder alone"
            )
        return out
    if _stat_dir(root) is True and _named_as_clone(root, parsed) and _clone_matches(root, parsed):
        out["clone"] = root
        out["usable"] = True
        return out
    out["skip_reason"] = "not-workspace-clone"
    return out


# --------------------------------------------------------------------------
# Refs
# --------------------------------------------------------------------------


def _ref_ok(ref: str) -> bool:
    if not REF_RE.fullmatch(ref) or ref == "@":
        return False
    return _ok(_git(tempfile.gettempdir(), "check-ref-format", "--allow-onelevel", f"refs/tags/{ref}"))


def _ref_ok_without_git(ref: str) -> bool:
    """_ref_ok for a machine that has no git: git's own rules, for the characters REF_RE lets through."""
    return (bool(REF_RE.fullmatch(ref)) and ref != "@" and ".." not in ref and not ref.endswith(".")
            and all(part and not part.startswith(".") and not part.endswith(".lock") for part in ref.split("/")))


def resolve_ref(remote: _Remote, ref: str) -> tuple[str, str | None, str | None, str | None, str | None]:
    """(state, kind, sha, remote_ref, error) for ref on the remote.

    state is "ok", "ref-not-found" or "unreachable" (error then holds git's
    last error line). A full commit needs no network.
    """
    if SHA40_RE.match(ref):
        return "ok", "commit", ref, ref, None
    if ref == "HEAD":
        patterns = ["HEAD"]
    else:
        patterns = [f"refs/tags/{ref}", f"refs/tags/{ref}^{{}}", f"refs/heads/{ref}"]
    res = remote.git(tempfile.gettempdir(), "ls-remote", "--", remote, *patterns, timeout=LS_REMOTE_TIMEOUT_SEC)
    if not _ok(res):
        return "unreachable", None, None, None, _err(res)
    refs = {}
    for line in res[1].decode("utf-8", errors="replace").splitlines():
        sha, _, name = line.partition("\t")
        if SHA40_RE.match(sha.strip()) and name.strip():
            refs[name.strip()] = sha.strip()
    for name, kind, remote_ref in (
        (f"refs/tags/{ref}^{{}}", "tag", f"refs/tags/{ref}"),
        (f"refs/tags/{ref}", "tag", f"refs/tags/{ref}"),
        (f"refs/heads/{ref}", "branch", f"refs/heads/{ref}"),
        ("HEAD", "head", "HEAD"),
    ):
        if name in refs and (ref == "HEAD") == (name == "HEAD"):
            return "ok", kind, refs[name], remote_ref, None
    return "ref-not-found", None, None, None, None


def list_tags(remote: _Remote) -> tuple[dict | None, str | None]:
    """({tag: commit}, None) for the remote, or (None, git's last error line).

    An annotated tag maps to the commit it names (its peeled `^{}` line).
    """
    res = remote.git(tempfile.gettempdir(), "ls-remote", "--tags", "--", remote, timeout=LS_REMOTE_TIMEOUT_SEC)
    if not _ok(res):
        return None, _err(res)
    tags = {}
    for line in res[1].decode("utf-8", errors="replace").splitlines():
        sha, _, name = line.partition("\t")
        sha, name = sha.strip(), name.strip()
        if not SHA40_RE.match(sha) or not name.startswith("refs/tags/"):
            continue
        name = name[len("refs/tags/"):]
        if name.endswith("^{}"):
            tags[name[:-3]] = sha
        else:
            tags.setdefault(name, sha)
    return tags, None


def can_be_typed(tag: str) -> bool:
    """True for a tag a step may type into a command. A repository names its
    own tags and git takes `v1$(...)`, so match_tags and nearest_tags, whose
    tags a step types, leave out one that holds a character a shell reads
    inside quotes or that starts with `-`."""
    return not tag.startswith("-") and not _SHELL_ACTIVE_RE.search(tag)


def _tag_forms(version: str, name: str | None, implicit: bool) -> tuple[list[str], str, list[str]]:
    """The names a tag of `version` can have, in the order they are tried: those before the scoped one, the version
    without its leading `v`, and those after the scoped one, which no one can write down without the tag list."""
    bare = version[1:] if re.match(r"^[vV]\d", version) else version
    if not name or implicit:
        return [version, f"v{bare}"], bare, []
    return [version, f"v{bare}", f"{name}@{bare}"], bare, [f"{name}/v{bare}", f"{name}/{bare}", f"{name}-v{bare}"]


def match_tags(tags, version: str, name: str | None = None, implicit: bool = False) -> list[str]:
    """The tags that name `version`, in the order the forms are tried.

    Implicit: the version as given and `v<version>`. Otherwise also, with
    name, `<name>@<v>`, `@<scope>/<name>@<v>` (any scope, by name),
    `<name>/v<v>`, `<name>/<v>` and `<name>-v<v>`, where <v> drops a
    leading `v` of the version. Only tags can_be_typed takes.
    """
    forms, bare, after = _tag_forms(version, name, implicit)
    if after:
        scoped = re.compile(rf"@[^/@]+/{re.escape(name)}@{re.escape(bare)}")
        forms += [*sorted(t for t in tags if scoped.fullmatch(t)), *after]
    return [tag for tag in dict.fromkeys(forms) if tag in tags and can_be_typed(tag)]


def nearest_tags(tags, version: str, count: int = NEAREST_TAGS) -> list[str]:
    """Up to `count` tags can_be_typed takes that sort next to `version` by version, newest first."""
    wanted = split_version(version)
    if wanted is None:
        return []
    keyed = sorted((split[1], tag) for tag in tags
                   if can_be_typed(tag) and (split := split_version(tag)) is not None)
    at = bisect.bisect_left([key for key, _tag in keyed], wanted[1])
    lo, hi, picked = at - 1, at, []
    while len(picked) < count and (lo >= 0 or hi < len(keyed)):
        if hi < len(keyed) and (lo < 0 or hi - at <= at - 1 - lo):
            picked.append(keyed[hi])
            hi += 1
        else:
            picked.append(keyed[lo])
            lo -= 1
    return [tag for _key, tag in sorted(picked, reverse=True)]


# --------------------------------------------------------------------------
# Run folders
# --------------------------------------------------------------------------


def _on_rm_error(func, path, _exc) -> None:
    """Make a read-only entry writable (Windows git pack files), then retry.

    A link is never chmod-ed: that would change the file it points to.
    """
    try:
        if not os.path.islink(path):
            os.chmod(path, stat.S_IMODE(os.lstat(path).st_mode) | stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def _long_path(path: str) -> str:
    """The extended-length form of an absolute Windows path (`\\\\?\\C:\\...`,
    `\\\\?\\UNC\\server\\...`), which Windows accepts past MAX_PATH (260
    characters) even where long paths are not enabled."""
    if path.startswith("\\\\?\\"):
        return path
    if path.startswith("\\\\"):
        return "\\\\?\\UNC\\" + path[2:]
    return "\\\\?\\" + path


def _rmtree(path: str | Path, windows: bool = os.name == "nt") -> bool:
    """Remove a folder tree; True when nothing is left at path.

    On Windows through the extended-length path: the checkout passes
    core.longpaths, so git writes files past MAX_PATH that a plain path
    can neither list nor remove.
    """
    target = _long_path(os.path.abspath(path)) if windows else path
    if sys.version_info >= (3, 12):
        shutil.rmtree(target, onexc=_on_rm_error)
    else:
        shutil.rmtree(target, onerror=_on_rm_error)
    return not os.path.lexists(path)


def _tree_roots() -> list[Path]:
    return [workspace_root() / "trees", Path(tempfile.gettempdir())]


def sweep(warnings: list[str]) -> None:
    """Remove run folders whose name stamp is STALE_TREE_DAYS old or more."""
    now = datetime.now(timezone.utc)
    for root in _tree_roots():
        try:
            names = os.listdir(root)
        except OSError:
            continue
        for name in names:
            m = TREE_NAME_RE.match(name)
            if not m:
                continue
            try:
                stamp = datetime.strptime(m.group(1), STAMP_FORMAT).replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            if now - stamp < timedelta(days=STALE_TREE_DAYS):
                continue  # recent, or stamped in the future
            path = root / name
            if _is_link_or_junction(path):
                continue
            try:
                st = os.lstat(path)
            except OSError:
                continue
            if not stat.S_ISDIR(st.st_mode):
                continue
            if os.name != "nt" and st.st_uid != os.getuid():
                continue
            if not _rmtree(path):
                warnings.append(f"could not remove {path}")


def _new_run_dir(warnings: list[str]) -> Path | None:
    prefix = f"{TREE_PREFIX}{datetime.now(timezone.utc).strftime(STAMP_FORMAT)}-"
    trees = workspace_root() / "trees"
    try:
        os.makedirs(trees, exist_ok=True)
        return Path(tempfile.mkdtemp(prefix=prefix, dir=trees))
    except OSError:
        warnings.append(f"could not create a tree folder under {trees}; using the system temp folder")
    try:
        return Path(tempfile.mkdtemp(prefix=prefix, dir=tempfile.gettempdir()))
    except OSError:
        return None


def _write_run_file(run: Path, name: str, obj: dict) -> None:
    """Write obj to a file of this call's run folder. A failed write removes the folder: nobody learns its path to close it."""
    # O_BINARY (Windows only; 0 elsewhere) suppresses the text-mode \n -> \r\n
    # translation that would otherwise corrupt verbatim writes on Windows.
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(run / name, flags, 0o644)
        try:
            rest = memoryview(json.dumps(obj).encode("utf-8"))
            while rest:
                rest = rest[os.write(fd, rest):]  # os.write may write fewer bytes than asked
        finally:
            os.close(fd)
    except OSError:
        with contextlib.suppress(Exception):  # whatever the removal raises, the user reads the error of the write
            _rmtree(run)
        raise


def _read_record(run: Path) -> dict | None:
    """run.json of run folder `run` when it names this tool and a tree inside the folder, else None."""
    try:
        with open(run / RUN_FILE, encoding="utf-8") as fh:
            record = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict) or record.get("tool") != TOOL or not isinstance(record.get("tree"), str):
        return None
    if not _same_path(Path(record["tree"]).parent, run):
        return None
    return record


def _locate_run(given: Path) -> tuple[Path, Path | None]:
    """(run folder, tree) for a --tree value: the tree open printed, or its run folder (tree None).

    An agent may bind the run folder, where changed-files.json sits, rather
    than the tree: a folder named like a run folder that holds run.json (or
    is gone) is taken as one.
    """
    if TREE_NAME_RE.match(given.name) and (not os.path.lexists(given) or os.path.isfile(given / RUN_FILE)):
        return given, None
    return given.parent, given


def _seed(tree: Path, sha: str, name: str, clone: str | None, usable: bool, remote: _Remote,
          remote_ref: str | None) -> bool:
    """Fetch one commit into refs/skf/<name> of the tree.

    From the shared clone when it holds the commit (a local fetch only reads
    the clone), otherwise from the remote. True when the ref names a commit.
    """
    dest = f"refs/skf/{name}"
    if usable and clone and sha and _ok(_git(clone, "cat-file", "-e", f"{sha}^{{commit}}")):
        _git(tree, "fetch", "--quiet", "--no-tags", "--depth", "1", "--", str(clone), f"+{sha}:{dest}")
        if _rev(tree, dest):
            return True
    if remote_ref:
        remote.git(tree, "fetch", "--quiet", "--no-tags", "--depth", "1", "--", remote, f"+{remote_ref}:{dest}",
                   timeout=NETWORK_TIMEOUT_SEC)
    return _rev(tree, dest) is not None


def _make_tree(source_repo: str, repo: str, sha: str, clone: str | None, usable: bool, remote: _Remote,
               remote_ref: str | None, warnings: list[str]) -> tuple[Path | None, dict | None, str | None]:
    """A new run folder whose tree holds sha in refs/skf/target: (tree, run.json record, None).

    (None, None, None) when no run folder could be made, and (None, None,
    error line) when the commit could not be fetched; the folder is then
    removed again.
    """
    run = _new_run_dir(warnings)
    if run is None:
        return None, None, None
    tree = run / repo
    record = {"tool": TOOL, "created": datetime.now(timezone.utc).strftime(STAMP_FORMAT), "tree": str(tree),
              "source_repo": _addresses().without_login(source_repo, page=False), "clone": clone}
    _write_run_file(run, RUN_FILE, record)
    init = _git(run, "init", "--quiet", "--template=", repo)
    if _ok(init) and _seed(tree, sha, "target", clone, usable, remote, remote_ref):
        return tree, record, None
    _rmtree(run)
    return None, None, _err(init) if not _ok(init) else "the commit could not be fetched"


def _check_out(tree: Path) -> tuple[str | None, tuple[int, bytes, str] | None]:
    """Check the tree out at refs/skf/target: (the commit, or None when that failed; git's result)."""
    target_commit = _rev(tree, "refs/skf/target")
    checkout = _git(tree, *CHECKOUT_OPTS, "checkout", "--quiet", "--detach", target_commit or "",
                    timeout=NETWORK_TIMEOUT_SEC)
    if not target_commit or not _ok(checkout) or _rev(tree, "HEAD") != target_commit:
        return None, checkout
    return target_commit, checkout


def _unavailable(out: dict, reason: str, message: str) -> tuple[int, dict]:
    """Mark out unavailable and null the result keys the command reports (open or resolve)."""
    out.update(status="unavailable", reason=reason, message=message)
    for key in ("tree", "target_commit", "moved", "diff_status", "changed_files", "changed_counts",
                "source_commit"):
        if key in out:
            out[key] = None
    return 3, out


# --------------------------------------------------------------------------
# open
# --------------------------------------------------------------------------


def _diff(tree: Path, base: str, target: str) -> list[dict] | None:
    if base == target:
        return []
    res = _git(tree, "diff", "--name-status", "-z", "--no-renames", base, target)
    if not _ok(res):
        return None
    fields = res[1].split(b"\0")
    files = []
    for i in range(0, len(fields) - 1, 2):
        status_letter = fields[i].decode("ascii", errors="replace")[:1]
        path = fields[i + 1].decode("utf-8", errors="surrogateescape")
        status_letter = "M" if status_letter == "T" else status_letter
        if status_letter in ("A", "M", "D") and path:
            files.append({"status": status_letter, "path": path})
    return sorted(files, key=lambda f: f["path"])


def open_tree(args: argparse.Namespace) -> tuple[int, dict]:
    out = {
        "status": None, "skip_reason": None, "reason": None, "message": None, "tree": None,
        "clone": None, "target_ref": None, "ref_kind": None, "target_commit": None,
        "moved": None, "diff_status": None, "changed_files": None, "changed_counts": None,
        "warnings": [],
    }
    _start_clock(args.timeout)
    source_repo = args.source_repo.strip()
    ref = (args.target_ref or args.source_ref or "").strip()
    if ref.lower() in HEAD_ALIASES:
        ref = "HEAD"
    elif re.fullmatch(r"[0-9A-Fa-f]{40}", ref):
        ref = ref.lower()

    def _unavailable_or_late(reason: str, message: str) -> tuple[int, dict]:
        if _late(reason, _OPEN_NETWORK_LATE, _OPEN_LOCAL_LATE, message):
            reason = "timed-out"
            message = (f"Reading {ref} of {source_repo} did not finish within the "
                       f"{args.timeout:g}-second time limit; a first fetch of a large repository is slow")
        return _unavailable(out, reason, message)

    found = classify(source_repo, args.source_root)
    out["warnings"].extend(found["warnings"])
    if found["skip_reason"]:
        if found["parsed"] is not None and _out_of_time():
            # The clone checks were cut short: never read the folder as it stands.
            out["target_ref"] = ref
            return _unavailable_or_late("upstream-unreachable", "")
        out.update(status="skipped", skip_reason=found["skip_reason"])
        return 0, out
    parsed, clone, usable = found["parsed"], found["clone"], found["usable"]
    out["clone"] = clone
    out["target_ref"] = ref
    if _resolve_outside_cwd("git") is None:
        return _unavailable(out, "git-unavailable",
                            f"git is not installed; update-skill needs it to read {source_repo}")
    if ref != "HEAD" and not SHA40_RE.match(ref) and not _ref_ok(ref):
        return _unavailable_or_late("invalid-ref", f"{ref} is not a valid tag or branch name")

    sweep(out["warnings"])

    # `null` and `none` are a JSON null written out, as for --source-ref.
    pinned = (args.pinned_commit or "").strip().lower()
    pin = "" if is_skippable_pinned(pinned) or pinned in ("null", "none") else pinned
    pin_full, pin_local = None, False
    if pin and usable:
        pin_full = _rev(clone, pin)
        pin_local = pin_full is not None
    if pin_full is None and SHA40_RE.match(pin):
        pin_full = pin

    remote = _Remote(source_repo, parsed, clone if usable else None)
    state, kind, sha, remote_ref, error = resolve_ref(remote, ref)
    offline_message = None
    if state == "ref-not-found":
        return _unavailable(out, "ref-not-found",
                            f"{ref} is neither a tag nor a branch of {source_repo}; "
                            "pass the ref to use with --target-ref")
    if state == "unreachable":
        if args.target_ref:
            return _unavailable_or_late("upstream-unreachable",
                                        f"Could not reach {source_repo} ({error}), so {ref} could not be read")
        if not pin_local:
            pinned = pin[:12] or "(none recorded)"
            return _unavailable_or_late("upstream-unreachable",
                                        f"Could not reach {source_repo} ({error}), and no local copy of the "
                                        f"pinned commit {pinned} exists")
        sha, kind, remote_ref = pin_full, "pinned", None
        offline_message = (f"Could not reach {source_repo} ({error}); read the pinned commit "
                           f"{pin_full[:12]} from the local copy, so upstream changes were not checked")

    while True:
        tree, record, fetch_error = _make_tree(source_repo, parsed[2], sha, clone, usable, remote, remote_ref,
                                               out["warnings"])
        if tree is not None:
            break
        if fetch_error is None:
            return _unavailable(out, "tree-folder-failed",
                                "Could not create a folder for this run's source tree in the SKF "
                                "workspace or the system temp folder")
        if offline_message is None and not args.target_ref and pin_local:
            sha, kind, remote_ref = pin_full, "pinned", None
            offline_message = (f"Could not fetch {ref} from {source_repo}; read the pinned commit "
                               f"{pin_full[:12]} from the local copy, so upstream changes were not checked")
            continue
        return _unavailable_or_late("fetch-failed", f"Could not fetch {ref} from {source_repo}: {fetch_error}")

    run = tree.parent
    target_commit, checkout = _check_out(tree)
    if target_commit is None:
        _rmtree(run)
        return _unavailable_or_late("checkout-failed",
                                    f"Could not check out {ref} of {source_repo}: {_err(checkout)}")

    moved = None if not pin else classify_match(pin, target_commit) is None
    base = None
    if moved is False:
        base = target_commit
    elif pin_full and _seed(tree, pin_full, "base", clone, usable, remote,
                            pin_full if SHA40_RE.match(pin_full) else None):
        base = _rev(tree, "refs/skf/base")

    files = _diff(tree, base, target_commit) if base else None
    if files is None:
        if pin_full and _expired():
            out["warnings"].append(f"the list of files changed since {pin_full[:12]} was not built within "
                                   f"the {args.timeout:g}-second time limit")
        out.update(diff_status="unavailable", changed_files=None, changed_counts=None)
    else:
        _write_run_file(run, CHANGED_FILE, {"base": base, "target": target_commit, "files": files})
        counts = {"added": 0, "modified": 0, "deleted": 0}
        for entry in files:
            counts[{"A": "added", "M": "modified", "D": "deleted"}[entry["status"]]] += 1
        out.update(diff_status="ok", changed_files=str(run / CHANGED_FILE), changed_counts=counts)

    record["target_commit"] = target_commit
    record["login_worked"] = remote.worked and not remote.refused  # for advance, which makes no request of its own
    _write_run_file(run, RUN_FILE, record)
    out.update(status="offline" if offline_message else "ready", message=offline_message,
               tree=str(tree), ref_kind=kind, target_commit=target_commit, moved=moved)
    return 0, out


# --------------------------------------------------------------------------
# resolve
# --------------------------------------------------------------------------


def _given(value: str | None) -> str:
    """value stripped; "" for an empty, `null` or `none` value (a JSON null written out)."""
    value = (value or "").strip()
    return "" if value.lower() in ("null", "none") else value


def _tag_resolution() -> dict:
    return {"status": "none", "mode": None, "requested": None, "candidates": [], "nearest": [], "reason": None}


def _no_target_ref(out: dict, source_repo: str, target_ref: str, version: str) -> None:
    """Say that the repository does not have --target-ref."""
    out["tag_resolution"].update(status="fallback-head", reason="target-ref-not-found")
    out["warnings"].append(f"target_ref ({target_ref}) does not resolve in {source_repo}; "
                           + ("falling back to version matching" if version else "reading HEAD"))


def _pick_tag(out: dict, tags, source_repo: str, version: str, name: str, args: argparse.Namespace,
              unlisted: str | None = None) -> str | None:
    """The one tag of `tags` that names `version`, else None: with `status` set to ambiguous when several do, and
    with the warning that `HEAD` is read when none does. `unlisted` says why the tag list could not be read."""
    picked = out["tag_resolution"]
    picked["candidates"] = candidates = match_tags(tags, version, name or None, implicit=args.implicit)
    if len(candidates) > 1:
        picked["status"] = "ambiguous"
        out.update(status="ambiguous",
                   message=(f"Several tags of {source_repo} match version {version}: {', '.join(candidates)}. "
                            f"Run {args.cmd} again with the one to use as --target-ref."))
        return None
    if candidates:
        picked["status"] = "matched"
        return candidates[0]
    nearest = nearest_tags(tags, version)
    picked.update(status="fallback-head", reason="no-matching-tag", nearest=nearest)
    near = f"nearest tags: {', '.join(nearest) or 'none'}" if unlisted is None else (
        f"the tag list could not be read, so the nearest tags are not known: {unlisted}")
    out["warnings"].append(f"no tag of {source_repo} matches version {version}; reading HEAD, the default branch ({near})")
    return None


def resolve(args: argparse.Namespace) -> tuple[int, dict]:
    args.remote = None
    code, out = _resolve(args)
    if args.update_clone and args.remote is not None:
        _keep_login(args.remote, out["clone"], out["warnings"])
    return code, out


def keep_login(args: argparse.Namespace) -> dict:
    """What resolve --keep-login prints: the address without its login, once SKF's clone was given that login."""
    clean = _addresses().without_login(args.source_repo)
    if clean == args.source_repo or not _login(args.source_repo):
        return {"status": "no-login", "source_repo": clean, "warnings": []}
    args.update_clone, args.target_ref, args.version, args.source_root = True, "HEAD", "", ""
    read = _shown(resolve(args)[1], args.source_repo)
    said = read["message"] or (f"Skill Forge took the login out of {clean}: it reads no documentation behind one"
                               if read["status"] == "skipped" else "")
    left = close(argparse.Namespace(tree=read["tree"]))["warnings"] if read["tree"] else []
    warnings = [*filter(None, [said]), *read["warnings"], *left]
    return {"status": read["status"], "source_repo": clean, "warnings": warnings}


def clone(args: argparse.Namespace) -> int:
    """The exit code of `git clone` at an address other than the one git just failed to read. The copy can stand in the
    project, so its origin is the address without a login, and nothing is left to fetch from it."""
    remote = remote_of(args.source_repo)
    if remote is None or not remote.next():
        return 1
    _start_clock(args.timeout)
    to = os.path.abspath(os.path.expanduser(args.to))
    branch = _given(args.branch)
    options = [*([f"--branch={branch}"] if branch else []), *(["--no-checkout"] if args.no_checkout else [])]
    answer = remote.git(tempfile.gettempdir(), "clone", "--quiet", "--depth", "1", *options, "--", remote, to,
                        timeout=args.timeout)
    if _ok(answer):
        answer = _git(to, "config", "remote.origin.url", _addresses().without_login(remote.url, page=False))
    if not _ok(answer):
        print(_err(answer), file=sys.stderr)
    return 0 if _ok(answer) else 1


def _resolve(args: argparse.Namespace) -> tuple[int, dict]:
    out = {
        "status": None, "skip_reason": None, "reason": None, "message": None, "workspace_path": None,
        "clone": None, "source_ref": None, "ref_kind": None, "source_commit": None, "tree": None,
        "tag_resolution": _tag_resolution(),
        "clone_status": None, "clone_skip_reason": None, "clone_created": False, "warnings": [],
    }
    tags_out = out["tag_resolution"]
    _start_clock(args.timeout)
    source_repo = args.source_repo.strip()
    target_ref, version, name = _given(args.target_ref), _given(args.version), _given(args.name)
    source_root = _given(args.source_root)
    ref = None

    def _unavailable_or_late(reason: str, message: str) -> tuple[int, dict]:
        if _late(reason, _OPEN_NETWORK_LATE, _OPEN_LOCAL_LATE, message):
            reason = "timed-out"
            message = (f"Reading {ref or target_ref or version or 'HEAD'} of {source_repo} did not finish "
                       f"within the {args.timeout:g}-second time limit; a first fetch of a large repository "
                       "is slow")
        return _unavailable(out, reason, message)

    parsed = parse_remote(source_repo)
    if parsed is None or not _stays_inside(parsed):
        out.update(status="skipped", skip_reason="not-remote")
        return 0, out
    workspace = clone_path(parsed)
    out["workspace_path"] = str(workspace)
    found = classify(source_repo, source_root or str(workspace))
    out["warnings"].extend(found["warnings"])
    clone, usable = found["clone"], found["usable"]
    if clone is None and not found["warnings"]:
        out["warnings"].append(f"{source_root} is not SKF's clone of {source_repo}; "
                               "the tree is read from the remote and that folder is left alone")
    out["clone"] = clone
    if _resolve_outside_cwd("git") is None:
        return _unavailable(out, "git-unavailable", f"git is not installed; it is needed to read {source_repo}")
    args.remote = remote = _Remote(source_repo, parsed, clone if usable else None)

    kind = sha = remote_ref = None
    if target_ref:
        tags_out["requested"] = target_ref
        wanted = "HEAD" if target_ref.lower() == "head" else target_ref
        wanted = wanted.lower() if re.fullmatch(r"[0-9A-Fa-f]{40}", wanted) else wanted
        state = "ref-not-found"
        if wanted == "HEAD" or SHA40_RE.match(wanted) or _ref_ok(wanted):
            state, kind, sha, remote_ref, error = resolve_ref(remote, wanted)
        if state == "unreachable":
            return _unavailable_or_late("upstream-unreachable", f"Could not reach {source_repo} ({error}), "
                                                                f"so {target_ref} could not be read")
        if state == "ok":
            ref = wanted
            tags_out["status"] = "target-ref"
        else:
            _no_target_ref(out, source_repo, target_ref, version)

    if ref is None and version:
        mode = "implicit" if args.implicit else "explicit"
        tags_out.update(mode=mode, requested=version, reason=None)
        tags, error = list_tags(remote)
        if tags is None:
            return _unavailable_or_late("upstream-unreachable",
                                        f"Could not list the tags of {source_repo} ({error})")
        ref = _pick_tag(out, tags, source_repo, version, name, args)
        if out["status"] == "ambiguous":
            return 0, out
        if ref is not None:
            kind, sha, remote_ref = "tag", tags[ref], f"refs/tags/{ref}"

    if ref is None:
        state, kind, sha, remote_ref, error = resolve_ref(remote, "HEAD")
        if state == "unreachable":
            return _unavailable_or_late("upstream-unreachable",
                                        f"Could not reach {source_repo} ({error}), so HEAD could not be read")
        if state != "ok":
            return _unavailable(out, "ref-not-found", f"{source_repo} has no default branch to read")
        ref = "HEAD"
    out.update(source_ref=ref, ref_kind=kind)

    sweep(out["warnings"])
    tree, record, fetch_error = _make_tree(source_repo, parsed[2], sha, clone, usable, remote, remote_ref,
                                           out["warnings"])
    if tree is None and fetch_error is None:
        return _unavailable(out, "tree-folder-failed",
                            "Could not create a folder for this run's source tree in the SKF "
                            "workspace or the system temp folder")
    if tree is None:
        return _unavailable_or_late("fetch-failed", f"Could not fetch {ref} from {source_repo}: {fetch_error}")
    source_commit, checkout = _check_out(tree)
    if source_commit is None:
        _rmtree(tree.parent)
        return _unavailable_or_late("checkout-failed",
                                    f"Could not check out {ref} of {source_repo}: {_err(checkout)}")
    record["target_commit"] = source_commit
    _write_run_file(tree.parent, RUN_FILE, record)
    out.update(status="ready", tree=str(tree), source_commit=source_commit)

    if args.update_clone:
        if clone is None:
            out.update(clone_status="skipped", clone_skip_reason="not-a-clone")
        else:
            moved = _advance(argparse.Namespace(
                clone=clone, source_repo=source_repo, remote=remote, target=source_commit, expect_commit="",
                target_ref=ref, tree=str(tree), hygiene_helper=args.hygiene_helper, drift_helper="",
                lock_timeout=args.lock_timeout, timeout=args.timeout), verify=False)
            out.update(clone_status=moved["status"], clone_skip_reason=moved["skip_reason"],
                       clone_created=moved["created"])
            out["warnings"].extend(f"clone: {w}" for w in moved["warnings"])
    return 0, out


# --------------------------------------------------------------------------
# ref
# --------------------------------------------------------------------------


def _github_probe():
    """skf-github-probe.py from this folder, whose probes ask GitHub without a clone."""
    path = Path(__file__).resolve().parent / "skf-github-probe.py"
    spec = importlib.util.spec_from_file_location("skf_github_probe", path)
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    return probe


def ref_on_github(args: argparse.Namespace) -> tuple[int, dict]:
    """ref: the ref resolve would read, as GitHub answers for it (see the module docstring)."""
    out = {"status": None, "skip_reason": None, "message": None, "source_ref": None,
           "tag_resolution": _tag_resolution(), "via": None, "warnings": []}
    picked = out["tag_resolution"]
    source_repo = args.source_repo.strip()
    target_ref, version, name = _given(args.target_ref), _given(args.version), _given(args.name)
    probe = _github_probe()
    parsed = probe.parse_repo(source_repo)
    if parsed is None:
        out.update(status="skipped", skip_reason="not-github")
        return 0, out
    probe._start_clock(args.timeout)

    def _not_read(wanted: str, message: str) -> tuple[int, dict]:
        picked.update(status="fallback-head", reason="not-read")
        out["warnings"].append(f"GitHub did not say whether {source_repo} has {wanted}; reading HEAD, the "
                               "default branch")
        out.update(status="unavailable", source_ref="HEAD", message=message)
        return 3, out

    ref = None
    if target_ref:
        picked["requested"] = target_ref
        wanted = "HEAD" if target_ref.lower() == "head" else target_ref
        wanted = wanted.lower() if re.fullmatch(r"[0-9A-Fa-f]{40}", wanted) else wanted
        answer = None
        if wanted == "HEAD":
            there = True
        elif SHA40_RE.match(wanted):
            answer = probe.probe_tree(*parsed, wanted, recursive=False)
            there = answer["status"] == "ok"
        elif _ref_ok_without_git(wanted):
            answer = probe.probe_refs(*parsed, [f"tags/{wanted}", f"heads/{wanted}"], first=True)
            there = bool(answer["found"])
        else:
            there = False
        if there:
            ref = wanted
            picked["status"] = "target-ref"
            out["via"] = answer and answer["via"]
        elif answer is None or answer["status"] == "ok" or answer["cause"] == "ref-not-found":
            _no_target_ref(out, source_repo, target_ref, version)
        else:
            return _not_read(f"the ref {target_ref}", answer["message"])

    if ref is None and version:
        picked.update(mode="implicit" if args.implicit else "explicit", requested=version, reason=None)
        before, _bare, after = _tag_forms(version, name or None, args.implicit)
        forms = list(dict.fromkeys([*before, *after]))
        asked = [f"tags/{form}" for form in forms if _ref_ok_without_git(form)]
        answer = probe.probe_refs(*parsed, asked)
        tags = [tag.removeprefix("tags/") for tag in answer["found"]]
        all_asked = answer["status"] == "ok" and len(asked) == len(forms) and not after
        unlisted = None
        if not (tags and all_asked):
            # A gh that has just hung would take the time git needs.
            hung = [call["result"] for call in answer["probes"] if call["probe"] == "gh"][-1:] == ["timeout"]
            listed = probe.probe_tags(*parsed, [], 0, patient=True, ask_gh=not hung)
            why = "; ".join(dict.fromkeys(call["detail"] for call in listed["probes"]
                                          if call["target"] == "tags" and call["detail"]))
            if listed["status"] == "ok":
                answer, tags = listed, list(dict.fromkeys([*listed["tags"], *tags]))
            elif all_asked:
                unlisted = why
            elif tags:
                out["warnings"].append(f"the tag list of {source_repo} was not read to its end; version {version} was "
                                       f"looked up by name ({', '.join(tags)}), and another tag can match it too")
            else:
                return _not_read(f"a tag of version {version}", listed["message"] if answer["via"] is None else (
                    f"GitHub answered for {source_repo}, but its tag list could not be read ({why})."))
        out["via"] = answer["via"]
        ref = _pick_tag(out, tags, source_repo, version, name, args, unlisted)
        if out["status"] == "ambiguous":
            return 0, out

    out.update(status="found", source_ref=ref or "HEAD")
    return 0, out


# --------------------------------------------------------------------------
# advance
# --------------------------------------------------------------------------


def _run_sibling(helper: str, *args: str) -> tuple[int, str] | None:
    """Run a sibling SKF helper with this interpreter; None when it cannot run."""
    timeout = _cap(SIBLING_TIMEOUT_SEC)
    if timeout is None:
        return None
    try:
        returncode, stdout, _stderr, _killed = _run([sys.executable, helper, *args], timeout)
    except (OSError, ValueError):
        return None
    if returncode is None:
        return None
    return returncode, stdout.decode("utf-8", errors="replace")


def _clear_lock(clone: Path, res: tuple[int, bytes, str] | None, name: str, warnings: list[str]) -> None:
    """Remove the lock file `name` a git call the time limit killed left in clone's .git.

    Only after KILLED: git held that lock while it ran (it fails at once
    when the lock exists), taskkill /F or SIGKILL kept it from removing
    it, and no other git can take it while the file is there. After
    STOPPED, SIGTERM let git remove it itself, so a lock of that name is
    another git's by then.
    """
    if res is None or res[0] != KILLED:
        return
    lock = clone / ".git" / name
    try:
        if stat.S_ISREG(os.lstat(lock).st_mode):
            os.remove(lock)
    except (FileNotFoundError, NotADirectoryError):
        pass
    except OSError as e:
        warnings.append(f"could not remove {lock} ({e}); remove it once no git command runs in {clone}")


def _helper_file(path: str) -> str | None:
    if not path:
        return None
    expanded = os.path.expanduser(path)
    try:
        return expanded if stat.S_ISREG(os.stat(expanded).st_mode) else None
    except OSError:
        return None


def _keep_login(remote: _Remote, clone: str | None, warnings: list[str]) -> None:
    """Let SKF's clone hold the login of the address as given: no file of a project does, and a later run looks for it
    there. Only one that worked in this run, and in the place of another only when the server refuses that one: two
    projects may share the clone. A user alone, which can be a token, takes the place of no password."""
    login = _login(remote.given)
    if not login or remote.refused:
        return
    config = functools.partial(_git, clone, "config", limited=False)
    origin = _out(config("--get", "remote.origin.url")) if clone and _rev(clone, "HEAD", limited=False) else ""
    here = _one_address(origin) == _one_address(remote.given)
    held = _login(origin) if here else ""
    if held and (held == login or not remote.worked or not _refused(
            _git(tempfile.gettempdir(), *_login_options(origin), "ls-remote", "--", origin, "HEAD",
                 timeout=LS_REMOTE_TIMEOUT_SEC, network=True))):
        return
    if here and remote.worked and (":" in login or ":" not in held) and _ok(config("remote.origin.url", remote.given)):
        return
    warnings.append("SKF's clone of the repository did not take the login of its address, which no file of a skill "
                    "holds: when the server asks a later run for a login, that run needs it from git's credential "
                    "helper, or the ssh address as source_repo")


def _clone_new(clone: Path, remote: _Remote, branch: list[str], warnings: list[str]) -> tuple[int, bytes, str] | None:
    """Clone the remote to the missing folder clone, through a folder of this call's own.

    git writes the clone to `.<repo>.skf-clone-*/<repo>` beside clone, and
    that folder is renamed to clone once the clone is complete: no other
    run ever sees a clone half made, and when another run made clone
    meanwhile, only this call's folder is removed. git's result, or (1, b"",
    error line) when a folder could not be made or moved.
    """
    try:
        os.makedirs(clone.parent, exist_ok=True)
        holder = Path(tempfile.mkdtemp(prefix=f".{clone.name}.skf-clone-", dir=clone.parent))
    except OSError as e:
        return 1, b"", f"error: {e}"
    try:
        made = holder / clone.name
        res = remote.git(holder, *CHECKOUT_OPTS, "clone", "--quiet", "--depth", "1", *branch, "--", remote, str(made),
                         timeout=NETWORK_TIMEOUT_SEC)
        if not _ok(res):
            return res
        # On POSIX os.rename replaces an empty folder: never take the place of a clone another run just began.
        if not os.path.lexists(clone):
            try:
                os.rename(made, clone)
                return res
            except OSError as e:
                if not os.path.lexists(clone):
                    return 1, b"", f"error: could not move the new clone to {clone}: {e}"
        return 1, b"", f"error: another run created {clone} while this one cloned it"
    finally:
        if not _rmtree(holder):
            warnings.append(f"could not remove {holder}")


def advance(args: argparse.Namespace) -> dict:
    _start_clock(args.timeout)
    args.remote = None
    out = _advance(args)
    if args.remote is not None:
        tree = args.tree.strip()
        record = _read_record(_locate_run(Path(os.path.expanduser(tree)))[0]) if tree else None
        args.remote.worked |= bool(record and record.get("login_worked"))  # open read the remote with it
        _keep_login(args.remote, os.path.expanduser(args.clone.strip()), out["warnings"])
    return out


def _advance(args: argparse.Namespace, verify: bool = True) -> dict:
    """advance within the time limit already started; verify=False (resolve)
    moves a clone at any commit, since that run owns the move, once its HEAD
    resolves."""
    out = {"status": "skipped", "skip_reason": None, "head_sha": None, "created": False,
           "lock": "not-taken", "hygiene": "skipped", "log_message": "", "warnings": []}
    target = args.target.strip().lower()
    clone = Path(os.path.expanduser(args.clone.strip())) if args.clone.strip() else None

    def finish(status: str, reason: str | None = None) -> dict:
        if _late(reason, _ADVANCE_NETWORK_LATE, _ADVANCE_LOCAL_LATE):
            reason = "timed-out"
        if reason == "timed-out":
            out["warnings"].append(f"the {args.timeout:g}-second time limit ran out before the clone was moved")
        head = _rev(clone, "HEAD", limited=False) if clone is not None and _stat_dir(clone) is True else None
        out.update(status=status, skip_reason=reason, head_sha=head)
        short = head[:7] if head else "no commit"
        if status == "advanced":
            out["log_message"] = f"source_tree_advance: advanced {out.pop('_old', 'none')} -> {short}"
        elif status == "ok":
            out["log_message"] = f"source_tree_advance: ok ({short})"
        else:
            out["log_message"] = f"source_tree_advance: skipped ({reason}) at {short}"
        out.pop("_old", None)
        return out

    if not SHA40_RE.match(target):
        return finish("skipped", "invalid-target")
    parsed = parse_remote(args.source_repo)
    if parsed is None or clone is None or not _stays_inside(parsed):
        return finish("skipped", "not-a-clone")
    state = _stat_dir(clone)
    remote = args.remote = args.remote or _Remote(args.source_repo, parsed, str(clone) if state else None)

    clone_head = None
    if state is False:
        target_ref = (args.target_ref or "").strip()
        branch = []
        if target_ref.lower() not in HEAD_ALIASES and not SHA40_RE.match(target_ref.lower()):
            branch = [f"--branch={target_ref}"]
        res = _clone_new(clone, remote, branch, out["warnings"])
        if not _ok(res):
            out["warnings"].append(_err(res))
            return finish("skipped", "clone-failed")
        out["created"] = True
        clone_head = _rev(clone, "HEAD")
    elif state is None or not _clone_matches(clone, parsed):
        return finish("skipped", "not-a-clone")

    fd = None
    try:
        try:
            # O_BINARY (Windows only; 0 elsewhere) suppresses the text-mode \n -> \r\n
            # translation; the lock file is never written, only locked.
            fd = os.open(clone / LOCK_NAME, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o644)
            deadline = time.monotonic() + (_cap(max(0.0, args.lock_timeout)) or 0.0)
            while True:
                try:
                    _acquire_lock(fd)
                    out["lock"] = "held"
                    break
                except OSError as e:
                    if e.errno != errno.EAGAIN:
                        raise
                    if time.monotonic() >= deadline:
                        out["lock"] = "busy"
                        return finish("skipped", "lock-busy")
                    time.sleep(LOCK_POLL_SEC)
        except OSError as e:
            out["warnings"].append(f"concurrency guard unavailable ({e}); continuing without it")
            out["lock"] = "unavailable"
            if fd is not None:
                os.close(fd)
                fd = None

        head = _rev(clone, "HEAD")
        if head is None and not verify:
            # This run owns the move, but a HEAD that does not resolve may be another run's clone still
            # being written (create-skill clones before it locks): leave that clone to its run.
            return finish("skipped", "head-unverified")

        hygiene = _helper_file(args.hygiene_helper)
        if hygiene:
            ran = _run_sibling(hygiene, "workspace", "--repo", str(clone))
            out["hygiene"] = "ran" if ran is not None and ran[0] == 0 else "failed"

        out["_old"] = head[:7] if head else "none"
        if head == target:
            return finish("ok")
        if verify and out["created"]:
            if head != clone_head:
                return finish("skipped", "head-moved")
        elif verify:
            drift = _helper_file(args.drift_helper)
            if not drift:
                return finish("skipped", "head-unverified")
            ran = _run_sibling(drift, str(clone), "--pinned-commit", args.expect_commit)
            try:
                verdict = json.loads(ran[1]).get("status") if ran is not None else None
            except (ValueError, AttributeError):
                verdict = None
            if verdict == "mismatch":
                return finish("skipped", "head-moved")
            if verdict != "ok":
                return finish("skipped", "head-unverified")

        status = _git(clone, "--no-optional-locks", "status", "--porcelain=v1", "-z", "--untracked-files=no")
        if not _ok(status) or status[1]:
            return finish("skipped", "local-changes")

        # A fetch or checkout cut short in the shared clone could leave a lock
        # file there: start one only with the local reserve still ahead.
        if _expired():
            return finish("skipped", "timed-out")
        if not _ok(_git(clone, "cat-file", "-e", f"{target}^{{commit}}")):
            tree = os.path.expanduser(args.tree.strip()) if args.tree.strip() else ""
            if tree:
                run, named = _locate_run(Path(tree))
                record = _read_record(run) if named is None else None
                tree = record["tree"] if record else tree
            if tree and _stat_dir(tree) is True:
                fetched = _git(clone, "fetch", "--quiet", "--no-tags", "--depth", "1", "--", tree,
                               f"+{target}:{ADVANCE_REF}")
                _clear_lock(clone, fetched, "shallow.lock", out["warnings"])
            if not _ok(_git(clone, "cat-file", "-e", f"{target}^{{commit}}")):
                fetched = remote.git(clone, "fetch", "--quiet", "--no-tags", "--depth", "1", "--", remote,
                                     f"+{target}:{ADVANCE_REF}", timeout=NETWORK_TIMEOUT_SEC)
                _clear_lock(clone, fetched, "shallow.lock", out["warnings"])
            if not _ok(_git(clone, "cat-file", "-e", f"{target}^{{commit}}")):
                _git(clone, "update-ref", "-d", ADVANCE_REF, limited=False)
                return finish("skipped", "target-missing")

        if _expired():
            _git(clone, "update-ref", "-d", ADVANCE_REF, limited=False)
            return finish("skipped", "timed-out")
        checkout = _git(clone, *CHECKOUT_OPTS, "checkout", "--quiet", "--detach", target,
                        timeout=NETWORK_TIMEOUT_SEC)
        _clear_lock(clone, checkout, "index.lock", out["warnings"])
        _git(clone, "update-ref", "-d", ADVANCE_REF, limited=False)
        if checkout is not None and checkout[0] in (STOPPED, KILLED):
            # git moves HEAD last: a checkout stopped after it did so had finished.
            if _rev(clone, "HEAD", limited=False) == target:
                return finish("advanced")
            out["warnings"].append(
                f"the {args.timeout:g}-second time limit stopped the checkout of {target[:12]} part way, so "
                f"{clone} may hold files of both commits; it had no local changes when the checkout began, and "
                f'these commands finish it: git -C "{clone}" fetch --depth 1 origin {target} and then '
                f'git -C "{clone}" checkout --force --detach {target}')
            return finish("skipped", "checkout-interrupted")
        if not _ok(checkout):
            out["warnings"].append(_err(checkout))
            return finish("skipped", "checkout-failed")
        if _rev(clone, "HEAD") != target:
            return finish("skipped", "checkout-failed")
        return finish("advanced")
    finally:
        if fd is not None:
            _release_lock(fd)
            os.close(fd)


# --------------------------------------------------------------------------
# close
# --------------------------------------------------------------------------


def close(args: argparse.Namespace) -> dict:
    out = {"status": "refused", "tree": args.tree, "warnings": []}
    given = Path(os.path.expanduser(args.tree.strip())) if args.tree.strip() else None
    if given is None:
        return out
    run, tree = _locate_run(given)
    if not TREE_NAME_RE.match(run.name):
        return out
    if not os.path.lexists(run):
        out["status"] = "missing"
        return out
    if _is_link_or_junction(run):
        return out
    try:
        st = os.lstat(run)
    except OSError:
        return out
    if not stat.S_ISDIR(st.st_mode) or (os.name != "nt" and st.st_uid != os.getuid()):
        return out
    record = _read_record(run)
    if record is None or (tree is not None and not _same_path(record["tree"], tree)):
        return out
    if _rmtree(run):
        out["status"] = "removed"
    else:
        out["status"] = "left"
        out["warnings"].append(f"could not remove {run}; a later run removes it once it is "
                               f"{STALE_TREE_DAYS} days old")
    return out


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="skf-source-tree",
        description="Read a remote skill's source at one commit, in a private tree.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_open = sub.add_parser("open", help="prepare this run's private source tree")
    p_open.add_argument("--source-repo", help="metadata.json source_repo")
    p_open.add_argument("--source-root", default="", help="metadata.json source_root")
    p_open.add_argument("--metadata", default="",
                        help="the skill's metadata.json, in place of --source-repo, --source-ref and --pinned-commit")
    p_open.add_argument("--source-ref", default="", help="metadata.json source_ref")
    p_open.add_argument("--pinned-commit", default="", help="metadata.json source_commit")
    p_open.add_argument("--target-ref", default="", help="tag, branch, HEAD or commit to read instead")
    p_open.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_SEC,
                        help="seconds open may take (default 100)")

    p_resolve = sub.add_parser("resolve",
                               help="pick the ref a new run reads and prepare its private source tree")
    p_resolve.add_argument("--source-repo", help="the remote repository (URL or owner/repo)")
    p_resolve.add_argument("--source-root", default="",
                           help="SKF's clone of it, when not at the workspace path (metadata.json source_root)")
    recorded = p_resolve.add_mutually_exclusive_group()
    recorded.add_argument("--brief", default="",
                          help="the skill brief, in place of --source-repo, --target-ref, --version, --name and "
                               "--implicit")
    recorded.add_argument("--metadata", default="", help="the skill's metadata.json, in place of --source-repo")
    p_resolve.add_argument("--target-ref", default="", help="tag, branch, HEAD or commit to read")
    p_resolve.add_argument("--version", default="", help="version to find among the tags")
    p_resolve.add_argument("--name", default="", help="skill name, for the monorepo tag forms")
    p_resolve.add_argument("--implicit", action="store_true",
                           help="--version is only a hint: try the version and v<version> alone")
    p_resolve.add_argument("--update-clone", action="store_true",
                           help="also move SKF's clone to the commit read (clone it when missing)")
    p_resolve.add_argument("--keep-login", action="store_true",
                           help="let SKF's clone keep the login of the address, and print the address without it")
    p_resolve.add_argument("--hygiene-helper", default="", help="path of skf-ccc-git-hygiene.py")
    p_resolve.add_argument("--lock-timeout", type=float, default=LOCK_WAIT_SEC,
                           help="seconds to wait for the workspace lock")
    p_resolve.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_SEC,
                           help="seconds resolve may take (default 100)")

    p_ref = sub.add_parser("ref", help="find the ref resolve would read through GitHub, without git")
    p_ref.add_argument("--source-repo", help="the github.com repository (URL or owner/repo)")
    p_ref.add_argument("--brief", default="",
                       help="the skill brief, in place of --source-repo, --target-ref, --version, --name and --implicit")
    p_ref.add_argument("--target-ref", default="", help="tag, branch, HEAD or commit to look for")
    p_ref.add_argument("--version", default="", help="version to find among the tags")
    p_ref.add_argument("--name", default="", help="skill name, for the monorepo tag forms")
    p_ref.add_argument("--implicit", action="store_true",
                       help="--version is only a hint: try the version and v<version> alone")
    p_ref.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_SEC,
                       help="seconds ref may take (default 100)")

    p_advance = sub.add_parser("advance", help="move the workspace clone to the recorded commit")
    p_advance.add_argument("--clone", required=True, help="the workspace clone open reported")
    p_advance.add_argument("--source-repo", help="metadata.json source_repo")
    p_advance.add_argument("--target", required=True, help="the 40-hex commit the update recorded")
    p_advance.add_argument("--metadata", default="",
                           help="the metadata.json the update started from, in place of --source-repo and "
                                "--expect-commit")
    p_advance.add_argument("--expect-commit", default="", help="the skill's previous source_commit")
    p_advance.add_argument("--target-ref", default="", help="the ref the update read")
    p_advance.add_argument("--tree", default="",
                           help="this run's tree (or its run folder), the first place to take the commit from")
    p_advance.add_argument("--hygiene-helper", default="", help="path of skf-ccc-git-hygiene.py")
    p_advance.add_argument("--drift-helper", default="", help="path of skf-check-workspace-drift.py")
    p_advance.add_argument("--lock-timeout", type=float, default=LOCK_WAIT_SEC,
                           help="seconds to wait for the workspace lock")
    p_advance.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_SEC,
                           help="seconds advance may take (default 100)")

    p_close = sub.add_parser("close", help="remove this run's private source tree")
    p_close.add_argument("--tree", required=True, help="the tree open reported, or its run folder")

    p_clone = sub.add_parser("clone", help="git clone with another login than the address has, once that one failed")
    p_clone.add_argument("--repo-url", required=True, dest="source_repo", help="the address git clone was given")
    p_clone.add_argument("--to", required=True, help="the folder to make")
    p_clone.add_argument("--timeout", type=float, default=540, help="seconds clone may take (default 540)")
    p_clone.add_argument("--branch", default="", help="the tag or branch to copy; empty for the default branch")
    p_clone.add_argument("--no-checkout", action="store_true",
                         help="write none of the repository's files, as `git clone --no-checkout`")

    p_classify = sub.add_parser("classify",
                                help="say whether the source is a remote repository, and SKF's clone of it, "
                                     "with no network call")
    p_classify.add_argument("--source-repo", help="metadata.json source_repo")
    p_classify.add_argument("--metadata", default="", help="the skill's metadata.json, in place of --source-repo")
    p_classify.add_argument("--source-root", default="", help="metadata.json source_root, or the folder to read")
    return parser


def classify_source(args: argparse.Namespace) -> dict:
    """classify: open's verdict on --source-repo and --source-root, with no network call."""
    source_repo = args.source_repo.strip()
    found = classify(source_repo, args.source_root)
    return {"remote": found["skip_reason"] != "not-remote", "skip_reason": found["skip_reason"],
            "clone": found["clone"], "usable": found["usable"], "warnings": found["warnings"]}


def _text(value) -> str:
    return value if isinstance(value, str) else ""


def _parse_brief(raw: bytes):
    """The skill brief in `raw`, read by skf-resolve-authoritative-files.py's parse_brief_yaml (beside this file)."""
    path = Path(__file__).resolve().parent / "skf-resolve-authoritative-files.py"
    spec = importlib.util.spec_from_file_location("skf_resolve_authoritative_files", path)
    resolver = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(resolver)
    try:
        return resolver.parse_brief_yaml(raw.decode("utf-8-sig"))
    except resolver.yaml.YAMLError as exc:
        raise ValueError(f"it is not valid YAML: {exc}") from exc


def _read_recorded(args: argparse.Namespace) -> None:
    """Fill the arguments --metadata or --brief stands for (see the module docstring). Raises ValueError."""
    if args.cmd == "close":
        return
    brief = getattr(args, "brief", "")
    path = getattr(args, "metadata", "") or brief
    if not path:
        args.source_repo = args.source_repo or ""
        return
    try:
        raw = Path(path).read_bytes()
        data = _parse_brief(raw) if brief else json.loads(raw)
    except (OSError, ValueError, RecursionError) as exc:
        raise ValueError(f"cannot read {Path(path).as_posix()}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{Path(path).as_posix()} holds no object of fields")
    if args.source_repo is None:
        args.source_repo = _text(data.get("source_repo"))
    if args.cmd == "open":
        args.source_ref, args.pinned_commit = _text(data.get("source_ref")), _text(data.get("source_commit"))
    elif args.cmd == "advance":
        args.expect_commit = _text(data.get("source_commit"))
    elif brief and not (args.target_ref or args.version):
        args.target_ref, args.version = _text(data.get("target_ref")), _text(data.get("target_version"))
        if args.version:
            args.name = _text(data.get("name"))
        else:
            args.version, args.implicit = _text(data.get("version")), True


# What git prints, in the C locale, for a repository that asks for a login git does not have or no longer may use.
_ASKS_LOGIN_RE = re.compile(r"could not read (?:Username|Password)|Authentication failed")
# And for one that this account may not see, or that is not there: a host does not say which. The last three are ssh's,
# to which an `insteadOf` of the user can send an https address.
_NOT_SEEN_RE = re.compile(r"repository '.*' not found|returned error: 40[34]\b|Permission denied \(|"
                          r"Repository not found\.|Could not read from remote repository")
LOGIN_REMEDY = (". {why} Skill Forge takes the login out of the files of your project, so let git have it, from a "
                "credential helper (on github.com, `gh auth setup-git`) or through the ssh address as source_repo, "
                "until `git ls-remote {address}` works in a terminal without asking")


def login_remedy(message: str, source_repo: str) -> str:
    """What to add to a message that says git could not read source_repo: how to give git the login the server asks for,
    or ""."""
    parsed = parse_remote(source_repo)
    if parsed is None or not _ASKS_LOGIN_RE.search(message):
        return ""
    url = _url(source_repo, parsed)
    why = ("The server did not take the login in the address: it is wrong, no longer valid, or a name without its "
           "password." if _login(url) else
           "The server asks for a login: the repository is private, or there is none at this address.")
    return LOGIN_REMEDY.format(why=why, address=_addresses().without_login(url, page=False))


def _shown(out: dict, source_repo: str) -> dict:
    """`out` as it is printed: no message holds a login, and one about a login git lacks says how to give it one."""
    rules = _addresses()
    known = (source_repo, rules.without_login(source_repo, page=False))
    if out.get("message"):
        out["message"] = rules.in_message(out["message"], known)
        if out["message"].startswith("Could not"):  # in any other message git's error is a detail beside an answer
            out["message"] += login_remedy(out["message"], source_repo)
    if out.get("warnings"):
        out["warnings"] = [rules.in_message(text, known) for text in out["warnings"]]
    return out


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.cmd in ("resolve", "ref", "advance") and args.source_repo is None and not (
            getattr(args, "metadata", "") or getattr(args, "brief", "")):
        parser.error(f"{args.cmd} needs --source-repo, or the file that records it")
    try:
        _read_recorded(args)
        if args.cmd == "clone":
            return clone(args)
        if args.cmd == "open":
            code, out = open_tree(args)
        elif args.cmd == "resolve":
            code, out = (0, keep_login(args)) if args.keep_login else resolve(args)
        elif args.cmd == "ref":
            code, out = ref_on_github(args)
        elif args.cmd == "advance":
            code, out = 0, advance(args)
        elif args.cmd == "classify":
            code, out = 0, classify_source(args)
        else:
            code, out = 0, close(args)
        out = _shown(out, getattr(args, "source_repo", "") or "")
    except Exception as e:  # noqa: BLE001 - one JSON error line, never a traceback
        print(json.dumps({"status": "error", "message": f"{type(e).__name__}: {e}"}), file=sys.stderr)
        return 1
    print(json.dumps(out))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
