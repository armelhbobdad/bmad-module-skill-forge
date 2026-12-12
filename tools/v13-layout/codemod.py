#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# ///
"""codemod: move SKF from the 12.x layout (src/) to the 13.0.0 layout (skills/).

Stage 3 of the v13 migration runs it once, with --apply, from the repository
root. It is idempotent: a second --apply changes nothing. Without --apply it
is a dry run: it reads the tree, changes nothing and prints the same summary.

What one run does, in order (map.toml and tests_map.toml hold the data):

  moves      `git mv` every tracked file under src/ by the [[repo]] rules
             (src/skf-* -> skills/skf-*, src/skf-setup -> skills/skf-init-forge,
             src/shared/scripts/* -> skills/bmod-skf/scripts/, the rest of
             src/shared, src/knowledge and src/forger under that scripts/
             folder, module.yaml, module-help.csv and README.md to skills/),
             and the tests scan_scripts needs to tests/<skill>/test_<stem>.py
             by tests_map.toml. Outside a git work tree it renames the files.
  probes     collapses each `<stem>ProbeOrder:` list in a skill Markdown
             file's frontmatter to `<stem>Helper: '<module-root>/<path>'`,
             and renames every other `<stem>ProbeOrder` token in Markdown to
             `<stem>Helper` (the stem, which preflight's helpers map keys on,
             is kept).
  dev pairs  in skill Markdown, drops the dev-checkout half of an installed
             path paired with its src/ twin (`A`, else `B`; `A` or `B`;
             (`A` when installed, `B` during development); ...).
  paths      rewrites repository paths (src/... -> skills/...), installed
             paths (_bmad/skf/shared/scripts/... -> the module root) and the
             moved tests' paths in text, and the same paths written as Python
             path chains ("src" / "shared" / "scripts").
  python     the module scripts' data lookups one folder up
             (parent.parent / "data" -> parent / "shared" / "data"), the
             per-skill scripts' shared-helper folder ([per_skill_shared]), and
             the moved tests' repository-root anchor (parent.parent ->
             parents[2]).
  rename     skf-setup -> skf-init-forge where (?<![\\w-])skf-setup(?![\\w-])
             matches, which leaves the envelope identifiers alone.
  backticks  in skill Markdown, a whitespace-free backticked path under
             _bmad/skf/ or skills/ loses its backticks (scan_paths reads it as
             a reach into another skill), except a path inside the skill
             itself, which becomes skill-root relative.
  literals   the exact [[literal]] replacements.

Every text rewrite is limited to the [scope] globs; old tokens left anywhere
are reported as residue, split into in-scope (a codemod gap) and
out-of-scope (a stage 3 hand edit).

Usage:
  uv run tools/v13-layout/codemod.py [--root DIR] [--dry-run | --apply]
      [--module-root TEXT] [--map FILE] [--tests-map FILE] [--details]

Output: one JSON object on stdout (the summary). Exit 0 on success, 1 when
the plan is inconsistent (an unmapped src/ file, two sources for one
destination, a destination that already exists), 2 on a usage error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tomllib
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
SKIP_WALK = {".git", "node_modules", "_bmad", ".claude", "__pycache__", ".venv"}
# A character that continues a path segment.
SEG = r"[\w.-]"
# The text before a repository path that marks it as one of this repository's paths
# when a `/` sits right before `src`: {project-root}/, ./, a GitHub blob/tree URL.
REPO_ANCHOR_RE = re.compile(
    r"(?:\{project-root\}|\{\{project-root\}\}|\\\{project-root\\\}|(?<![.\w])\.|(?:blob|tree|raw|edit)/[\w.-]+|\$\{?\w+\}?|\$\{\{\s*[\w.]+\s*\}\})/\Z"
)
FRONTMATTER_RE = re.compile(r"\A---\r?\n(.*?\r?\n)---\r?\n", re.DOTALL)
PROBE_KEY_RE = re.compile(r"^(?P<stem>[A-Za-z][A-Za-z0-9]*)ProbeOrder:[ \t]*(?P<inline>.*)$")
PROBE_ITEM_RE = re.compile(r"^[ \t]+-[ \t]+(?P<q>['\"]?)(?P<path>.*?)(?P=q)[ \t]*(?:#.*)?$")
PROBE_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9])(?P<stem>[A-Za-z*<][A-Za-z0-9>]*)ProbeOrder\b")
BACKTICK_RE = re.compile(r"`([^`\s]+)`")
FENCE_RE = re.compile(r"^[ \t]*(```|~~~).*?^[ \t]*\1[ \t]*$", re.MULTILINE | re.DOTALL)
SENTINEL = "\x00F{}\x00"
# A Python string literal that can be a path segment, and the runs of them a path chain continues with.
LIT_RE = re.compile(r"'[\w.-]+'|" r'"[\w.-]+"')
CHAIN_RUNS = {
    "/": re.compile(r"""(?:\s*/\s*(?:'[\w.-]+'|"[\w.-]+"))*"""),
    ",": re.compile(r"""(?:,\s*(?:'[\w.-]+'|"[\w.-]+"))*"""),
}
CHAIN_JOINTS = {"/": re.compile(r"\s*/\s*"), ",": re.compile(r",\s*")}
SENTINEL_RE = re.compile("\x00F(\\d+)\x00")


# ---------------------------------------------------------------- configuration


class Config:
    def __init__(self, map_path: Path, tests_map_path: Path, module_root: str | None):
        data = tomllib.loads(map_path.read_text(encoding="utf-8"))
        tests = tomllib.loads(tests_map_path.read_text(encoding="utf-8"))
        layout = data["layout"]
        self.record = layout["record"]
        self.module_scripts = layout["module_scripts"]
        self.install_root = layout["install_root"]
        self.old_repo_root = layout["old_repo_root"]
        self.old_install_root = layout["old_install_root"]
        self.module_root = (module_root or layout["module_root"]).rstrip("/")
        self.repo_rules = sorted(
            ((r["old"], r["new"]) for r in data["repo"]),
            key=lambda r: (-len(r[0].replace("*", "")), "*" in r[0]),
        )
        self.install_rules = sorted(
            ((r["old"], r["new"]) for r in data["install"]), key=lambda r: -len(r[0])
        )
        self.include = data["scope"]["include"]
        self.exclude = data["scope"]["exclude"]
        self.history = data["scope"].get("history", [])
        self.probe_keep = data.get("probes", {}).get("keep_in", [])
        self.frozen = [
            (re.compile(f["pattern"]), f.get("files"), f.get("needles", []))
            for f in data.get("frozen", [])
        ]
        rename = data["rename"]
        self.rename_from, self.rename_to = rename["from"], rename["to"]
        self.rename_re = re.compile(rename["pattern"])
        self.literals = data.get("literal", [])
        self.per_skill_mode = data.get("per_skill_shared", {}).get("mode", "sibling-record")
        self.test_convention = tests["convention"]["source"]
        self.test_overrides = dict(tests.get("overrides", {}))
        self.test_extra = dict(tests.get("extra", {}))

    def in_scope(self, path: str) -> bool:
        return any(glob_match(path, g) for g in self.include) and not any(
            glob_match(path, g) for g in self.exclude
        )


def glob_match(path: str, pattern: str) -> bool:
    """`**` crosses folders, `*` does not."""
    regex = re.escape(pattern).replace(r"\*\*", "\x01").replace(r"\*", "[^/]*").replace("\x01", ".*")
    return re.fullmatch(regex, path) is not None


# ---------------------------------------------------------------- the tree


def git_toplevel(root: Path) -> bool:
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return False
    return Path(out).resolve() == root.resolve()


def list_files(root: Path, use_git: bool) -> list[str]:
    if use_git:
        out = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z"], capture_output=True, check=True
        ).stdout.decode("utf-8")
        return sorted(p for p in out.split("\0") if p and (root / p).is_file() and not (root / p).is_symlink())
    files = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_WALK and not (Path(dirpath) / d).is_symlink()]
        for name in filenames:
            path = Path(dirpath) / name
            if not path.is_symlink():
                files.append(path.relative_to(root).as_posix())
    return sorted(files)


def read_text(path: Path) -> str | None:
    data = path.read_bytes()
    if b"\0" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


# ---------------------------------------------------------------- path mapping


def rule_regex(old: str) -> str:
    """A [[repo]] rule's `old` as a regex body (no anchors)."""
    return "/".join(
        re.escape(seg).replace(r"\*", f"(?P<star>{SEG}*)") if "*" in seg else re.escape(seg)
        for seg in old.split("/")
    )


def map_repo_path(cfg: Config, path: str) -> str | None:
    """A repository path's new form, or None when no rule names it."""
    for old, new in cfg.repo_rules:
        m = re.match(rule_regex(old) + r"(?=/|\Z)", path)
        if m:
            target = new.replace("*", m.groupdict().get("star") or "")
            return target + path[m.end():]
    return None


def map_install_rel(cfg: Config, rel: str) -> str | None:
    """A path relative to the old install root -> relative to the new module root.

    The result keeps the path's tail as written: '' is the root itself, '/' the root with its slash,
    '/x.py' a file at the root, 'shared/a.md' a file below it."""
    for old, new in cfg.install_rules:
        if rel == old or rel.startswith(old + "/"):
            return new + rel[len(old):]
    return None


def under(base: str, rel: str) -> str:
    """`base` joined with a map_install_rel() result."""
    if not rel or rel.startswith("/"):
        return base + rel
    return f"{base}/{rel}"


def test_name(stem: str) -> str:
    return f"test_{stem.replace('-', '_')}.py"


def plan_moves(cfg: Config, files: list[str]) -> tuple[dict[str, str], dict, list[str]]:
    """old path -> new path for every file that moves, the tests report, and errors."""
    moves: dict[str, str] = {}
    errors: list[str] = []
    prefix = cfg.old_repo_root + "/"
    for path in files:
        if path.startswith(prefix):
            new = map_repo_path(cfg, path)
            if new is None:
                errors.append(f"no [[repo]] rule moves {path}")
            else:
                moves[path] = new
    after = {moves.get(p, p) for p in files}
    # The scripts scan_scripts lints, by their post-move path.
    scripts = sorted(
        p for p in after
        if re.fullmatch(r"skills/[^/]+/scripts/[^/]+\.py", p)
    )
    claimed: dict[str, str] = {}
    report = {"moved": [], "already_moved": [], "missing": [], "stale_overrides": []}
    for script in scripts:
        skill, _, name = script.split("/")[1:4]
        stem = name[:-3]
        key = f"{skill}/{stem}"
        target = f"tests/{skill}/{test_name(stem)}"
        source = cfg.test_overrides.get(key) or cfg.test_convention.format(name=stem.removeprefix("skf-"))
        if target in after:
            report["already_moved"].append(target)
            continue
        if source not in after:
            report["missing"].append({"script": script, "expected": source, "target": target})
            continue
        if source in claimed:
            errors.append(f"{source} is claimed by {claimed[source]} and {script}: add an override")
            continue
        claimed[source] = script
        moves[source] = target
        report["moved"].append({"from": source, "to": target})
    for key in cfg.test_overrides:
        skill, stem = key.split("/", 1)
        if not any(s.startswith(f"skills/{skill}/scripts/{stem}.py") for s in scripts):
            report["stale_overrides"].append(key)
    for source, target in cfg.test_extra.items():
        if source in after and target not in after:
            moves[source] = target
        elif source in after and target in after:
            errors.append(f"both {source} and {target} exist")
    targets = Counter(moves.values())
    for target, n in targets.items():
        if n > 1:
            errors.append(f"{n} files move to {target}")
        if target in files and target not in moves:
            errors.append(f"{target} already exists")
    return moves, report, errors


# ---------------------------------------------------------------- the transformer


class Transformer:
    def __init__(self, cfg: Config, moves: dict[str, str], tree: set[str]):
        self.cfg = cfg
        self.counts: Counter = Counter()
        self.unresolved_probes: list[dict] = []
        self.literal_status: dict[str, str] = {}
        # Old test path -> new test path, for the text that names a moved test.
        self.test_moves = {
            old: new for old, new in moves.items() if not old.startswith(cfg.old_repo_root + "/")
        }
        # Tests already moved by an earlier run are known by their new path only.
        self.moved_tests = set(self.test_moves.values()) | {
            p for p in tree if re.fullmatch(r"tests/[^/]+/test_[^/]+\.py", p)
        }
        # The children of the old src/shared/ that are not scripts/: a module script's data lookups.
        shared_old = f"{cfg.old_repo_root}/shared/"
        shared_new = f"{cfg.module_scripts}/shared/"
        names = set()
        for p in tree:
            if p.startswith(shared_old) and not p.startswith(shared_old + "scripts/"):
                names.add(p[len(shared_old):].split("/")[0])
            if p.startswith(shared_new):
                names.add(p[len(shared_new):].split("/")[0])
        self.shared_children = sorted(names)
        self.skill_names = sorted(
            {p.split("/")[1] for p in tree if p.startswith("skills/") and p.count("/") >= 2}
            | {moves[p].split("/")[1] for p in moves if moves[p].startswith("skills/") and moves[p].count("/") >= 2}
        )
        self._build_regexes()

    # ------------------------------------------------------------ regexes

    def _build_regexes(self) -> None:
        cfg = self.cfg
        alts = "|".join(f"(?:{rule_regex(old)})" for old, _ in cfg.repo_rules)
        self.repo_re = re.compile(rf"(?<![\w.-])(?:{alts})(?=/|[^\w.-]|\Z)")
        self.dev_root_re = re.compile(
            rf"\{{project-root\}}/{re.escape(cfg.old_repo_root)}/(?=[\s`'\")\]]|\Z|\.\.\.)"
        )
        inst = "|".join(re.escape(old) for old, _ in cfg.install_rules)
        root = re.escape(cfg.old_install_root)
        self.install_re = re.compile(
            rf"(?<![\w.-])(?P<pr>\{{project-root\}}/)?{root}/(?:(?P<rel>(?:{inst})(?=/|[^\w.-]|\Z)[^\s`'\"()<>\[\],;|]*)|(?=[\s`'\")\]]|\Z))"
        )
        self.install_other_re = re.compile(rf"(?<![\w.-])(?:\{{project-root\}}/)?{root}/[\w.-]+")
        tests = "|".join(re.escape(old) for old in sorted(self.test_moves, key=len, reverse=True))
        self.test_re = re.compile(rf"(?<![\w.-])(?:{tests})(?![\w.-])") if tests else None

    # ------------------------------------------------------------ frozen spans

    def freeze(self, path: str, text: str) -> tuple[str, list[str]]:
        kept: list[str] = []

        def hold(m: re.Match) -> str:
            kept.append(m.group(0))
            return SENTINEL.format(len(kept) - 1)

        for regex, files, needles in self.cfg.frozen:
            if files and not any(glob_match(path, g) for g in files):
                continue
            if needles and not any(n in text for n in needles):
                continue
            text = regex.sub(hold, text)
        return text, kept

    @staticmethod
    def thaw(text: str, kept: list[str]) -> str:
        while SENTINEL_RE.search(text):
            text = SENTINEL_RE.sub(lambda m: kept[int(m.group(1))], text)
        return text

    # ------------------------------------------------------------ entry point

    def transform(self, path: str, text: str) -> str:
        cfg = self.cfg
        if not cfg.in_scope(path):
            return self.literals(path, text)
        text, kept = self.freeze(path, text)
        skill_md = path.startswith("skills/") and path.endswith(".md")
        if skill_md:
            text = self.collapse_probes(path, text)
            text = self.collapse_dev_pairs(text)
        if path.endswith(".py"):
            text = self.python(path, text)
        text = self.repo_paths(path, text)
        text = self.install_paths(path, text)
        text = self.test_paths(text)
        if path not in cfg.probe_keep:
            text = self.probe_tokens(text)
        text = self.rename(text)
        if skill_md or (path.startswith("skills/") and path.endswith("customize.toml")):
            text = self.backticks(path, text)
        text = self.thaw(text, kept)
        return self.literals(path, text)

    # ------------------------------------------------------------ probes

    def module_path(self, old_rel: str) -> str | None:
        """An old module-relative path (as under _bmad/skf/ or src/) in the --module-root form."""
        new = map_install_rel(self.cfg, old_rel)
        return None if new is None else under(self.cfg.module_root, new)

    def collapse_probes(self, path: str, text: str) -> str:
        m = FRONTMATTER_RE.match(text)
        if not m or "ProbeOrder:" not in m.group(1):
            return text
        lines = m.group(1).split("\n")
        out: list[str] = []
        i = 0
        while i < len(lines):
            key = PROBE_KEY_RE.match(lines[i])
            if not key:
                out.append(lines[i])
                i += 1
                continue
            items = []
            j = i + 1
            while j < len(lines) and PROBE_ITEM_RE.match(lines[j]):
                items.append(PROBE_ITEM_RE.match(lines[j]).group("path"))
                j += 1
            first = items[0] if items else key.group("inline").strip().strip("'\"")
            target = None
            for prefix in (f"{{project-root}}/{self.cfg.old_install_root}/", f"{self.cfg.old_install_root}/"):
                if first.startswith(prefix):
                    target = self.module_path(first[len(prefix):])
            if target is None:
                self.unresolved_probes.append({"path": path, "key": key.group("stem") + "ProbeOrder", "first": first})
                out.extend(lines[i:j])
                i = j
                continue
            out.append(f"{key.group('stem')}Helper: '{target}'")
            self.counts["probes_collapsed"] += 1
            self.counts["probe_entries_removed"] += max(len(items), 1)
            i = j
        return text[: m.start(1)] + "\n".join(out) + text[m.end(1):]

    def probe_tokens(self, text: str) -> str:
        if "ProbeOrder" not in text:
            return text

        def sub(m: re.Match) -> str:
            self.counts["probe_tokens_renamed"] += 1
            return m.group("stem") + "Helper"

        return PROBE_TOKEN_RE.sub(sub, text)

    # ------------------------------------------------------------ dev pairs

    _INST = r"(?P<it>`?)(?P<inst>(?:\{project-root\}/)?_bmad/skf/(?P<irel>[^`\s]*))(?P=it)"
    _DEV = r"(?P<dt>`?)(?P<dev>(?:\{project-root\}/)?src/(?P<drel>[^`\s]*))(?P=dt)"
    _MID = (
        r"(?P<mid>,\s+else\s+|\s+or\s+|\s+and\s+|\s+then\s+|;\s+|\s+\((?!installed\))|"
        r"\s+(?:when\s+)?installed,\s+|\s+in\s+installed\s+mode;\s+|\s+\(installed\)\s+and\s+)"
    )
    _NL = r"(?:\s*\n#)?\s+"
    _TAIL = (
        rf"(?P<tail>{_NL}during{_NL}development|{_NL}in\s+dev(?:elopment)?\b|{_NL}in\s+a{_NL}dev(?:elopment)?{_NL}checkout"
        rf"|{_NL}\(development\s+tree\)|{_NL}\(dev\))?"
    )
    # After a choice (`A`, else `B`), the note that the first existing one wins goes too.
    _AFTER = r"(?P<after>\s+\(the\s+first\s+that\s+exists\)|,\s+the\s+first\s+that\s+exists\b)?"
    PAIR_RE = re.compile(_INST + _MID + _DEV + _TAIL + _AFTER)

    def collapse_dev_pairs(self, text: str) -> str:
        def sub(m: re.Match) -> str:
            irel, drel = m.group("irel").rstrip("/."), m.group("drel").rstrip("/.")
            if irel != drel:
                return m.group(0)
            opened = m.group("mid").strip() == "("
            end = m.end()
            if opened:
                if not text.startswith(")", end):
                    return m.group(0)
            self.counts["dev_pairs_collapsed"] += 1
            return m.group("it") + m.group("inst") + m.group("it") + ("\x02" if opened else "")

        text = self.PAIR_RE.sub(sub, text)
        # A pair inside its own parentheses, `A` (`B` in a dev checkout), takes its closing parenthesis along.
        return text.replace("\x02)", "")

    # ------------------------------------------------------------ path tokens

    def repo_paths(self, path: str, text: str) -> str:
        if self.cfg.old_repo_root + "/" not in text:
            return text
        # The dev checkout's root itself, `{project-root}/src/`, is skills/ now.
        text, n = self.dev_root_re.subn("{project-root}/skills/", text)
        self.counts["repo_paths"] += n

        def sub(m: re.Match) -> str:
            start = m.start()
            if start and text[start - 1] == "/" and not REPO_ANCHOR_RE.search(text[max(0, start - 60):start]):
                return m.group(0)
            new = map_repo_path(self.cfg, m.group(0))
            if new is None:
                return m.group(0)
            self.counts["repo_paths"] += 1
            return new

        return self.repo_re.sub(sub, text)

    def install_paths(self, path: str, text: str) -> str:
        cfg = self.cfg
        if cfg.old_install_root + "/" not in text:
            return text
        shipped = path.startswith("skills/")

        def sub(m: re.Match) -> str:
            rel = m.group("rel")
            pr = m.group("pr") or ""
            if rel is None:
                # The old module root itself: in shipped text it is the module root.
                if not shipped:
                    return m.group(0)
                self.counts["install_paths"] += 1
                return (cfg.module_root if pr else cfg.install_root) + "/"
            new = map_install_rel(cfg, rel)
            if new is None:
                return m.group(0)
            self.counts["install_paths"] += 1
            if shipped and pr:
                return under(cfg.module_root, new)
            return pr + under(cfg.install_root, new)

        return self.install_re.sub(sub, text)

    def test_paths(self, text: str) -> str:
        if not self.test_re or "test/" not in text:
            return text

        def sub(m: re.Match) -> str:
            self.counts["test_paths"] += 1
            return self.test_moves[m.group(0)]

        return self.test_re.sub(sub, text)

    # ------------------------------------------------------------ rename

    def rename(self, text: str) -> str:
        if self.cfg.rename_from not in text:
            return text
        text, n = self.cfg.rename_re.subn(self.cfg.rename_to, text)
        if n:
            self.counts["skf_setup_renamed"] += n
        return text

    # ------------------------------------------------------------ backticks

    def backticks(self, path: str, text: str) -> str:
        cfg = self.cfg
        if "`" not in text:
            return text
        skill = path.split("/")[1]
        root_prefixes = (cfg.module_root + "/", "{project-root}/" + cfg.install_root + "/", cfg.install_root + "/")
        fences = [(m.start(), m.end()) for m in FENCE_RE.finditer(text)]

        def in_fence(pos: int) -> bool:
            return any(a <= pos < b for a, b in fences)

        def sub(m: re.Match) -> str:
            raw = m.group(1)
            if in_fence(m.start()) or "/" not in raw:
                return m.group(0)
            bare = raw.removeprefix("{project-root}/")
            if bare.startswith(f"skills/{skill}/") and skill != "bmod-skf":
                rest = bare[len(f"skills/{skill}/"):]
                if rest:
                    self.counts["backticks_skill_relative"] += 1
                    return f"`{rest}`"
            if bare.startswith(cfg.module_scripts + "/") or bare == cfg.module_scripts:
                rest = bare[len(cfg.module_scripts):].lstrip("/")
                self.counts["backticks_unquoted"] += 1
                return f"{cfg.module_root}/{rest}" if rest else cfg.module_root
            if (
                re.match(rf"(?:\{{project-root\}}/)?{re.escape(cfg.old_install_root)}/", raw)
                or raw.startswith(root_prefixes)
                or bare.startswith("skills/")
            ):
                self.counts["backticks_unquoted"] += 1
                return raw
            return m.group(0)

        return BACKTICK_RE.sub(sub, text)

    # ------------------------------------------------------------ python

    def python(self, path: str, text: str) -> str:
        text = self.python_install_chains(text)
        text = self.python_repo_chains(path, text)
        text = self.python_test_chains(text)
        if path.startswith(self.cfg.module_scripts + "/") and path.count("/") == 3:
            text = self.python_data_lookups(text)
        if re.fullmatch(r"skills/skf-[^/]+/scripts/[^/]+\.py", path):
            text = self.python_per_skill(text)
        if path in self.moved_tests:
            text = self.python_moved_test(path, text)
        if path.startswith("test/") and path.count("/") == 1:
            text = self.python_conftest_ref(text)
        return text

    def _chains(self, text: str, firsts: list[str], accept, mapper) -> str:
        """Rewrite the runs of string literals, `"a" / "b" / ...` or `"a", "b", ...`, whose first literal is
        one of `firsts`. `accept(start, sep)` says whether the run at `start` (its opening quote) is a path
        to rewrite; `mapper(segments)` gives the new segments, or None to keep the run."""
        alts = "|".join(f"'{re.escape(f)}'|\"{re.escape(f)}\"" for f in firsts)
        out: list[str] = []
        pos = 0
        for m in re.finditer(alts, text):
            if m.start() < pos:
                continue
            best = None
            for sep, more in CHAIN_RUNS.items():
                run = more.match(text, m.end())
                if best is None or run.end() > best[1].end():
                    best = (sep, run)
            sep, run = best
            if run.end() == m.end():
                sep = None
            if not accept(m.start(), sep):
                continue
            token = text[m.start():run.end()]
            parts = LIT_RE.findall(token)
            segs = [p[1:-1] for p in parts]
            new = mapper(segs)
            if new is None or new == segs:
                continue
            self.counts["python_chains"] += 1
            quote = parts[0][0]
            joints = CHAIN_JOINTS[sep or "/"].findall(token)
            canon = ", " if sep == "," else " / "
            piece = f"{quote}{new[0]}{quote}"
            for k, seg in enumerate(new[1:]):
                piece += (joints[k] if k < len(joints) else canon) + f"{quote}{seg}{quote}"
            out.append(text[pos:m.start()])
            out.append(piece)
            pos = run.end()
        out.append(text[pos:])
        return "".join(out)

    @staticmethod
    def _free(text: str):
        """A run that stands alone: not part of a longer literal or name."""
        return lambda start, sep: not (start and (text[start - 1].isalnum() or text[start - 1] in "_.'\""))

    def python_install_chains(self, text: str) -> str:
        root = self.cfg.old_install_root.split("/")
        if root[0] not in text:
            return text

        def mapper(segs: list[str]) -> list[str] | None:
            if segs[: len(root)] != root or len(segs) == len(root):
                return None
            new = map_install_rel(self.cfg, "/".join(segs[len(root):]))
            if new is None:
                return None
            return [s for s in under(self.cfg.install_root, new).split("/") if s]

        return self._chains(text, [root[0]], self._free(text), mapper)

    def python_repo_chains(self, path: str, text: str) -> str:
        src = self.cfg.old_repo_root
        if f'"{src}"' not in text and f"'{src}'" not in text:
            return text
        roots = set(
            re.findall(
                r"^[ \t]*([A-Za-z_]\w*)\s*(?::\s*Path\s*)?=\s*Path\(__file__\)(?:\.resolve\(\))?"
                r"\.(?:parent\.parent|parents\[[12]\])\s*(?:#.*)?$",
                text,
                re.MULTILINE,
            )
        ) | {"REPO", "REPO_ROOT", "ROOT", "PROJECT_ROOT"}
        roots_alt = "|".join(sorted(map(re.escape, roots)))
        # X = ROOT / "src"  ->  X = ROOT / "skills", and X becomes an alias of the old src/ root.
        alias_re = re.compile(
            rf"""^(?P<ind>[ \t]*)(?P<name>[A-Za-z_]\w*)(?P<eq>\s*=\s*)(?P<root>{roots_alt})(?P<sep>\s*/\s*)(?P<q>['"]){re.escape(src)}(?P=q)(?P<end>\s*(?:#.*)?)$""",
            re.MULTILINE,
        )
        aliases = {m.group("name") for m in alias_re.finditer(text)}
        # Aliases set by an earlier run: X = ROOT / "skills".
        aliases |= set(
            re.findall(rf"""^[ \t]*([A-Za-z_]\w*)\s*=\s*(?:{roots_alt})\s*/\s*['"]skills['"]\s*(?:#.*)?$""", text, re.MULTILINE)
        )

        def alias_sub(m: re.Match) -> str:
            self.counts["python_chains"] += 1
            return f"{m.group('ind')}{m.group('name')}{m.group('eq')}{m.group('root')}{m.group('sep')}{m.group('q')}skills{m.group('q')}{m.group('end')}"

        text = alias_re.sub(alias_sub, text)

        def mapper_from_src(segs: list[str]) -> list[str] | None:
            if segs[0] != src:
                return None
            if len(segs) == 1:
                # The repository's src/ folder itself (a glob root): skills/ holds all it held.
                return ["skills"]
            new = map_repo_path(self.cfg, "/".join(segs))
            return new.split("/") if new else None

        # ROOT / "src" / "shared" / ...,  Path(__file__).parent.parent / "src" / ...  and  ("src", "shared", ...)
        root_before = re.compile(
            rf"(?:\b(?:{roots_alt})|Path\(__file__\)(?:\.resolve\(\))?\.(?:parent\.parent|parents\[[12]\]))\s*/\s*\Z"
        )

        def accept_src(start: int, sep: str | None) -> bool:
            before = text[max(0, start - 80):start]
            if sep == ",":
                return before.rstrip().endswith("(")
            return root_before.search(before) is not None

        text = self._chains(text, [src], accept_src, mapper_from_src)
        if not aliases:
            return text

        def mapper_alias(segs: list[str]) -> list[str] | None:
            new = map_repo_path(self.cfg, "/".join([src, *segs]))
            if not new or not new.startswith("skills/"):
                return None
            return new.split("/")[1:]

        # SRC / "shared" / "scripts" / ...: every run right after an alias.
        out: list[str] = []
        pos = 0
        for m in re.finditer(rf"\b(?:{'|'.join(map(re.escape, sorted(aliases)))})\s*/\s*", text):
            if m.start() < pos:
                continue
            first = LIT_RE.match(text, m.end())
            if not first:
                continue
            run = CHAIN_RUNS["/"].match(text, first.end())
            token = text[m.end():run.end()]
            parts = LIT_RE.findall(token)
            segs = [p[1:-1] for p in parts]
            new = mapper_alias(segs)
            if new is None or new == segs:
                continue
            self.counts["python_chains"] += 1
            quote = parts[0][0]
            joints = CHAIN_JOINTS["/"].findall(token)
            piece = f"{quote}{new[0]}{quote}"
            for k, seg in enumerate(new[1:]):
                piece += (joints[k] if k < len(joints) else " / ") + f"{quote}{seg}{quote}"
            out.append(text[pos:m.end()])
            out.append(piece)
            pos = run.end()
        out.append(text[pos:])
        return "".join(out)

    def python_test_chains(self, text: str) -> str:
        if '"test"' not in text and "'test'" not in text:
            return text
        moves = {tuple(old.split("/")): new.split("/") for old, new in self.test_moves.items()}

        def mapper(segs: list[str]) -> list[str] | None:
            key = tuple(segs[:2])
            return moves[key] + segs[2:] if key in moves else None

        return self._chains(text, ["test"], self._free(text), mapper)

    def python_data_lookups(self, text: str) -> str:
        if not self.shared_children:
            return text
        names = "|".join(map(re.escape, self.shared_children))
        regex = re.compile(
            rf"""(?P<anchor>Path\(__file__\)(?:\.resolve\(\))?)\.parent\.parent(?P<sep>\s*/\s*)(?P<q>['"])(?P<name>{names})(?P=q)"""
        )

        def sub(m: re.Match) -> str:
            self.counts["data_lookups"] += 1
            q, sep = m.group("q"), m.group("sep")
            return f"{m.group('anchor')}.parent{sep}{q}shared{q}{sep}{q}{m.group('name')}{q}"

        return regex.sub(sub, text)

    def python_per_skill(self, text: str) -> str:
        if self.cfg.per_skill_mode != "sibling-record":
            self.counts["per_skill_manual"] += len(
                re.findall(r"""\.parent\s*/\s*['"]shared['"]\s*/\s*['"]scripts['"]""", text)
            )
            return text
        record = self.cfg.record.split("/")[-1]
        regex = re.compile(r"""(?P<head>\.parent\s*/\s*)(?P<q>['"])shared(?P=q)(?P<tail>\s*/\s*(?P=q)scripts(?P=q))""")

        def sub(m: re.Match) -> str:
            self.counts["per_skill_imports"] += 1
            return f"{m.group('head')}{m.group('q')}{record}{m.group('q')}{m.group('tail')}"

        return regex.sub(sub, text)

    def python_moved_test(self, path: str, text: str) -> str:
        depth = path.count("/")
        anchor = re.compile(r"(?P<a>Path\(__file__\)(?:\.resolve\(\))?)\.parent\.parent(?!\.parent)")

        def sub(m: re.Match) -> str:
            self.counts["test_anchors"] += 1
            return f"{m.group('a')}.parents[{depth}]"

        text = anchor.sub(sub, text)
        # A file beside the old test/ folder's tests: Path(__file__).parent / "fixtures" -> test/fixtures.
        beside = re.compile(
            r"""(?P<a>Path\(__file__\)(?:\.resolve\(\))?)\.parent(?P<sep>\s*/\s*)(?P<q>['"])(?P<name>fixtures|schema|conftest\.py)(?P=q)"""
        )

        def sub_beside(m: re.Match) -> str:
            self.counts["test_anchors"] += 1
            q, sep = m.group("q"), m.group("sep")
            return f"{m.group('a')}.parents[{depth}]{sep}{q}test{q}{sep}{q}{m.group('name')}{q}"

        return beside.sub(sub_beside, text)

    def python_conftest_ref(self, text: str) -> str:
        for old, new in self.cfg.test_extra.items():
            if old.startswith("test/") and "/" not in new:
                name = re.escape(old.split("/")[-1])
                regex = re.compile(
                    rf"""(?P<a>Path\(__file__\)(?:\.resolve\(\))?)\.parent(?P<sep>\s*/\s*)(?P<q>['"]){name}(?P=q)"""
                )

                def sub(m: re.Match, new: str = new) -> str:
                    self.counts["test_anchors"] += 1
                    return f"{m.group('a')}.parent.parent{m.group('sep')}{m.group('q')}{new}{m.group('q')}"

                text = regex.sub(sub, text)
        return text

    # ------------------------------------------------------------ literals

    def literals(self, path: str, text: str) -> str:
        for rule in self.cfg.literals:
            if rule["file"] != path:
                continue
            if rule["old"] in text:
                text = text.replace(rule["old"], rule["new"], 1)
                self.counts["literal_patches"] += 1
                self.literal_status[path] = "applied"
            elif rule["new"] in text:
                self.literal_status.setdefault(path, "already")
            else:
                self.literal_status[path] = "stale"
        return text


# ---------------------------------------------------------------- residue

# Each residue check, with a substring its matches all hold.
RESIDUE_NEEDLES = {
    "src-path": "src/",
    "skf-setup": "skf-setup",
    "ProbeOrder": "ProbeOrder",
    "_bmad/skf/shared": "_bmad/skf/",
    "project-root/src": "{project-root}/src/",
}
RESIDUE = {
    "src-path": re.compile(r"(?<![\w.-])src/(?:shared|knowledge|forger|skf-[\w-]+|module\.yaml|module-help\.csv|README\.md)(?![\w.-])"),
    "skf-setup": re.compile(r"(?<![\w-])skf-setup(?![\w-])"),
    "ProbeOrder": re.compile(r"ProbeOrder"),
    "_bmad/skf/shared": re.compile(r"_bmad/skf/(?:shared|knowledge|forger)\b"),
    "project-root/src": re.compile(r"\{project-root\}/src/"),
}
BACKTICKED_BMAD_SKF = re.compile(r"`[^`\s]*_bmad/skf/[^`\s]*`")
BACKTICKED_SKILLS = re.compile(r"`(?:\{project-root\}/)?skills/[^`\s]*`")


def residue(cfg: Config, transformer: Transformer, files: dict[str, str | None]) -> dict:
    in_scope: dict[str, dict] = defaultdict(dict)
    out_scope: dict[str, dict] = defaultdict(dict)
    totals: Counter = Counter()
    for path, text in sorted(files.items()):
        if text is None or any(glob_match(path, g) for g in cfg.history):
            continue
        skill_text = path.startswith("skills/") and (path.endswith(".md") or path.endswith("customize.toml"))
        if not skill_text and not any(n in text for n in RESIDUE_NEEDLES.values()):
            continue
        frozen_text, _ = transformer.freeze(path, text)
        scoped = cfg.in_scope(path)
        bucket = in_scope if scoped else out_scope
        for name, regex in RESIDUE.items():
            if RESIDUE_NEEDLES[name] not in frozen_text:
                continue
            n = len(regex.findall(frozen_text))
            if n:
                bucket[path][name] = n
                totals[f"{'in' if scoped else 'out'}:{name}"] += n
        if skill_text and "`" in frozen_text:
            body = FENCE_RE.sub("", frozen_text)
            n = len(BACKTICKED_BMAD_SKF.findall(body)) + len(BACKTICKED_SKILLS.findall(body))
            if n:
                bucket[path]["backticked-path"] = n
                totals["in:backticked-path" if scoped else "out:backticked-path"] += n
    return {"totals": dict(sorted(totals.items())), "in_scope": dict(in_scope), "out_of_scope": dict(out_scope)}


# ---------------------------------------------------------------- run


def run(root: Path, cfg: Config, apply: bool, details: bool) -> tuple[dict, int]:
    use_git = git_toplevel(root)
    files = list_files(root, use_git)
    layout = "src" if any(p.startswith(cfg.old_repo_root + "/") for p in files) else "skills"
    moves, tests_report, errors = plan_moves(cfg, files)
    summary: dict = {
        "mode": "apply" if apply else "dry-run",
        "root": str(root),
        "git": use_git,
        "layout_before": layout,
        "module_root": cfg.module_root,
    }
    if errors:
        summary["errors"] = errors
        return summary, 1
    tree_after = {moves.get(p, p) for p in files}
    transformer = Transformer(cfg, moves, tree_after)
    new_contents: dict[str, str | None] = {}
    changed: list[str] = []
    for old in files:
        new = moves.get(old, old)
        text = read_text(root / old)
        if text is None:
            new_contents[new] = None
            continue
        out = transformer.transform(new, text)
        new_contents[new] = out
        if out != text:
            changed.append(new)
    kinds: Counter = Counter()
    for new in moves.values():
        if new.startswith(cfg.module_scripts + "/"):
            kinds["module_scripts"] += 1
        elif new.startswith("skills/"):
            kinds["skills"] += 1
        elif new.startswith("tests/"):
            kinds["tests"] += 1
        else:
            kinds["other"] += 1
    summary["moves"] = {"total": len(moves), **dict(sorted(kinds.items()))}
    summary["counts"] = dict(sorted(transformer.counts.items()))
    summary["files_changed"] = len(changed)
    summary["tests"] = {
        "moved": len(tests_report["moved"]),
        "already_moved": len(tests_report["already_moved"]),
        "missing": tests_report["missing"],
        "stale_overrides": tests_report["stale_overrides"],
    }
    summary["unresolved_probes"] = transformer.unresolved_probes
    summary["literals"] = transformer.literal_status
    summary["shared_children"] = transformer.shared_children
    summary["residue"] = residue(cfg, transformer, new_contents)
    if details:
        summary["details"] = {
            "moves": dict(sorted(moves.items())),
            "tests_moved": tests_report["moved"],
            "changed": sorted(changed),
        }
    if apply:
        do_moves(root, moves, use_git)
        for path in changed:
            (root / path).write_text(new_contents[path], encoding="utf-8", newline="")
        prune_empty(root, {str(PurePosixPath(p).parent) for p in moves})
    return summary, 0


def do_moves(root: Path, moves: dict[str, str], use_git: bool) -> None:
    """Move each file: those that keep their name in one `git mv` per destination folder, the rest one by one."""
    into: dict[str, list[str]] = defaultdict(list)
    renames: list[tuple[str, str]] = []
    for old, new in sorted(moves.items()):
        if PurePosixPath(old).name == PurePosixPath(new).name:
            into[str(PurePosixPath(new).parent)].append(old)
        else:
            renames.append((old, new))
    for folder, sources in sorted(into.items()):
        (root / folder).mkdir(parents=True, exist_ok=True)
        if use_git:
            for i in range(0, len(sources), 200):
                subprocess.run(["git", "-C", str(root), "mv", "--", *sources[i : i + 200], folder], check=True)
        else:
            for src in sources:
                os.replace(root / src, root / folder / PurePosixPath(src).name)
    for old, new in renames:
        (root / new).parent.mkdir(parents=True, exist_ok=True)
        if use_git:
            subprocess.run(["git", "-C", str(root), "mv", "--", old, new], check=True)
        else:
            os.replace(root / old, root / new)


def prune_empty(root: Path, folders: set[str]) -> None:
    for folder in sorted(folders, key=lambda f: -f.count("/")):
        path = root / folder
        while path != root and path.is_dir() and not any(path.iterdir()):
            path.rmdir()
            path = path.parent


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--root", type=Path, default=Path.cwd(), help="repository root (default: the current folder)")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", default=True, help="report only (the default)")
    mode.add_argument("--apply", action="store_true", help="move the files and write the rewrites")
    p.add_argument(
        "--module-root",
        default=None,
        help="how shipped skill text names the module root (default from map.toml: {project-root}/_bmad/skf/scripts)",
    )
    p.add_argument("--map", type=Path, default=HERE / "map.toml", help="path rules (default: map.toml beside this script)")
    p.add_argument("--tests-map", type=Path, default=HERE / "tests_map.toml", help="test moves (default: tests_map.toml)")
    p.add_argument("--details", action="store_true", help="list every move and every changed file in the summary")
    args = p.parse_args(argv)
    if not args.root.is_dir():
        p.error(f"not a directory: {args.root}")
    for path in (args.map, args.tests_map):
        if not path.is_file():
            p.error(f"not a file: {path}")
    cfg = Config(args.map, args.tests_map, args.module_root)
    summary, code = run(args.root.resolve(), cfg, args.apply, args.details)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return code


if __name__ == "__main__":
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
