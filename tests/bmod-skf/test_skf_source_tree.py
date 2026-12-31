#!/usr/bin/env python3
"""Tests for skf-source-tree.py: update-skill reads a remote skill at one commit.

A scratch upstream (a bare repository) is served as
https://github.com/acme/lib through a url.<file uri>.insteadOf entry in a
per-test global git config, so every clone, ls-remote and fetch runs the
real git transport without the network. The upstream history:

- v1 (lightweight tag): src/core.py, scripts/build.sh, pyproject.toml 1.0.0
  and a tracked .gitignore;
- v2 (annotated tag): adds src/extra.py and scripts/release.sh, edits
  build.sh, pyproject.toml 2.0.0;
- m3 (main): deletes scripts/release.sh;
- m4 (main, pushed by the tests that need it): renames src/core.py to
  src/core2.py, adds "src/dir sp/é.py" and edits .gitignore.

SKF_WORKSPACE and the system temp folder point into tmp_path, so the
workspace clone, the run folders and the seven-day sweep never leave it.
"""

from __future__ import annotations

import ast
import contextlib
import copy
import importlib.util
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import unquote

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = REPO_ROOT / "skills" / "bmod-skf" / "scripts"
# update-skill's §6 and §7, which load-baseline.md holds since #1196
INIT = REPO_ROOT / "skills" / "skf-update-skill" / "references" / "load-baseline.md"
HELPER = SCRIPTS / "skf-source-tree.py"
ATOMIC_WRITE = SCRIPTS / "skf-atomic-write.py"
HYGIENE = SCRIPTS / "skf-ccc-git-hygiene.py"
DRIFT = SCRIPTS / "skf-check-workspace-drift.py"
MERGE_CCC = SCRIPTS / "skf-merge-ccc-exclusions.py"
URL = "https://github.com/acme/lib"
LOCATION_VARS = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_PREFIX",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_NAMESPACE",
)
CCC_BLOCK = "# CocoIndex Code (ccc)\n/.cocoindex_code/\n"

_MODULE = None


def _mod():
    """Load the helper lazily, so a missing helper fails each test, not collection."""
    global _MODULE
    if _MODULE is None:
        assert HELPER.is_file(), f"missing helper: {HELPER}"
        spec = importlib.util.spec_from_file_location("skf_source_tree", HELPER)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _MODULE = module
    return _MODULE


@contextlib.contextmanager
def _own_clock():
    """No time limit from before, and none left behind. A command starts one in the helper, and every test here
    shares the module, where a run of the script has its own: on a slow machine an old limit has passed, and each git call
    then gets no time."""
    def reset():
        if _MODULE is not None:
            _MODULE._start_clock(None)

    reset()
    try:
        yield
    finally:
        reset()


@pytest.fixture(autouse=True)
def own_clock():
    with _own_clock():
        yield


def _args(*argv: str):
    return _mod()._build_parser().parse_args(list(argv))


def _env() -> dict:
    return {k: v for k, v in os.environ.items() if k not in LOCATION_VARS}


def _g(cwd, *args: str, check: bool = True) -> str:
    proc = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "advice.detachedHead=false",
         "-C", str(cwd), *args],
        capture_output=True, encoding="utf-8", errors="replace", env=_env(), stdin=subprocess.DEVNULL,
    )
    if check:
        assert proc.returncode == 0, f"git {' '.join(args)} failed: {proc.stderr}"
    return proc.stdout.strip()


def _config_value(path: Path) -> str:
    text = path.as_posix().replace("\\", "\\\\").replace('"', '\\"')
    return f'"{text}"'


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _snapshot(path: Path) -> dict:
    """{relpath: (size, mtime_ns)} for every file and link under path."""
    out = {}
    for dirpath, dirnames, filenames in os.walk(path):
        for name in [*dirnames, *filenames]:
            p = Path(dirpath) / name
            st = os.lstat(p)
            out[p.relative_to(path).as_posix()] = (st.st_size, st.st_mtime_ns)
    return out


def _trees(env) -> list[Path]:
    found = []
    for root in (env.ws / "trees", env.tmp):
        if root.is_dir():
            found += [p for p in root.iterdir() if p.name.startswith("skf-tree-")]
    return found


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Scratch upstream, hermetic git config, workspace and temp folder."""
    work, bare = tmp_path / "work", tmp_path / "up.git"
    work.mkdir()
    _g(work, "init", "-q", "-b", "main")

    def commit(changes: dict, message: str) -> str:
        for rel, text in changes.items():
            p = work / rel
            if text is None:
                _g(work, "rm", "-q", "--", rel)
            else:
                _write(p, text)
                _g(work, "add", "--", rel)
        _g(work, "commit", "-q", "-m", message)
        return _g(work, "rev-parse", "HEAD")

    commit({"src/core.py": "def a(): pass\ndef b(): pass\n", "scripts/build.sh": "echo build\n",
            "pyproject.toml": '[project]\nname = "lib"\nversion = "1.0.0"\n', ".gitignore": "*.pyc\n"}, "v1")
    _g(work, "tag", "v1")
    commit({"src/extra.py": "def c(): pass\ndef d(): pass\ndef e(): pass\n", "scripts/release.sh": "echo rel\n",
            "scripts/build.sh": "echo build v2\n", "pyproject.toml": '[project]\nname = "lib"\nversion = "2.0.0"\n'},
           "v2")
    _g(work, "tag", "-a", "v2", "-m", "v2")
    commit({"scripts/release.sh": None}, "m3")
    _g(tmp_path, "clone", "-q", "--bare", str(work), str(bare))

    gitconfig = tmp_path / "gitconfig"
    session = os.environ.get("GIT_CONFIG_GLOBAL")

    def set_config(target: Path, hooks: Path | None = None) -> None:
        text = ""
        if session:
            text += f"[include]\n\tpath = {_config_value(Path(session))}\n"
        text += f'[url "{target.as_uri()}"]\n\tinsteadOf = {URL}\n'
        if hooks is not None:
            text += f"[core]\n\thooksPath = {_config_value(hooks)}\n"
        gitconfig.write_bytes(text.encode("utf-8"))

    set_config(bare)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gitconfig))
    ws, tmp = tmp_path / "ws", tmp_path / "t"
    tmp.mkdir()
    monkeypatch.setenv("SKF_WORKSPACE", str(ws))
    for var in ("TMPDIR", "TEMP", "TMP"):
        monkeypatch.setenv(var, str(tmp))
    monkeypatch.setattr(tempfile, "tempdir", None)
    clone = ws / "repos" / "github.com" / "acme" / "lib"

    def sha(ref: str) -> str:
        return _g(bare, "rev-parse", f"{ref}^{{commit}}")

    def push(changes: dict, message: str, tag: str | None = None, annotated: bool = False) -> str:
        new = commit(changes, message)
        if tag:
            _g(work, "tag", *(["-a", tag, "-m", tag] if annotated else [tag]))
        _g(work, "push", "-q", str(bare), "main", *([f"refs/tags/{tag}"] if tag else []))
        return new

    def push_m4() -> str:
        return push({"src/core.py": None, "src/core2.py": "def a(): pass\ndef b(): pass\n",
                     "src/dir sp/é.py": "def f(): pass\n", ".gitignore": "*.pyc\n*.log\n"}, "m4")

    def clone_at(ref: str, move_to: str | None = None, dest: Path | None = None) -> Path:
        dest = dest or clone
        dest.parent.mkdir(parents=True, exist_ok=True)
        branch = [] if ref == "HEAD" else ["--branch", ref]
        _g(dest.parent, "clone", "-q", "--depth", "1", *branch, URL, str(dest))
        if move_to:
            _g(dest, "fetch", "-q", "--depth", "1", "origin", move_to)
            _g(dest, "checkout", "-q", "--detach", move_to)
        return dest

    def run(*argv: str, extra_env: dict | None = None):
        child = dict(os.environ)
        child.update(extra_env or {})
        proc = subprocess.run([sys.executable, str(HELPER), *argv], capture_output=True, encoding="utf-8",
                              errors="replace", env=child, cwd=str(tmp_path), stdin=subprocess.DEVNULL)
        try:
            data = json.loads(proc.stdout) if proc.stdout.strip() else None
        except ValueError:
            data = None
        return SimpleNamespace(rc=proc.returncode, json=data, stdout=proc.stdout, stderr=proc.stderr)

    def open_(*extra: str, pin: str = "", ref: str = "v2", root: Path | str | None = None):
        return run("open", "--source-repo", URL, "--source-root", str(root if root is not None else clone),
                   "--source-ref", ref, "--pinned-commit", pin, *extra)

    def unreachable() -> None:
        set_config(tmp_path / "missing.git")

    def hooks(folder: Path) -> None:
        set_config(bare, hooks=folder)

    return SimpleNamespace(tmp_path=tmp_path, work=work, bare=bare, ws=ws, tmp=tmp, clone=clone, sha=sha,
                           push=push, push_m4=push_m4, clone_at=clone_at, run=run, open=open_,
                           unreachable=unreachable, hooks=hooks, gitconfig=gitconfig)


def _changed(result) -> dict:
    data = json.loads(Path(result.json["changed_files"]).read_text(encoding="utf-8"))
    return {f["path"]: f["status"] for f in data["files"]}


# --------------------------------------------------------------------------
# Which sources the helper takes
# --------------------------------------------------------------------------


class TestParseRemote:
    @pytest.mark.parametrize("value", [
        "https://github.com/acme/lib",
        "https://github.com/acme/lib.git",
        "https://github.com/acme/lib/",
        "HTTPS://GitHub.com/acme/lib",
        "ssh://git@github.com:22/acme/lib.git",
        "git@github.com:acme/lib.git",
        "acme/lib",
    ])
    def test_remote_forms(self, value, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        assert _mod().parse_remote(value) == ("github.com", ("acme",), "lib")

    def test_nested_owner(self):
        assert _mod().parse_remote("https://gitlab.com/g/sub/lib") == ("gitlab.com", ("g", "sub"), "lib")

    @pytest.mark.parametrize("value, parsed", [
        ("https://github.com/acme/.github", ("github.com", ("acme",), ".github")),
        ("git@github-work:acme/lib.git", ("github-work", ("acme",), "lib")),
        ("https://github.com/acme/lib.v2", ("github.com", ("acme",), "lib.v2")),
    ])
    def test_names_with_dots_and_dashes(self, value, parsed):
        assert _mod().parse_remote(value) == parsed

    @pytest.mark.parametrize("value", [
        "https://evil.example/acme/..\\..\\..\\..\\Projects\\app",
        "git://evil.example/acme/..\\..\\x",
        "git@evil.example:acme/..\\..\\..\\x",
        "https://evil.example/acme/C:\\Users\\me\\Projects\\app",
        "https://evil.example/acme/C:/app",
        "https://evil.example/acme/\\Users\\x",
        "https://evil\\..\\..\\x/acme/lib",
        "https://github.com/.../lib",
        "https://github.com/acme/.. /x",
        "https://github.com/acme/li\tb",
    ])
    def test_part_that_is_not_one_folder_name(self, value):
        """On Windows `\\`, `C:` and trailing dots or spaces would move the clone and the tree out of
        their folders: `C:\\Users\\me\\.skf\\workspace\\trees\\skf-tree-...\\..\\..\\..\\..\\Projects\\app` is
        `C:\\Users\\me\\Projects\\app`, which open would then fetch into and check out."""
        assert _mod().parse_remote(value) is None

    @pytest.mark.parametrize("value", [
        "/abs/x", "./x", "../x", "~/x", "C:\\x\\y", "C:/x/y", "file:///x/y", "-x/y", "ext::sh -c x", "",
        "https://github.com/../lib",
    ])
    def test_local_values(self, value):
        assert _mod().parse_remote(value) is None

    @pytest.mark.parametrize("value, parsed, url", [
        ("github.com/acme/lib", ("github.com", ("acme",), "lib"), "https://github.com/acme/lib"),
        ("GitHub.com/acme/lib/", ("github.com", ("acme",), "lib"), "https://GitHub.com/acme/lib"),
        ("gitlab.com/group/sub/repo", ("gitlab.com", ("group", "sub"), "repo"), "https://gitlab.com/group/sub/repo"),
        ("git.example.com/o/r.git", ("git.example.com", ("o",), "r"), "https://git.example.com/o/r.git"),
        ("git.example.com:8443/o/r", ("git.example.com", ("o",), "r"), "https://git.example.com:8443/o/r"),
        ("192.168.1.5/o/r", ("192.168.1.5", ("o",), "r"), "https://192.168.1.5/o/r"),
        ("git.sr.ht/~jane/lib", ("git.sr.ht", ("~jane",), "lib"), "https://git.sr.ht/~jane/lib"),
        ("docs.example.com/guide/intro", ("docs.example.com", ("guide",), "intro"),
         "https://docs.example.com/guide/intro"),
    ])
    def test_an_address_without_its_scheme(self, value, parsed, url, tmp_path, monkeypatch):
        """What `https://` in front of it gives, and the URL Analyze Source clones for the same words: it keeps an
        address as it was typed in the briefs Create Skill reads."""
        monkeypatch.chdir(tmp_path)
        mod = _mod()
        assert mod.parse_remote(value) == parsed == mod.parse_remote(url)
        assert mod._url(value, parsed) == url == mod._url(url, parsed)
        spec = importlib.util.spec_from_file_location("skf_skill_inventory", SCRIPTS / "skf-skill-inventory.py")
        inventory = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(inventory)
        assert (inventory.target_kind(value), inventory.clone_url(value)) == ("remote", url)

    @pytest.mark.parametrize("value, parsed, url", [
        # A colon with no port, or no dot before it, is an SSH address.
        ("git.example.com:8443/lib", ("git.example.com", ("8443",), "lib"), "git.example.com:8443/lib"),
        ("git.example.com:acme/lib", ("git.example.com", ("acme",), "lib"), "git.example.com:acme/lib"),
        ("git.example.com:acme/sub/lib", ("git.example.com", ("acme", "sub"), "lib"), "git.example.com:acme/sub/lib"),
        ("github-work:22/acme/lib", ("github-work", ("22", "acme"), "lib"), "github-work:22/acme/lib"),
        ("git@git.example.com:8443/o/r", ("git.example.com", ("8443", "o"), "r"), "git@git.example.com:8443/o/r"),
    ])
    def test_forms_that_are_no_address_without_its_scheme(self, value, parsed, url, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        assert _mod().parse_remote(value) == parsed
        assert _mod()._url(value, parsed) == url

    @pytest.mark.parametrize("value", [
        # One name after a host is no `owner/repo`: a GitHub owner has no dot.
        "docs.example.com/guide", "git.example.com/lib.git", "packages/core/lib", "node_modules/a.b/c", ".github/a/b", "github.com", "github.com/", "a.b/../c", "a.b//c/d",
        "a.b/c d/e", "a.b/acme/..\\..\\x", "a..b/c/d",
    ])
    def test_other_relative_paths_stay_local(self, value, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        assert _mod().parse_remote(value) is None

    @pytest.mark.parametrize("value", ["acme/lib", "github.com/acme/lib", "gitlab.com/group/sub/repo"])
    def test_existing_relative_folder_is_local(self, value, tmp_path, monkeypatch):
        """A Go workspace holds folders named `github.com/acme/lib`. The folder is looked up from the current folder,
        which is the project root in every step, so the same words are a repository from anywhere else."""
        project = tmp_path / "project"
        (project / value).mkdir(parents=True)
        monkeypatch.chdir(project)
        assert _mod().parse_remote(value) is None
        monkeypatch.chdir(tmp_path)
        assert _mod().parse_remote(value) is not None

    def test_a_file_of_that_name_is_local_too(self, tmp_path, monkeypatch):
        (tmp_path / "github.com" / "acme").mkdir(parents=True)
        (tmp_path / "github.com" / "acme" / "lib").write_text("", encoding="utf-8")
        monkeypatch.chdir(tmp_path)
        assert _mod().parse_remote("github.com/acme/lib") is None

    @pytest.mark.skipif(os.name == "nt", reason="Windows allows no `:` in a name")
    def test_a_folder_named_with_a_port_leaves_the_ssh_address(self, tmp_path, monkeypatch):
        value = "git.example.com:8443/o/r"
        (tmp_path / value).mkdir(parents=True)
        monkeypatch.chdir(tmp_path)
        parsed = _mod().parse_remote(value)
        assert parsed == ("git.example.com", ("8443", "o"), "r") and _mod()._url(value, parsed) == value

    def test_the_steps_name_the_form(self):
        """An agent picks the remote branch of a step by these words before any helper runs."""
        skills = REPO_ROOT / "skills"
        form = "an address without `https://` such as `github.com/owner/repo`, or another git URL)"
        for step in ("bmod-skf/scripts/shared/references/source-resolution-protocols.md",
                     "skf-create-skill/references/generate-artifacts.md"):
            assert (skills / step).read_text(encoding="utf-8").count(form) == 1, step
        assert ("(an address without `https://`, such as `github.com/owner/repo`, counts as one only when "
                "`{source_root}` is SKF's clone of it)") in INIT.read_text(encoding="utf-8")


# --------------------------------------------------------------------------
# open
# --------------------------------------------------------------------------


def test_clone_on_older_tag_reads_pinned_tag(env):
    """The issue's step 3: create-skill for another skill left the clone at v1."""
    env.clone_at("v2", move_to=env.sha("v1"))
    before = _snapshot(env.clone)
    r = env.open(pin=env.sha("v2"), root=f"{env.clone}/")
    assert r.rc == 0, r.stderr
    assert r.json["status"] == "ready"
    assert r.json["target_commit"] == env.sha("v2")
    tree = Path(r.json["tree"])
    assert (tree / "src" / "extra.py").is_file() and (tree / "scripts" / "release.sh").is_file()
    assert r.json["moved"] is False
    assert r.json["diff_status"] == "ok"
    assert r.json["changed_counts"] == {"added": 0, "modified": 0, "deleted": 0}
    assert _g(env.clone, "rev-parse", "HEAD") == env.sha("v1")
    assert _snapshot(env.clone) == before, "open wrote to the shared clone"


def test_tilde_source_root_matches(env, monkeypatch):
    home = env.tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("SKF_WORKSPACE", "~/ws")
    env.clone_at("v2", dest=home / "ws" / "repos" / "github.com" / "acme" / "lib")
    r = env.open(pin=env.sha("v2"), root="~/ws/repos/github.com/acme/lib")
    assert r.json["status"] == "ready", r.stdout + r.stderr
    assert r.json["clone"] is not None


def _record(monkeypatch) -> list:
    """Record every child the helper starts: (argv, Popen keywords plus the wait's `timeout`)."""
    calls = []
    real = subprocess.Popen

    class Recorder(real):
        def __init__(self, argv, *a, **kw):
            self._recorded = dict(kw)
            calls.append((list(argv), self._recorded))
            super().__init__(argv, *a, **kw)

        def wait(self, timeout=None):
            self._recorded.setdefault("timeout", timeout)
            return super().wait(timeout=timeout)

    monkeypatch.setattr(_mod().subprocess, "Popen", Recorder)
    return calls


def _git_calls(calls) -> list:
    return [(argv, kw) for argv, kw in calls if Path(argv[0]).stem.lower() == "git"]


def _subcommand(argv: list) -> tuple[str | None, int]:
    i = 1
    while i < len(argv):
        token = argv[i]
        if token in ("-c", "-C"):
            i += 2
            continue
        if token.startswith("-"):
            i += 1
            continue
        return token, i
    return None, i


def _fetch_sources(calls, dest: str) -> list[str]:
    """The repository each `fetch` into `dest` read from (the word after `--`)."""
    out = []
    for argv, _ in _git_calls(calls):
        sub, i = _subcommand(argv)
        if sub == "fetch" and argv[-1].endswith(dest):
            out.append(argv[argv.index("--", i) + 1])
    return out


def test_seeds_from_clone_when_it_has_the_commit(env, monkeypatch):
    env.clone_at("v2", move_to=env.sha("v1"))
    calls = _record(monkeypatch)
    code, out = _mod().open_tree(_args("open", "--source-repo", URL, "--source-root", str(env.clone),
                                       "--source-ref", "v2", "--pinned-commit", env.sha("v2")))
    assert code == 0 and out["status"] == "ready"
    sources = _fetch_sources(calls, ":refs/skf/target")
    assert sources and all(Path(s) == env.clone for s in sources), sources
    assert _mod()._rmtree(env.clone)  # git's read-only pack files block a plain rmtree on Windows

    env.clone_at("v1")
    calls.clear()
    code, out = _mod().open_tree(_args("open", "--source-repo", URL, "--source-root", str(env.clone),
                                       "--source-ref", "v2", "--pinned-commit", env.sha("v1")))
    assert code == 0 and out["status"] == "ready"
    assert _fetch_sources(calls, ":refs/skf/target") == [URL]


def test_branch_pinned_sees_upstream(env):
    """The issue's step 4: a skill that follows a branch sees its new commits."""
    m3 = env.sha("main")
    env.clone_at("HEAD")
    m4 = env.push_m4()
    r = env.open(pin=m3, ref="HEAD")
    assert r.json["status"] == "ready", r.stdout + r.stderr
    assert r.json["target_commit"] == m4
    assert r.json["moved"] is True
    changed = _changed(r)
    assert changed["src/core.py"] == "D"
    assert changed["src/core2.py"] == "A"
    assert changed["src/dir sp/é.py"] == "A"
    assert changed[".gitignore"] == "M"


def test_type_change_is_modified(env):
    """A file that becomes a link (git status T) is a modified file."""
    m3 = env.sha("main")
    env.clone_at("HEAD")
    target = env.tmp_path / "link-target.txt"
    _write(target, "src/core.py")
    blob = _g(env.work, "hash-object", "-w", str(target))
    _g(env.work, "update-index", "--cacheinfo", f"120000,{blob},scripts/build.sh")
    _g(env.work, "commit", "-q", "-m", "link")
    _g(env.work, "push", "-q", str(env.bare), "main")
    r = env.open(pin=m3, ref="HEAD")
    assert r.json["status"] == "ready", r.stdout + r.stderr
    assert _changed(r) == {"scripts/build.sh": "M"}
    assert r.json["changed_counts"] == {"added": 0, "modified": 1, "deleted": 0}


def test_head_on_tag_created_clone_is_default_branch(env):
    env.clone_at("v2")
    r = env.open(pin=env.sha("v2"), ref="HEAD")
    assert r.json["target_commit"] == env.sha("main")
    assert r.json["target_commit"] != env.sha("v2")
    assert r.json["ref_kind"] == "head"


def test_target_ref_repins_and_peels_annotated_tag(env):
    env.clone_at("v1")
    r = env.open("--target-ref", "v2", pin=env.sha("v1"), ref="v1")
    assert r.json["status"] == "ready", r.stdout + r.stderr
    assert r.json["target_ref"] == "v2"
    assert r.json["ref_kind"] == "tag"
    assert _g(env.bare, "cat-file", "-t", r.json["target_commit"]) == "commit"
    assert r.json["target_commit"] == env.sha("v2")
    assert r.json["changed_counts"] == {"added": 2, "modified": 2, "deleted": 0}


def test_tag_wins_over_same_named_branch(env):
    _g(env.work, "tag", "rel", env.sha("v1"))
    _g(env.work, "branch", "rel", env.sha("main"))
    _g(env.work, "push", "-q", str(env.bare), "refs/tags/rel", "refs/heads/rel")
    env.clone_at("v2")
    r = env.open("--target-ref", "rel", pin=env.sha("v2"))
    assert r.json["target_commit"] == env.sha("v1")
    assert r.json["ref_kind"] == "tag"


def test_full_sha_target_ref(env):
    env.clone_at("v2")
    m3 = env.sha("main")
    r = env.open("--target-ref", m3, pin=env.sha("v2"))
    assert r.json["status"] == "ready", r.stdout + r.stderr
    assert r.json["ref_kind"] == "commit"
    assert r.json["target_commit"] == m3


@pytest.mark.parametrize("value", ["", "null", "None", "head"])
def test_empty_or_null_ref_means_default_branch(env, value):
    """metadata.json may record no source_ref; init.md §6 passes an empty string."""
    env.clone_at("v2")
    r = env.open(pin=env.sha("v2"), ref=value)
    assert r.json["status"] == "ready", r.stdout + r.stderr
    assert r.json["target_ref"] == "HEAD" and r.json["ref_kind"] == "head"
    assert r.json["target_commit"] == env.sha("main")


def test_unknown_ref_unavailable_leaves_nothing(env):
    env.clone_at("v2")
    r = env.open("--target-ref", "nope", pin=env.sha("v2"))
    assert r.rc == 3
    assert r.json["status"] == "unavailable" and r.json["reason"] == "ref-not-found"
    assert "--target-ref" in r.json["message"]
    assert _trees(env) == []


def test_fetch_failure_leaves_no_tree(env):
    env.clone_at("v2")
    r = env.open("--target-ref", "0123456789abcdef0123456789abcdef01234567", pin=env.sha("v2"))
    assert r.rc == 3 and r.json["reason"] == "fetch-failed", r.stdout + r.stderr
    assert _trees(env) == []


def test_option_like_ref_rejected(env, monkeypatch):
    env.clone_at("v2")
    r = env.run("open", "--source-repo", URL, "--source-root", str(env.clone), "--source-ref", "v2",
                "--pinned-commit", env.sha("v2"), "--target-ref=--upload-pack=x")
    assert r.rc == 3 and r.json["reason"] == "invalid-ref"
    calls = _record(monkeypatch)
    code, out = _mod().open_tree(_args("open", "--source-repo", URL, "--source-root", str(env.clone),
                                       "--source-ref", "v2", "--target-ref=--upload-pack=x"))
    assert code == 3 and out["reason"] == "invalid-ref"
    assert not [argv for argv, _ in _git_calls(calls) if "ls-remote" in argv]


def test_unreachable_reads_pinned_commit_offline(env):
    env.clone_at("v2")
    env.unreachable()
    r = env.open(pin=env.sha("v2"))
    assert r.rc == 0, r.stderr
    assert r.json["status"] == "offline"
    assert r.json["target_commit"] == env.sha("v2")
    assert URL in r.json["message"]
    assert r.json["diff_status"] == "ok"
    assert (Path(r.json["tree"]) / "src" / "extra.py").is_file()


def test_unreachable_without_local_pin_is_unavailable(env):
    env.clone_at("v1")
    env.unreachable()
    r = env.open(pin=env.sha("v2"))
    assert r.rc == 3 and r.json["reason"] == "upstream-unreachable"
    assert _trees(env) == []


def test_unreachable_with_target_ref_is_unavailable(env):
    env.clone_at("v2")
    env.unreachable()
    r = env.open("--target-ref", "v2", pin=env.sha("v2"))
    assert r.rc == 3 and r.json["reason"] == "upstream-unreachable"


def test_fetch_failure_reads_pinned_commit_offline(env, monkeypatch):
    """ls-remote answers but the commit cannot be fetched: read the local pin."""
    env.clone_at("v2")
    mod = _mod()
    real = mod._git

    def no_remote_fetch(cwd, *args, **kw):
        if "fetch" in args and URL in args:
            return 1, b"", "fatal: the remote end hung up unexpectedly"
        return real(cwd, *args, **kw)

    monkeypatch.setattr(mod, "_git", no_remote_fetch)
    code, out = mod.open_tree(_args("open", "--source-repo", URL, "--source-root", str(env.clone),
                                    "--source-ref", "HEAD", "--pinned-commit", env.sha("v2")))
    assert code == 0 and out["status"] == "offline", out
    assert out["target_commit"] == env.sha("v2") and out["ref_kind"] == "pinned"
    assert out["message"].startswith("Could not fetch HEAD")
    assert (Path(out["tree"]) / "src" / "extra.py").is_file()
    code, out = mod.open_tree(_args("open", "--source-repo", URL, "--source-root", str(env.clone),
                                    "--source-ref", "HEAD", "--pinned-commit", env.sha("v2"),
                                    "--target-ref", "HEAD"))
    assert code == 3 and out["reason"] == "fetch-failed", out
    assert len(_trees(env)) == 1


def test_short_pin_matches_by_prefix(env):
    env.clone_at("v2")
    r = env.open(pin=env.sha("v2")[:8])
    assert r.json["moved"] is False
    assert r.json["diff_status"] == "ok"


@pytest.mark.parametrize("pin", ["", "local", "null", " None "])
def test_no_pinned_commit_reads_the_ref_and_moved_is_null(env, pin):
    """metadata.json without a source_commit: init.md §7 shows its own row for `moved` null."""
    env.clone_at("v1")
    r = env.open(pin=pin)
    assert r.rc == 0 and r.json["status"] == "ready", r.stdout + r.stderr
    assert r.json["target_commit"] == env.sha("v2")
    assert r.json["moved"] is None
    assert r.json["diff_status"] == "unavailable"
    assert r.json["changed_files"] is None and r.json["changed_counts"] is None
    assert not (Path(r.json["tree"]).parent / "changed-files.json").exists()
    seven = INIT.read_text(encoding="utf-8").split("### 7. Present Baseline Summary", 1)[1].split("### 8.", 1)[0]
    assert "- `ready` and `{source_moved}` null: `{target_commit} (no pinned commit before this run)`;" in seven


def test_unknown_base_gives_diff_unavailable(env):
    env.clone_at("v2")
    r = env.open(pin="0123456789abcdef0123456789abcdef01234567")
    assert r.json["status"] == "ready", r.stdout + r.stderr
    assert r.json["moved"] is True
    assert r.json["diff_status"] == "unavailable"
    assert r.json["changed_files"] is None and r.json["changed_counts"] is None


def test_missing_clone_reads_upstream_and_creates_nothing(env):
    r = env.open(pin=env.sha("v2"))
    assert r.json["status"] == "ready", r.stdout + r.stderr
    assert Path(r.json["clone"]) == env.clone
    assert not os.path.lexists(env.clone)


def test_foreign_folder_at_workspace_path_left_alone(env):
    other = env.tmp_path / "other"
    other.mkdir()
    _g(other, "init", "-q", "-b", "main")
    _write(other / "x.txt", "x\n")
    _g(other, "add", "x.txt")
    _g(other, "commit", "-q", "-m", "x")
    env.clone.parent.mkdir(parents=True)
    _g(env.tmp_path, "clone", "-q", str(other), str(env.clone))
    head = _g(env.clone, "rev-parse", "HEAD")
    r = env.open(pin=env.sha("v2"))
    assert r.json["status"] == "ready", r.stdout + r.stderr
    assert r.json["clone"] is None
    assert any("is not SKF's clone" in w for w in r.json["warnings"])
    assert _g(env.clone, "rev-parse", "HEAD") == head


@pytest.mark.skipif(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                    reason="POSIX permissions; root can search any folder")
def test_unsearchable_workspace_folder_is_not_taken_for_skfs_clone(env):
    """os.stat, not pathlib: from Python 3.14 pathlib calls such a folder missing."""
    env.clone_at("v2")
    host = env.ws / "repos" / "github.com"
    os.chmod(host, 0)
    try:
        r = env.open(pin=env.sha("v2"))
        a = _advance(env, target=env.sha("v1"), expect=env.sha("v2"))
    finally:
        os.chmod(host, 0o755)
    assert r.json is not None, r.stderr
    assert r.json["status"] == "ready" and r.json["clone"] is None, r.json
    assert any("is not SKF's clone" in w for w in r.json["warnings"])
    assert a.json["skip_reason"] == "not-a-clone"
    assert _g(env.clone, "rev-parse", "HEAD") == env.sha("v2")


def test_host_letter_case_of_clone_folder_ignored(env):
    """create-skill copies the host as the URL spells it."""
    mixed = "https://GitHub.com/acme/lib"
    with env.gitconfig.open("ab") as fh:
        fh.write(f'[url "{env.bare.as_uri()}"]\n\tinsteadOf = {mixed}\n'.encode("utf-8"))
    dest = env.ws / "repos" / "GitHub.com" / "acme" / "lib"
    env.clone_at("v2", move_to=env.sha("v1"), dest=dest)
    _g(dest, "remote", "set-url", "origin", mixed)
    r = env.run("open", "--source-repo", mixed, "--source-root", str(dest), "--source-ref", "v2",
                "--pinned-commit", env.sha("v2"))
    assert r.json["status"] == "ready", r.stdout + r.stderr
    assert r.json["target_commit"] == env.sha("v2")
    assert r.json["clone"] is not None and _mod()._same_path(r.json["clone"], dest)


def test_origin_compared_without_insteadof(env):
    env.clone_at("v2")
    r = env.open(pin=env.sha("v2"))
    assert r.json["clone"] is not None
    assert r.json["warnings"] == []


def test_relocated_workspace_needs_matching_origin(env):
    old = env.tmp_path / "old" / "repos" / "github.com" / "acme" / "lib"
    env.clone_at("v2", dest=old)
    r = env.open(pin=env.sha("v2"), root=old)
    assert r.json["status"] == "ready", r.stdout + r.stderr
    assert Path(r.json["clone"]) == old
    _g(old, "remote", "set-url", "origin", "https://github.com/other/thing")
    r = env.open(pin=env.sha("v2"), root=old)
    assert r.json["status"] == "skipped" and r.json["skip_reason"] == "not-workspace-clone"


def test_clone_and_tree_paths_stay_in_their_folders(env, monkeypatch):
    """The second guard behind parse_remote: a name that leaves `repos/` or the run folder is not taken."""
    mod = _mod()
    env.clone_at("v2")
    # What a Windows `..\\..\\escape` repository part is there: the tree would be <workspace>/escape.
    parsed = ("github.com", ("acme",), "../../escape")
    monkeypatch.setattr(mod, "parse_remote", lambda value: parsed if value == URL else None)
    code, out = mod.open_tree(_args("open", "--source-repo", URL, "--source-root", str(mod.clone_path(parsed)),
                                    "--source-ref", "v2", "--pinned-commit", env.sha("v2")))
    assert code == 0 and out["status"] == "skipped" and out["skip_reason"] == "not-remote", out
    out = mod.advance(_args("advance", "--clone", str(env.clone), "--source-repo", URL,
                            "--target", env.sha("v1"), "--expect-commit", env.sha("v2")))
    assert out["skip_reason"] == "not-a-clone", out
    assert not os.path.lexists(env.ws / "escape") and _trees(env) == []
    assert _g(env.clone, "rev-parse", "HEAD") == env.sha("v2")
    assert not mod._stays_inside(("github.com", ("..", "..", ".."), "x")), "the clone would leave repos/"
    assert not mod._stays_inside(("github.com", ("acme",), "lib/../x")), "the tree would leave its run folder"
    assert mod._stays_inside(("github.com", ("acme",), "lib"))


@pytest.mark.skipif(os.name == "nt", reason="the shim is a POSIX shell script")
def test_git_shim_in_cwd_never_runs(env):
    """update-skill runs the helper from the project folder, which SKF does not control."""
    env.clone_at("v2")
    shim_dir = env.tmp_path / "shim"
    marker = env.tmp_path / "shim-ran"
    _write(shim_dir / "git", f'#!/bin/sh\necho "$@" >> "{marker.as_posix()}"\nexit 0\n')
    os.chmod(shim_dir / "git", 0o755)
    child = {**os.environ, "PATH": str(shim_dir)}

    def run(*argv: str):
        proc = subprocess.run([sys.executable, str(HELPER), *argv], capture_output=True, encoding="utf-8",
                              env=child, cwd=str(shim_dir), stdin=subprocess.DEVNULL)
        return proc.returncode, json.loads(proc.stdout)

    code, out = run("open", "--source-repo", URL, "--source-root", str(env.clone), "--source-ref", "v2",
                    "--pinned-commit", env.sha("v2"))
    assert (code, out["status"], out["reason"]) == (3, "unavailable", "git-unavailable"), out
    code, out = run("advance", "--clone", str(env.clone), "--source-repo", URL, "--target", env.sha("v1"),
                    "--expect-commit", env.sha("v2"))
    assert (code, out["status"], out["skip_reason"]) == (0, "skipped", "not-a-clone"), out
    assert not marker.exists(), marker.read_text(encoding="utf-8")


def test_local_and_quick_sources_skip(env):
    local = env.tmp_path / "local"
    local.mkdir()
    r = env.run("open", "--source-repo", "./lib", "--source-root", str(local), "--source-ref", "local")
    assert r.json["status"] == "skipped" and r.json["skip_reason"] == "not-remote"
    r = env.run("open", "--source-repo", URL, "--source-root", str(local), "--source-ref", "v2")
    assert r.json["status"] == "skipped" and r.json["skip_reason"] == "not-workspace-clone"
    r = env.run("open", "--source-repo", URL, "--source-root", URL, "--source-ref", "v2")
    assert r.json["status"] == "skipped" and r.json["skip_reason"] == "not-workspace-clone"
    assert _trees(env) == []


def test_classify_tells_a_remote_skill_with_no_network(env):
    """#1193: init.md §6 refuses `--source-root` for a skill read from a remote repository, in every mode, with
    `classify`: `remote` follows `source_repo` alone, so a Quick-tier skill's URL root, a folder that is not SKF's
    clone and SKF's clone itself all read as remote, and a local folder does not. No network call, no tree."""
    six = INIT.read_text(encoding="utf-8").split("### 6. Resolve the Source", 1)[1].split("### 6b.", 1)[0]
    call = re.search(r"`(uv run \{sourceTreeHelper\} classify [^`]*)`", six).group(1)
    assert call == ('uv run {sourceTreeHelper} classify --metadata "{skill_package}/metadata.json" '
                    '--source-root "{source_root}"')
    local = env.tmp_path / "local"
    local.mkdir()
    env.clone_at("v2")
    env.unreachable()
    cases = [
        ("./lib", str(local), (False, "not-remote", None, False)),
        (str(local), str(local), (False, "not-remote", None, False)),
        (URL, str(local), (True, "not-workspace-clone", None, False)),
        (URL, URL, (True, "not-workspace-clone", None, False)),
        (URL, "", (True, "not-workspace-clone", None, False)),
        (URL, str(env.clone), (True, None, str(env.clone), True)),
    ]
    for repo, root, expected in cases:
        (env.tmp_path / "metadata.json").write_text(json.dumps({"source_repo": repo}), encoding="utf-8")
        r = env.run(*shlex.split(call.replace("uv run {sourceTreeHelper} ", "")
                                 .replace("{skill_package}", env.tmp_path.as_posix())
                                 .replace("{source_root}", root.replace("\\", "/"))))
        assert r.rc == 0, r.stdout + r.stderr
        assert (r.json["remote"], r.json["skip_reason"], r.json["clone"] and str(Path(r.json["clone"])),
                r.json["usable"]) == expected, (repo, root, r.json)
        assert r.json["warnings"] == []
    assert _trees(env) == []


@pytest.mark.parametrize("root", ["github.com/acme/lib", "checkout/lib", "repos/acme/lib", ""])
def test_an_older_skill_of_an_address_without_its_scheme_stays_local(env, root):
    """Through 14.4.0 SKF read this form as a local folder, so a skill from then records no clone, and `--source-root`
    is how its update finds the source. It still is: only a skill that records SKF's clone of the repository, on this
    machine or another, is read from the repository."""
    bare = "github.com/acme/lib"
    root = str(env.tmp_path / root) if root else ""
    env.clone_at("v2")
    env.unreachable()
    r = env.run("classify", "--source-repo", bare, "--source-root", root)
    assert (r.json["remote"], r.json["skip_reason"], r.json["clone"]) == (False, "not-remote", None)
    r = env.run("open", "--source-repo", bare, "--source-root", root, "--source-ref", "HEAD")
    assert (r.rc, r.json["status"], r.json["skip_reason"]) == (0, "skipped", "not-remote"), r.stdout
    elsewhere = env.tmp_path / "elsewhere" / "Repos" / "GitHub.com" / "acme" / "lib"
    for clone, usable in ((env.clone, True), (elsewhere, False)):
        r = env.run("classify", "--source-repo", bare, "--source-root", str(clone))
        assert (r.json["remote"], r.json["usable"]) == (True, usable), r.stdout
        assert r.json == env.run("classify", "--source-repo", URL, "--source-root", str(clone)).json
    r = env.run("classify", "--source-repo", "GitHub.com/Acme/Lib", "--source-root", str(env.clone))
    assert (r.json["remote"], r.json["usable"]) == (True, True), "the letter case of the address never matters"


def test_the_users_own_clone_is_not_skfs(env):
    """The origin alone does not make a folder SKF's: only one named `repos/<host>/<owner>/<repo>` is, so a clone the
    user works in is never moved."""
    mine = env.clone_at("v2", dest=env.tmp_path / "work" / "lib")
    r = env.run("classify", "--source-repo", URL, "--source-root", str(mine))
    assert (r.json["remote"], r.json["skip_reason"], r.json["usable"]) == (True, "not-workspace-clone", False)


def test_tree_unaffected_by_later_clone_checkout(env):
    env.clone_at("v2")
    r = env.open(pin=env.sha("v2"))
    tree = Path(r.json["tree"])
    _g(env.clone, "fetch", "-q", "--depth", "1", "origin", env.sha("v1"))
    _g(env.clone, "checkout", "-q", "--detach", env.sha("v1"))
    assert (tree / "src" / "extra.py").is_file()
    assert _g(tree, "rev-parse", "HEAD") == env.sha("v2")


def test_tree_folder_falls_back_to_temp(env):
    env.clone_at("v2")
    env.ws.mkdir(exist_ok=True)
    (env.ws / "trees").write_bytes(b"not a folder")
    r = env.open(pin=env.sha("v2"))
    assert r.json["status"] == "ready", r.stdout + r.stderr
    assert Path(r.json["tree"]).parent.parent == env.tmp
    assert any("system temp folder" in w for w in r.json["warnings"])


def test_sweep_removes_only_stale_skf_trees(env):
    env.clone_at("v2")
    fresh = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    target = env.tmp_path / "link-target"
    target.mkdir()
    _write(target / "keep.txt", "keep\n")
    made_links = []
    for root in (env.ws / "trees", env.tmp):
        root.mkdir(parents=True, exist_ok=True)
        (root / "skf-tree-20000101T000000Z-abcdefgh").mkdir()
        _write(root / "skf-tree-20000101T000000Z-abcdefgh" / "lib" / "f.txt", "x\n")
        young = root / f"skf-tree-{fresh}-ijklmnop"
        young.mkdir()
        os.utime(young, (946684800, 946684800))
        (root / "keep-me").mkdir()
        link = root / "skf-tree-20000101T000000Z-zzzzzzzz"
        try:
            os.symlink(target, link, target_is_directory=True)
            made_links.append(link)
        except (OSError, NotImplementedError):
            pass
    r = env.open(pin=env.sha("v2"))
    assert r.json["status"] == "ready"
    for root in (env.ws / "trees", env.tmp):
        assert not (root / "skf-tree-20000101T000000Z-abcdefgh").exists()
        assert (root / f"skf-tree-{fresh}-ijklmnop").is_dir()
        assert (root / "keep-me").is_dir()
    for link in made_links:
        assert os.path.lexists(link)
    assert (target / "keep.txt").is_file()


@pytest.mark.skipif(os.name == "nt", reason="the hook is a POSIX shell script")
def test_user_hooks_never_run_in_the_tree(env):
    env.clone_at("v2")
    hooks = env.tmp_path / "hooks"
    marker = env.tmp_path / "hook-ran"
    _write(hooks / "post-checkout", f'#!/bin/sh\necho ran > "{marker.as_posix()}"\n')
    os.chmod(hooks / "post-checkout", 0o755)
    env.hooks(hooks)
    r = env.open(pin=env.sha("v2"))
    assert r.json["status"] == "ready", r.stdout + r.stderr
    assert not marker.exists()


def test_json_files_have_no_crlf(env):
    env.clone_at("v1")
    r = env.open(pin=env.sha("v1"))
    run = Path(r.json["tree"]).parent
    for name in ("run.json", "changed-files.json"):
        data = (run / name).read_bytes()
        assert b"\r\n" not in data
        json.loads(data.decode("utf-8"))
    assert r.stdout.isascii() and r.stdout.count("\n") == 1


def test_inherited_git_env_ignored(env):
    env.clone_at("v2")
    decoy = env.tmp_path / "decoy"
    decoy.mkdir()
    _g(decoy, "init", "-q", "-b", "main")
    _write(decoy / "d.txt", "d\n")
    _g(decoy, "add", "d.txt")
    _g(decoy, "commit", "-q", "-m", "d")
    head = _g(decoy, "rev-parse", "HEAD")
    index = decoy / ".git" / "index"
    mtime = index.stat().st_mtime_ns
    r = env.run("open", "--source-repo", URL, "--source-root", str(env.clone), "--source-ref", "v2",
                "--pinned-commit", env.sha("v2"),
                extra_env={"GIT_DIR": str(decoy / ".git"), "GIT_WORK_TREE": str(decoy),
                           "GIT_INDEX_FILE": str(index)})
    assert r.json["status"] == "ready", r.stdout + r.stderr
    assert r.json["target_commit"] == env.sha("v2")
    assert (Path(r.json["tree"]) / "src" / "extra.py").is_file()
    assert _g(decoy, "rev-parse", "HEAD") == head
    assert index.stat().st_mtime_ns == mtime


def test_git_child_env_and_argv(env, monkeypatch):
    m3 = env.sha("main")
    env.clone_at("HEAD")
    m4 = env.push_m4()
    v2 = env.sha("v2")
    monkeypatch.setenv("GIT_DIR", str(env.tmp_path / "nowhere"))
    calls = _record(monkeypatch)
    code, out = _mod().open_tree(_args("open", "--source-repo", URL, "--source-root", str(env.clone),
                                       "--source-ref", "HEAD", "--pinned-commit", m3))
    assert code == 0 and out["status"] == "ready" and out["moved"] is True
    _mod().advance(_args("advance", "--clone", str(env.clone), "--source-repo", URL, "--target", m4,
                         "--expect-commit", m3, "--tree", out["tree"], "--drift-helper", str(DRIFT)))
    assert _mod()._rmtree(env.clone)  # git's read-only pack files block a plain rmtree on Windows
    _mod().advance(_args("advance", "--clone", str(env.clone), "--source-repo", URL,
                         "--target", v2, "--target-ref", "v2"))
    git = _git_calls(calls)
    seen = set()
    for argv, kw in git:
        child = kw["env"]
        assert not set(child) & set(LOCATION_VARS), argv
        assert child["LC_ALL"] == "C" and child["GIT_TERMINAL_PROMPT"] == "0"
        assert child["GCM_INTERACTIVE"] == "never"
        assert kw["stdin"] is subprocess.DEVNULL
        # Files, not pipes, and a process group of its own: see _run.
        assert hasattr(kw["stdout"], "fileno") and hasattr(kw["stderr"], "fileno"), argv
        if os.name == "nt":
            assert kw["creationflags"] & subprocess.CREATE_NEW_PROCESS_GROUP, argv
        else:
            assert kw["start_new_session"] is True, argv
        assert argv[1:5] == ["-c", f"core.hooksPath={os.devnull}", "-c", "core.fsmonitor="]
        sub, i = _subcommand(argv)
        seen.add(sub)
        if sub in ("checkout", "clone"):
            head = argv[:i]
            assert "core.longpaths=true" in head and "advice.detachedHead=false" in head, argv
        if sub in ("fetch", "ls-remote", "clone"):
            assert "--" in argv[i:], argv
    assert {"ls-remote", "fetch", "checkout", "clone", "diff"} <= seen, seen


# --------------------------------------------------------------------------
# Time limit
# --------------------------------------------------------------------------


def test_time_limit_is_shared_by_every_call(monkeypatch):
    mod = _mod()
    now = [1000.0]
    monkeypatch.setattr(mod, "time", SimpleNamespace(monotonic=lambda: now[0], sleep=time.sleep))
    try:
        mod._start_clock(100)
        assert mod._cap(600) == 95 and mod._cap(600, network=True) == 85
        assert mod._cap(30) == 30 and not mod._expired()
        now[0] += 90
        assert mod._cap(600) == 5 and mod._cap(600, network=True) is None
        assert mod._expired() and not mod._out_of_time()
        now[0] += 5
        assert mod._cap(600) is None and mod._out_of_time()
        assert mod._git(".", "--version") == (-1, b"", "timeout")
    finally:
        mod._start_clock(None)
    assert mod._cap(600, network=True) == 600
    assert _args("open").timeout == _args("advance", "--clone", "c", "--source-repo", URL,
                                          "--target", "x").timeout == 100


# Starts a grandchild that shares its output, as git starts ssh.
STARTS_A_GRANDCHILD = "import subprocess, sys, time; subprocess.Popen([sys.executable, *sys.argv[1:]]); time.sleep(60)"


def test_a_stopped_call_takes_what_it_started_with_it(grandchild, limit_from):
    """POSIX stops the process group, Windows runs taskkill /T: the grandchild never survives."""
    limit_from(grandchild.started)
    start = time.monotonic()
    returncode, _out, _err, killed = _mod()._run([sys.executable, "-c", STARTS_A_GRANDCHILD, *grandchild.argv], 1)
    assert returncode is None and killed is (os.name == "nt")
    assert time.monotonic() - start < 30
    assert not grandchild.survived()


@pytest.mark.skipif(os.name == "nt", reason="SIGTERM is POSIX")
def test_a_stopped_call_gets_sigterm_first(tmp_path, monkeypatch, limit_from):
    """git removes its lock files on SIGTERM; SIGKILL would leave them."""
    cleaned, ready = tmp_path / "cleaned", tmp_path / "ready"
    limit_from(ready)
    monkeypatch.setattr(_mod(), "KILL_WAIT_SEC", 30)  # for a slow machine: the call ends itself, so nothing waits
    code = ("import pathlib, signal, sys, time\n"
            "def bye(*_):\n"
            "    pathlib.Path(sys.argv[1]).write_text('x')\n"
            "    sys.exit(1)\n"
            "signal.signal(signal.SIGTERM, bye)\n"
            "print('ready', flush=True)\n"
            "pathlib.Path(sys.argv[2]).write_text('x')\n"
            "time.sleep(60)\n")
    returncode, out, _err, killed = _mod()._run([sys.executable, "-c", code, str(cleaned), str(ready)], 1)
    assert returncode is None and out.strip() == b"ready"
    assert cleaned.is_file() and killed is False


@pytest.mark.skipif(os.name == "nt", reason="SIGTERM is POSIX")
def test_a_call_that_outlives_sigterm_is_killed_and_says_so(tmp_path, limit_from):
    """SIGKILL leaves git's lock files: only then may the helper remove one."""
    ready = tmp_path / "ready"
    limit_from(ready)
    code = ("import pathlib, signal, sys, time\n"
            "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
            "print('ready', flush=True)\n"
            "pathlib.Path(sys.argv[1]).write_text('x')\n"
            "time.sleep(60)\n")
    start = time.monotonic()
    returncode, out, _err, killed = _mod()._run([sys.executable, "-c", code, str(ready)], 1)
    assert returncode is None and out.strip() == b"ready" and killed is True
    # It ends about 3 s in: the 1 s limit, then the 2 s wait after SIGTERM. The call itself sleeps for 60.
    assert time.monotonic() - start < 30


def test_windows_stop_uses_taskkill_tree(monkeypatch):
    calls = []
    mod = _mod()
    monkeypatch.setattr(mod, "_resolve_outside_cwd", lambda name: "taskkill" if name == "taskkill" else None)
    monkeypatch.setattr(mod.subprocess, "run", lambda cmd, **kw: calls.append((cmd, kw.get("timeout"))))

    class Proc:
        pid = 4242
        killed = False

        def kill(self):
            self.killed = True

        def wait(self, timeout=None):
            return 1

    proc = Proc()
    mod._stop(proc, windows=True)
    assert calls == [(["taskkill", "/F", "/T", "/PID", "4242"], mod.KILL_WAIT_SEC)] and proc.killed


@pytest.mark.skipif(os.name == "nt", reason="the stand-in git is a POSIX shell script")
def test_a_stopped_git_never_waits_for_its_transport(monkeypatch, tmp_path):
    """Windows: killing git leaves its ssh or https transport running, holding what git's stderr was.

    This runs Windows' side on POSIX: subprocess.run reads every pipe to its
    end after the kill, as CPython does on Windows, and the stop reaches
    git alone. A git call that read its output through pipes would wait
    for the transport; the helper's temporary files do not.
    """
    mod = _mod()
    fake_git = tmp_path / "git"
    transport = tmp_path / "transport.pid"
    fake_git.write_bytes(f"#!/bin/sh\nsleep 40 &\necho $! > '{transport}'\nexec sleep 60\n".encode())
    os.chmod(fake_git, 0o755)
    real_run = subprocess.run

    def windows_run(argv, *a, timeout=None, capture_output=False, **kw):
        if capture_output:
            kw.update(stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        with subprocess.Popen(argv, *a, **kw) as proc:
            try:
                out, err = proc.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
                raise
        return subprocess.CompletedProcess(argv, proc.returncode, out, err)

    def stop_git_only(proc, windows=False):
        proc.kill()
        proc.wait()
        return True

    monkeypatch.setattr(mod.subprocess, "run", windows_run)
    monkeypatch.setattr(mod, "_stop", stop_git_only)
    monkeypatch.setattr(mod, "_resolve_outside_cwd", lambda name: str(fake_git))
    start = time.monotonic()
    res = mod._git(tmp_path, "fetch", timeout=1)
    elapsed = time.monotonic() - start
    monkeypatch.setattr(mod.subprocess, "run", real_run)
    try:
        os.kill(int(transport.read_text()), signal.SIGKILL)  # still running, unless the call waited 40 s for it
    except (ProcessLookupError, FileNotFoundError, ValueError):
        pass  # a slow machine can stop git before it writes the number: no file, or an empty one, is nothing to stop
    assert res is not None and res[2] == "timeout"
    assert res[0] == mod.KILLED
    assert elapsed < 20, f"the stopped git call took {elapsed:.1f}s"


def test_open_stops_within_its_time_limit(env):
    env.clone_at("v2")
    r = env.open("--timeout", "0", pin=env.sha("v2"))
    assert r.rc == 3, r.stdout + r.stderr
    assert r.json["status"] == "unavailable" and r.json["reason"] == "timed-out"
    assert "0-second time limit" in r.json["message"]
    assert _trees(env) == []


def test_every_git_call_fits_the_time_limit(env, monkeypatch):
    m3 = env.sha("main")
    env.clone_at("HEAD")
    m4 = env.push_m4()
    calls = _record(monkeypatch)
    code, out = _mod().open_tree(_args("open", "--source-repo", URL, "--source-root", str(env.clone),
                                       "--source-ref", "HEAD", "--pinned-commit", m3, "--timeout", "40"))
    assert code == 0 and out["status"] == "ready", out
    assert_advanced = _mod().advance(_args("advance", "--clone", str(env.clone), "--source-repo", URL,
                                           "--target", m4, "--expect-commit", m3, "--tree", out["tree"],
                                           "--drift-helper", str(DRIFT), "--timeout", "40"))
    assert assert_advanced["status"] == "advanced", assert_advanced
    network = local = 0
    for argv, kw in calls:
        assert kw["timeout"] <= 40, argv
        if Path(argv[0]).stem.lower() == "git":
            sub, i = _subcommand(argv)
            if sub == "ls-remote" or (sub == "fetch" and URL in argv):
                network += 1
                assert kw["timeout"] <= 25, argv
            else:
                local += 1
    assert network and local


# --------------------------------------------------------------------------
# advance
# --------------------------------------------------------------------------


# Takes the lock as the helper does and holds it until its stdin closes.
LOCK_HOLDER = (
    "import importlib.util, os, sys\n"
    "spec = importlib.util.spec_from_file_location('m', sys.argv[1])\n"
    "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n"
    "m._acquire_lock(os.open(sys.argv[2], os.O_RDWR | os.O_CREAT, 0o644))\n"
    "print('locked', flush=True)\n"
    "sys.stdin.read()\n"
)


@contextlib.contextmanager
def _held(*argv: str):
    """argv holds a lock from the `locked` it prints until its stdin closes: when the test lets go, or has died."""
    holder = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "locked"
        yield
    finally:
        holder.communicate(timeout=60)  # closes its stdin


def _held_lock(lock: Path):
    return _held(sys.executable, "-c", LOCK_HOLDER, str(HELPER), str(lock))


def _advance(env, *extra: str, target: str, expect: str = "", drift: bool = True, tree: str | None = None):
    argv = ["advance", "--clone", str(env.clone), "--source-repo", URL, "--target", target]
    if expect:
        argv += ["--expect-commit", expect]
    if tree:
        argv += ["--tree", tree]
    if drift:
        argv += ["--drift-helper", str(DRIFT)]
    return env.run(*argv, *extra)


def _m4_tree(env, m3: str) -> str:
    """A run tree at m4, built while upstream is reachable."""
    r = env.open(pin=m3, ref="HEAD")
    assert r.json["status"] == "ready", r.stdout + r.stderr
    return r.json["tree"]


def _clone_v2(env) -> dict:
    """advance, in this process, of the missing clone to v2."""
    return _mod().advance(_args("advance", "--clone", str(env.clone), "--source-repo", URL,
                                "--target", env.sha("v2"), "--target-ref", "v2"))


class TestAdvance:
    def test_advances_clone_from_old_pin(self, env):
        m3 = env.sha("main")
        env.clone_at("HEAD")
        m4 = env.push_m4()
        tree = _m4_tree(env, m3)
        r = _advance(env, "--hygiene-helper", str(HYGIENE), target=m4, expect=m3, tree=tree)
        assert r.rc == 0, r.stderr
        assert r.json["status"] == "advanced", r.json
        assert r.json["lock"] == "held" and r.json["hygiene"] == "ran"
        assert _g(env.clone, "rev-parse", "HEAD") == m4 == r.json["head_sha"]
        exclude = (env.clone / ".git" / "info" / "exclude").read_text(encoding="utf-8")
        assert ".cocoindex_code/" in exclude and "/.skf-workspace.lock" in exclude
        assert _g(env.clone, "status", "--porcelain") == ""

    def test_noop_at_target(self, env):
        env.clone_at("v2")
        reflog = _g(env.clone, "reflog").splitlines()
        r = _advance(env, target=env.sha("v2"), expect=env.sha("v1"))
        assert r.json["status"] == "ok"
        assert _g(env.clone, "reflog").splitlines() == reflog

    def test_leaves_clone_another_run_moved(self, env):
        m3 = env.sha("main")
        env.clone_at("v1")
        m4 = env.push_m4()
        r = _advance(env, target=m4, expect=m3)
        assert r.json["status"] == "skipped" and r.json["skip_reason"] == "head-moved"
        assert _g(env.clone, "rev-parse", "HEAD") == env.sha("v1")

    def test_leaves_tracked_changes_but_ignores_untracked(self, env):
        m3 = env.sha("main")
        env.clone_at("HEAD")
        m4 = env.push_m4()
        tree = _m4_tree(env, m3)
        _write(env.clone / "scripts" / "build.sh", "echo edited\n")
        r = _advance(env, target=m4, expect=m3, tree=tree)
        assert r.json["status"] == "skipped" and r.json["skip_reason"] == "local-changes"
        assert (env.clone / "scripts" / "build.sh").read_text(encoding="utf-8") == "echo edited\n"
        assert _g(env.clone, "rev-parse", "HEAD") == m3
        _g(env.clone, "checkout", "-q", "--", "scripts/build.sh")
        _write(env.clone / ".DS_Store", "finder\n")
        r = _advance(env, target=m4, expect=m3, tree=tree)
        assert r.json["status"] == "advanced", r.json
        assert (env.clone / ".DS_Store").is_file()

    @pytest.mark.skipif(os.name == "nt", reason="the stand-in monitor is a POSIX shell script")
    @pytest.mark.parametrize("edit, reason", [
        (None, None),
        (lambda clone: os.utime(clone / "big.bin", (1, 1)), None),
        (lambda clone: (clone / "big.bin").write_bytes(b"BIG"), "local-changes"),
        (lambda clone: (clone / "big.bin").write_bytes(b"another size"), "local-changes"),
        (lambda clone: (clone / "scripts" / "build.sh").write_bytes(b"echo edited\n"), "local-changes"),
        (lambda clone: _g(clone, "rm", "-q", "--cached", "big.bin"), "local-changes"),
    ], ids=["clean", "filtered-file-touched", "filtered-file-changed", "filtered-file-of-another-size", "file-changed", "staged"])
    def test_starts_no_file_monitor_and_answers_the_same_with_a_filter(self, env, edit, reason):
        """`core.fsmonitor` of the user's git config: with git's own, the call would leave a daemon behind for a clone
        that is Skill Forge's. A file a filter such as Git LFS writes is still compared through that filter."""
        code, started = env.tmp_path / "filter.py", env.tmp_path / "started"
        _write(code, "import sys\nd, way = sys.stdin.buffer.read(), sys.argv[1]\nheld = d.startswith(b'held:')\n"
                     "d = d if held == (way == 'clean') else b'held:' + d[::-1] if way == 'clean' else d[5:][::-1]\n"
                     "sys.stdout.buffer.write(d)\n")
        run = f"'{Path(sys.executable).as_posix()}' '{code.as_posix()}'"
        text = env.gitconfig.read_text(encoding="utf-8") + (
            f'[filter "big"]\n\tclean = "{run} clean"\n\tsmudge = "{run} smudge"\n\trequired = true\n')
        env.gitconfig.write_text(text, encoding="utf-8")
        env.push({".gitattributes": "*.bin filter=big -text\n", "big.bin": "big"}, "big")
        env.clone_at("HEAD")
        assert (env.clone / "big.bin").read_bytes() == b"big"
        assert _g(env.clone, "show", "HEAD:big.bin") == "held:gib"
        m4 = env.push_m4()
        monitor = env.tmp_path / "monitor"
        _write(monitor, f"#!/bin/sh\necho ran >> '{started.as_posix()}'\nexit 1\n")
        os.chmod(monitor, 0o755)
        env.gitconfig.write_text(text + f"[core]\n\tfsmonitor = {_config_value(monitor)}\n", encoding="utf-8")
        _g(env.clone, "status")
        assert started.exists()  # git starts it, when it is asked as a user asks
        head = _g(env.clone, "rev-parse", "HEAD")
        if edit:
            edit(env.clone)
        started.unlink()
        # The steps pass the hygiene helper too, which reads the index of the same clone.
        r = _advance(env, "--hygiene-helper", str(HYGIENE), target=m4, expect=head)
        assert (r.json["status"], r.json["skip_reason"]) == (("skipped", reason) if reason else ("advanced", None))
        assert not started.exists()
        assert _g(env.clone, "rev-parse", "HEAD") == (head if reason else m4)

    def test_hygiene_runs_before_fetch_and_checkout(self, env, monkeypatch):
        m3 = env.sha("main")
        env.clone_at("HEAD")
        m4 = env.push_m4()
        tree = _m4_tree(env, m3)
        calls = _record(monkeypatch)
        out = _mod().advance(_args("advance", "--clone", str(env.clone), "--source-repo", URL, "--target", m4,
                                   "--expect-commit", m3, "--tree", tree, "--hygiene-helper", str(HYGIENE),
                                   "--drift-helper", str(DRIFT)))
        assert out["status"] == "advanced", out
        order = []
        for argv, _ in calls:
            if len(argv) > 1 and Path(argv[1]) == HYGIENE:
                order.append("hygiene")
            elif Path(argv[0]).stem.lower() == "git" and _subcommand(argv)[0] in ("fetch", "checkout"):
                order.append(_subcommand(argv)[0])
        assert order[0] == "hygiene" and {"fetch", "checkout"} <= set(order), order

    def test_hygiene_restores_ccc_gitignore(self, env):
        m3 = env.sha("main")
        env.clone_at("HEAD")
        m4 = env.push_m4()
        tree = _m4_tree(env, m3)
        gitignore = env.clone / ".gitignore"
        edited = gitignore.read_text(encoding="utf-8") + CCC_BLOCK
        gitignore.write_bytes(edited.encode("utf-8"))
        r = _advance(env, target=m4, expect=m3, tree=tree)
        assert r.json["status"] == "skipped" and r.json["skip_reason"] == "local-changes"
        assert gitignore.read_text(encoding="utf-8") == edited
        r = _advance(env, "--hygiene-helper", str(HYGIENE), target=m4, expect=m3, tree=tree)
        assert r.json["status"] == "advanced", r.json
        assert gitignore.read_bytes() == _g(env.clone, "show", "HEAD:.gitignore").encode("utf-8") + b"\n"

    def test_busy_lock_skips(self, env):
        m3 = env.sha("main")
        env.clone_at("HEAD")
        m4 = env.push_m4()
        with _held_lock(env.clone / ".skf-workspace.lock"):
            r = _advance(env, "--lock-timeout", "0.5", target=m4, expect=m3)
        assert r.json["status"] == "skipped" and r.json["skip_reason"] == "lock-busy"
        assert r.json["lock"] == "busy"
        assert _g(env.clone, "rev-parse", "HEAD") == m3

    @pytest.mark.skipif(shutil.which("flock") is None, reason="no flock binary")
    def test_lock_excludes_flock_binary(self, env):
        m3 = env.sha("main")
        env.clone_at("HEAD")
        m4 = env.push_m4()
        lock = env.clone / ".skf-workspace.lock"
        with _held("flock", "-x", str(lock), "-c", "echo locked; cat"):
            r = _advance(env, "--lock-timeout", "0.5", target=m4, expect=m3)
        assert r.json["skip_reason"] == "lock-busy"

    def test_recreates_missing_clone(self, env):
        v2 = env.sha("v2")
        r = env.run("advance", "--clone", str(env.clone), "--source-repo", URL, "--target", v2,
                    "--target-ref", "v2")
        assert r.rc == 0, r.stderr
        assert r.json["created"] is True
        assert r.json["status"] == "ok"
        assert _g(env.clone, "rev-parse", "HEAD") == v2
        assert _g(env.clone, "config", "--get", "remote.origin.fetch") == "+refs/tags/v2:refs/tags/v2"
        assert (env.clone / ".skf-workspace.lock").is_file()

    def test_missing_clone_then_checks_out_target(self, env):
        """The new clone lands on the default branch; the target is an older commit."""
        m3 = env.sha("main")
        m4 = env.push_m4()
        r = env.run("advance", "--clone", str(env.clone), "--source-repo", URL, "--target", m3,
                    "--target-ref", m3)
        assert r.rc == 0, r.stderr
        assert r.json["created"] is True
        assert r.json["status"] == "advanced", r.json
        assert _g(env.clone, "rev-parse", "HEAD") == m3 == r.json["head_sha"] != m4

    def test_new_clone_appears_only_once_complete(self, env, monkeypatch):
        """git writes the clone in a folder beside it; the finished clone is renamed into place."""
        mod = _mod()
        real = mod._git
        during = []

        def watch(cwd, *args, **kw):
            if "clone" in args:
                during.append((os.path.lexists(env.clone), Path(args[-1]).parent.parent == env.clone.parent))
            return real(cwd, *args, **kw)

        monkeypatch.setattr(mod, "_git", watch)
        out = _clone_v2(env)
        assert (out["status"], out["created"]) == ("ok", True), out
        assert during == [(False, True)]
        assert _g(env.clone, "rev-parse", "HEAD") == env.sha("v2")
        assert _g(env.clone, "status", "--porcelain") == "?? .skf-workspace.lock"
        assert [p.name for p in env.clone.parent.iterdir()] == ["lib"]

    @pytest.mark.parametrize("theirs", ["empty", "begun"])
    def test_clone_another_run_made_meanwhile_is_left_alone(self, env, monkeypatch, theirs):
        """Another run's clone took the place while this one cloned: only this call's folder goes.

        `empty` is the instant after that run's git made the folder, which
        os.rename would replace on POSIX.
        """
        mod = _mod()
        real = mod._git

        def race(cwd, *args, **kw):
            if "clone" in args:
                env.clone.mkdir(parents=True)
                if theirs == "begun":
                    (env.clone / "theirs.txt").write_bytes(b"theirs\n")
            return real(cwd, *args, **kw)

        monkeypatch.setattr(mod, "_git", race)
        out = _clone_v2(env)
        assert (out["status"], out["skip_reason"], out["created"]) == ("skipped", "clone-failed", False), out
        assert any("another run created" in w for w in out["warnings"]), out["warnings"]
        assert [p.name for p in env.clone.iterdir()] == ([] if theirs == "empty" else ["theirs.txt"])
        assert [p.name for p in env.clone.parent.iterdir()] == ["lib"]

    @pytest.mark.parametrize("how", ["unreachable", "killed"])
    def test_failed_clone_leaves_nothing_behind(self, env, monkeypatch, how):
        """A clone git gave up on, or one the time limit killed half way, leaves no folder."""
        mod = _mod()
        if how == "unreachable":
            env.unreachable()
        else:
            real = mod._git

            def killed(cwd, *args, **kw):
                if "clone" not in args:
                    return real(cwd, *args, **kw)
                _write(Path(args[-1]) / ".git" / "objects" / "pack" / "tmp_pack_x", "partial\n")
                return mod.KILLED, b"", "timeout"

            monkeypatch.setattr(mod, "_git", killed)
        out = _clone_v2(env)
        assert (out["status"], out["skip_reason"], out["created"]) == ("skipped", "clone-failed", False), out
        assert not os.path.lexists(env.clone)
        assert list(env.clone.parent.iterdir()) == []

    def test_time_limit_leaves_clone_and_says_so(self, env):
        m3 = env.sha("main")
        env.clone_at("HEAD")
        m4 = env.push_m4()
        tree = _m4_tree(env, m3)
        r = _advance(env, "--timeout", "0", target=m4, expect=m3, tree=tree)
        assert r.rc == 0, r.stderr
        assert r.json["status"] == "skipped" and r.json["skip_reason"] == "timed-out", r.json
        assert r.json["head_sha"] == m3
        assert any("time limit" in w for w in r.json["warnings"])
        assert _g(env.clone, "rev-parse", "HEAD") == m3
        r = _advance(env, "--timeout", "15", target=m4, expect=m3, tree=tree)
        assert r.json["status"] == "skipped" and r.json["skip_reason"] == "timed-out", r.json
        has_m4 = subprocess.run(["git", "-C", str(env.clone), "cat-file", "-e", f"{m4}^{{commit}}"],
                                capture_output=True, env=_env(), stdin=subprocess.DEVNULL)
        assert has_m4.returncode != 0, "a fetch started in the shared clone without the local reserve"
        r = _advance(env, "--timeout", "40", target=m4, expect=m3, tree=tree)
        assert r.json["status"] == "advanced", r.json

    @pytest.mark.skipif(os.name == "nt", reason="the slow filter is a POSIX shell script")
    @pytest.mark.parametrize("stop", ["sigterm", "forced"])
    def test_checkout_stopped_part_way_leaves_no_lock_or_ref(self, env, monkeypatch, limit_from, stop):
        """The limit stops the checkout in the clone: no index.lock or refs/skf/advance stays behind.

        A smudge filter stands in for a slow checkout (git-lfs, a large diff
        on a slow disk), and the checkout gets 1 s from the start of that
        filter, however long the calls before it took. `forced` stops git the way taskkill /F does on
        Windows, so git cannot remove its own index.lock.
        """
        mod = _mod()
        m3 = env.sha("main")
        env.clone_at("HEAD")
        slow, begun = env.tmp_path / "slow-smudge", env.tmp_path / "smudge-begun"
        _write(slow, '#!/bin/sh\nif [ -n "$SKF_TEST_SLOW_SMUDGE" ]; then echo x > "$SKF_TEST_SLOW_SMUDGE"; sleep 30; fi\n'
                     'exec cat\n')
        os.chmod(slow, 0o755)
        with env.gitconfig.open("ab") as fh:
            fh.write(f'[filter "slow"]\n\tsmudge = {_config_value(slow)}\n'.encode("utf-8"))
        target = env.push({".gitattributes": "*.bin filter=slow\n", "data.bin": "payload\n",
                           "src/core.py": "def a(): pass\n"}, "slow")
        tree = _m4_tree(env, m3)
        monkeypatch.setenv("SKF_TEST_SLOW_SMUDGE", str(begun))
        limit_from(begun)
        real = mod._git

        def one_second_for_the_checkout(cwd, *args, **kw):
            if "checkout" in args:
                monkeypatch.setattr(mod, "_deadline", time.monotonic() + mod.FINAL_READ_SEC + 1)
            return real(cwd, *args, **kw)

        monkeypatch.setattr(mod, "_git", one_second_for_the_checkout)
        if stop == "forced":
            def forced(proc, windows=False):
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
                return True

            monkeypatch.setattr(mod, "_stop", forced)
        out = mod.advance(_args("advance", "--clone", str(env.clone), "--source-repo", URL, "--target", target,
                                "--expect-commit", m3, "--tree", tree, "--drift-helper", str(DRIFT)))
        assert out["status"] == "skipped" and out["skip_reason"] == "checkout-interrupted", out
        assert out["head_sha"] == m3 and _g(env.clone, "rev-parse", "HEAD") == m3
        assert not os.path.lexists(env.clone / ".git" / "index.lock")
        assert _g(env.clone, "for-each-ref", "refs/skf") == ""
        finish = [w for w in out["warnings"] if "checkout --force --detach" in w]
        assert len(finish) == 1, out["warnings"]
        monkeypatch.delenv("SKF_TEST_SLOW_SMUDGE")
        # No ref keeps the target in the clone any more, so a gc may prune it before the user acts.
        _g(env.clone, "gc", "--quiet", "--prune=now")
        pruned = subprocess.run(["git", "-C", str(env.clone), "cat-file", "-e", f"{target}^{{commit}}"],
                                capture_output=True, env=_env(), stdin=subprocess.DEVNULL)
        assert pruned.returncode != 0, "the gc left the target commit in the clone"
        commands = finish[0][finish[0].index("these commands finish it: ") + len("these commands finish it: "):]
        fetch, checkout = commands.split(" and then ")
        assert shlex.split(fetch)[3:] == ["fetch", "--depth", "1", "origin", target], fetch
        for command in (fetch, checkout):
            subprocess.run(shlex.split(command), check=True, capture_output=True, env=_env(),
                           stdin=subprocess.DEVNULL)
        assert _g(env.clone, "rev-parse", "HEAD") == target
        assert _g(env.clone, "status", "--porcelain") == "?? .skf-workspace.lock"

    @pytest.mark.parametrize("spent", [False, True], ids=["time-left", "time-spent"])
    @pytest.mark.parametrize("with_tree", [True, False], ids=["from-tree", "from-remote"])
    def test_fetch_stopped_by_the_limit_leaves_no_lock_or_ref(self, env, monkeypatch, with_tree, spent):
        """git holds .git/shallow.lock through a --depth fetch; a forced stop leaves it.

        `time-spent`: the stop used up the limit, so no limited call can
        start afterwards and the ref must still go.
        """
        mod = _mod()
        m3 = env.sha("main")
        env.clone_at("HEAD")
        m4 = env.push_m4()
        tree = _m4_tree(env, m3)
        real = mod._git
        lock = env.clone / ".git" / "shallow.lock"

        def stopped_fetch(cwd, *args, **kw):
            # Only a fetch the limit lets start gets stopped; the others never start.
            if "fetch" in args and Path(cwd) == env.clone and mod._cap(1.0, kw.get("network", False)) is not None:
                real(cwd, "update-ref", mod.ADVANCE_REF, m3)
                lock.write_bytes(b"")
                if spent:
                    monkeypatch.setattr(mod, "_deadline", time.monotonic() + 1)
                return mod.KILLED, b"", "timeout"
            return real(cwd, *args, **kw)

        monkeypatch.setattr(mod, "_git", stopped_fetch)
        argv = ["advance", "--clone", str(env.clone), "--source-repo", URL, "--target", m4,
                "--expect-commit", m3, "--drift-helper", str(DRIFT)]
        out = mod.advance(_args(*argv, *(["--tree", tree] if with_tree else [])))
        assert out["skip_reason"] == ("timed-out" if spent else "target-missing"), out
        assert not os.path.lexists(lock)
        assert _g(env.clone, "for-each-ref", "refs/skf") == ""
        assert _g(env.clone, "rev-parse", "HEAD") == m3

    def test_checkout_stopped_after_it_finished_is_advanced(self, env, monkeypatch):
        """git moves HEAD last, so a clone at the target after a stop holds the whole checkout."""
        mod = _mod()
        m3 = env.sha("main")
        env.clone_at("HEAD")
        m4 = env.push_m4()
        tree = _m4_tree(env, m3)
        real = mod._git

        def finished_then_stopped(cwd, *args, **kw):
            res = real(cwd, *args, **kw)
            return (mod.STOPPED, b"", "timeout") if "checkout" in args else res

        monkeypatch.setattr(mod, "_git", finished_then_stopped)
        out = mod.advance(_args("advance", "--clone", str(env.clone), "--source-repo", URL, "--target", m4,
                                "--expect-commit", m3, "--tree", tree, "--drift-helper", str(DRIFT)))
        assert out["status"] == "advanced" and out["head_sha"] == m4, out
        assert not [w for w in out["warnings"] if "checkout --force" in w]

    def test_lock_left_by_another_git_is_kept(self, tmp_path):
        """Only a call the limit killed left the lock: one that never started, failed or ended on SIGTERM did not."""
        mod = _mod()
        git_dir = tmp_path / ".git"
        git_dir.mkdir()
        lock = git_dir / "index.lock"
        lock.write_bytes(b"")
        warnings = []
        # STOPPED: SIGTERM let the stopped git remove its lock, so this one is another git's.
        for res in (None, (-1, b"", "timeout"), (128, b"", "fatal: Unable to create 'index.lock': File exists."),
                    (mod.STOPPED, b"", "timeout")):
            mod._clear_lock(tmp_path, res, "index.lock", warnings)
            assert lock.is_file(), res
        mod._clear_lock(tmp_path, (mod.KILLED, b"", "timeout"), "index.lock", warnings)
        assert not lock.exists() and warnings == []

    def test_limit_spent_after_the_fetch_leaves_no_ref(self, env, monkeypatch):
        """The fetch wrote refs/skf/advance, then too little time is left to start the checkout."""
        mod = _mod()
        m3 = env.sha("main")
        env.clone_at("HEAD")
        m4 = env.push_m4()
        tree = _m4_tree(env, m3)
        real = mod._git

        def fetch_then_spend(cwd, *args, **kw):
            res = real(cwd, *args, **kw)
            if "fetch" in args and Path(cwd) == env.clone:
                assert _g(env.clone, "for-each-ref", "refs/skf") != ""
                # Local calls may still start; a network call or the checkout may not.
                monkeypatch.setattr(mod, "_deadline", time.monotonic()
                                    + (mod.FINAL_READ_SEC + mod.NETWORK_RESERVE_SEC) / 2)
            return res

        monkeypatch.setattr(mod, "_git", fetch_then_spend)
        out = mod.advance(_args("advance", "--clone", str(env.clone), "--source-repo", URL, "--target", m4,
                                "--expect-commit", m3, "--tree", tree, "--drift-helper", str(DRIFT)))
        assert out["skip_reason"] == "timed-out", out
        assert _g(env.clone, "for-each-ref", "refs/skf") == ""
        assert _g(env.clone, "rev-parse", "HEAD") == m3

    @pytest.mark.parametrize("given", ["tree", "run-folder"])
    def test_takes_target_from_tree_offline(self, env, given):
        """--tree takes the run folder too: an agent binds it, since changed-files.json sits there."""
        m3 = env.sha("main")
        env.clone_at("HEAD")
        m4 = env.push_m4()
        tree = _m4_tree(env, m3)
        env.unreachable()
        r = _advance(env, target=m4, expect=m3, tree=tree if given == "tree" else str(Path(tree).parent))
        assert r.json["status"] == "advanced", r.json
        assert _g(env.clone, "rev-parse", "HEAD") == m4

    def test_never_forces(self, env):
        m3 = env.sha("main")
        env.clone_at("HEAD")
        m4 = env.push_m4()
        tree = _m4_tree(env, m3)
        _write(env.clone / "src" / "core2.py", "mine\n")
        r = _advance(env, target=m4, expect=m3, tree=tree)
        assert r.json["status"] == "skipped" and r.json["skip_reason"] == "checkout-failed"
        assert (env.clone / "src" / "core2.py").read_text(encoding="utf-8") == "mine\n"
        assert _g(env.clone, "rev-parse", "HEAD") == m3

    def test_missing_drift_helper_is_unverified(self, env):
        m3 = env.sha("main")
        env.clone_at("HEAD")
        m4 = env.push_m4()
        r = _advance(env, target=m4, expect=m3, drift=False)
        assert r.json["skip_reason"] == "head-unverified"
        r = _advance(env, "--drift-helper", str(env.tmp_path / "nope.py"), target=m4, expect=m3, drift=False)
        assert r.json["skip_reason"] == "head-unverified"
        assert _g(env.clone, "rev-parse", "HEAD") == m3

    def test_drift_helper_usage_exit_2_is_not_mismatch(self, env):
        m3 = env.sha("main")
        env.clone_at("HEAD")
        m4 = env.push_m4()
        stub = env.tmp_path / "stub.py"
        stub.write_bytes(b"import sys\nsys.exit(2)\n")
        r = _advance(env, "--drift-helper", str(stub), target=m4, expect=m3, drift=False)
        assert r.json["skip_reason"] == "head-unverified"

    def test_invalid_target_and_foreign_clone(self, env):
        env.clone_at("v2")
        r = _advance(env, target="abc", expect=env.sha("v2"))
        assert r.json["skip_reason"] == "invalid-target"
        _g(env.clone, "remote", "set-url", "origin", "https://github.com/other/thing")
        r = _advance(env, target=env.sha("v1"), expect=env.sha("v2"))
        assert r.json["skip_reason"] == "not-a-clone"


# --------------------------------------------------------------------------
# close
# --------------------------------------------------------------------------


class TestClose:
    def test_removes_run_folder(self, env):
        env.clone_at("v2")
        r = env.open(pin=env.sha("v2"))
        run = Path(r.json["tree"]).parent
        c = env.run("close", "--tree", r.json["tree"])
        assert c.rc == 0 and c.json["status"] == "removed"
        assert not os.path.lexists(run)

    def test_rm_handler_clears_readonly_and_retries(self, tmp_path):
        f = tmp_path / "ro.pack"
        f.write_bytes(b"x")
        os.chmod(f, 0o444)
        seen = []

        def func(p):
            seen.append((p, os.access(p, os.W_OK)))

        _mod()._on_rm_error(func, str(f), None)
        assert seen == [(str(f), True)]

    @pytest.mark.parametrize("path, long", [
        ("C:\\Users\\me\\.skf\\workspace\\trees\\skf-tree-x", "\\\\?\\C:\\Users\\me\\.skf\\workspace\\trees\\skf-tree-x"),
        ("\\\\server\\share\\trees\\skf-tree-x", "\\\\?\\UNC\\server\\share\\trees\\skf-tree-x"),
        ("\\\\?\\C:\\trees\\skf-tree-x", "\\\\?\\C:\\trees\\skf-tree-x"),
    ])
    def test_long_path_forms(self, path, long):
        assert _mod()._long_path(path) == long

    def test_windows_removal_goes_through_the_long_path(self, tmp_path, monkeypatch):
        """Past MAX_PATH, where Windows long paths are off, only the `\\\\?\\` form removes the deep files
        a core.longpaths checkout wrote, so close and the seven-day sweep would leave them for good."""
        mod = _mod()
        run = tmp_path / "skf-tree-20260101T000000Z-aaaaaaaa"
        _write(run / "lib" / "f.txt", "x\n")
        seen = []
        monkeypatch.setattr(mod.shutil, "rmtree", lambda target, **kw: seen.append(target))
        mod._rmtree(run, windows=True)
        assert seen == [mod._long_path(os.path.abspath(run))] and seen[0].startswith("\\\\?\\")
        mod._rmtree(run, windows=False)
        assert seen[1] == run
        monkeypatch.undo()
        assert mod._rmtree(run) and not os.path.lexists(run)

    @pytest.mark.skipif(os.name != "nt", reason="MAX_PATH is Windows'")
    def test_removes_files_past_max_path(self, tmp_path):
        run = tmp_path / "skf-tree-20260101T000000Z-aaaaaaaa"
        deep = _mod()._long_path(os.path.abspath(run / "lib" / ("d" * 120) / ("e" * 120) / ("f" * 40)))
        os.makedirs(deep)
        with open(os.path.join(deep, "g.txt"), "wb") as fh:
            fh.write(b"x")
        assert _mod()._rmtree(run) and not os.path.lexists(run)

    def test_refuses_foreign_paths(self, env):
        def record(run: Path, tree: str) -> None:
            run.mkdir(parents=True)
            (run / "lib").mkdir()
            (run / "run.json").write_bytes(json.dumps({"tool": "skf-source-tree", "tree": tree}).encode("utf-8"))

        plain = env.tmp_path / "plain"
        record(plain, str(plain / "lib"))
        bare = env.tmp_path / "skf-tree-20260101T000000Z-aaaaaaaa"
        bare.mkdir()
        (bare / "lib").mkdir()
        other = env.tmp_path / "skf-tree-20260101T000000Z-bbbbbbbb"
        record(other, str(env.tmp_path / "elsewhere" / "lib"))
        cases = [plain, bare, other]
        real = env.tmp_path / "real-run"
        link = env.tmp_path / "skf-tree-20260101T000000Z-cccccccc"
        record(real, str(link / "lib"))
        try:
            os.symlink(real, link, target_is_directory=True)
            cases.append(link)
        except (OSError, NotImplementedError):
            pass
        for run in cases:
            c = env.run("close", "--tree", str(run / "lib"))
            assert c.rc == 0 and c.json["status"] == "refused", (run, c.json)
            assert (run / "lib").is_dir()
        assert (real / "run.json").is_file()

    def test_missing_is_missing(self, env):
        env.clone_at("v2")
        r = env.open(pin=env.sha("v2"))
        assert env.run("close", "--tree", r.json["tree"]).json["status"] == "removed"
        c = env.run("close", "--tree", r.json["tree"])
        assert c.rc == 0 and c.json["status"] == "missing"
        c = env.run("close", "--tree", str(Path(r.json["tree"]).parent))
        assert c.rc == 0 and c.json["status"] == "missing"

    def test_takes_the_run_folder(self, env):
        """A live run bound the run folder, where changed-files.json sits, and close refused it."""
        env.clone_at("v2")
        r = env.open(pin=env.sha("v2"))
        run = Path(r.json["tree"]).parent
        assert (run / "changed-files.json").is_file()
        c = env.run("close", "--tree", f"{run}{os.sep}")
        assert c.rc == 0 and c.json["status"] == "removed", c.json
        assert not os.path.lexists(run)

    def test_refuses_a_run_folder_whose_record_is_not_its_own(self, env):
        trees = env.ws / "trees"
        cases = {
            "skf-tree-20260101T000000Z-aaaaaaaa": {"tool": "skf-source-tree", "tree": str(env.tmp_path / "x" / "lib")},
            "skf-tree-20260101T000000Z-bbbbbbbb": {"tool": "other", "tree": None},
            "skf-tree-20260101T000000Z-cccccccc": None,
        }
        for name, record in cases.items():
            run = trees / name
            (run / "lib").mkdir(parents=True)
            if record is not None:
                if record["tree"] is None:
                    record["tree"] = str(run / "lib")
                (run / "run.json").write_bytes(json.dumps(record).encode("utf-8"))
            c = env.run("close", "--tree", str(run))
            assert c.rc == 0 and c.json["status"] == "refused", (name, c.json)
            assert (run / "lib").is_dir()


# --------------------------------------------------------------------------
# resolve
# --------------------------------------------------------------------------


def _resolve(env, *extra: str):
    return env.run("resolve", "--source-repo", URL, *extra)


def _tag(env, *names: str, at: str = "main") -> None:
    """Create lightweight tags in the upstream at `at` (a ref or commit)."""
    for name in names:
        _g(env.bare, "tag", name, at)


@pytest.fixture
def github(env, monkeypatch, capsys):
    """Run ref in this process, with a GitHub that answers for the fixture's upstream: a function from the flags to
    (exit code, JSON), with the paths asked for in `asked`, the seconds each may take in `seconds` and the answers to give
    instead, by path, in `said`. Like GitHub, `git/trees` takes any name git can read, and `git/matching-refs` gives every
    ref that starts with a name. ref needs no git, so running one is an error."""
    mod = _mod()
    probe = mod._github_probe()
    run = SimpleNamespace(asked=[], seconds={}, said={}, probe=probe)

    def gh(*args):
        path = args[-1]
        run.asked.append(path.removeprefix("repos/acme/lib"))
        run.seconds[run.asked[-1]] = probe._budget()
        if path in run.said:
            return run.said[path]
        if path == "repos/acme/lib":
            return "ok", "{}", ""
        if path.startswith("repos/acme/lib/git/matching-refs/"):
            name = "refs/" + unquote(path.removeprefix("repos/acme/lib/git/matching-refs/"))
            refs = _g(env.bare, "for-each-ref", "--format=%(refname)").splitlines()
            return "ok", json.dumps([{"ref": ref, "object": {}} for ref in refs if ref.startswith(name)]), ""
        if path == "repos/acme/lib/tags?per_page=100":
            names = _g(env.bare, "tag").splitlines()
            return "ok", json.dumps([{"name": name, "commit": {"sha": env.sha(name)}} for name in names]), ""
        ref = unquote(path.removeprefix("repos/acme/lib/git/trees/"))
        assert "?" not in ref, f"a whole listing was asked for: {path}"
        found = subprocess.run(["git", "-C", str(env.bare), "rev-parse", "--quiet", "--verify", f"{ref}^{{commit}}"],
                               capture_output=True, env=_env()).returncode == 0
        return ("ok", json.dumps({"tree": []}), "") if found else ("not-found", "", "gh: Not Found (HTTP 404)")

    def unexpected(*args):
        raise AssertionError(f"asked another probe: {args}")

    monkeypatch.setattr(probe, "_gh", gh)
    monkeypatch.setattr(probe, "_api", unexpected)
    monkeypatch.setattr(probe, "_git", unexpected)
    monkeypatch.setattr(mod, "_github_probe", lambda: probe)

    def call(*flags: str, repo: str | None = URL):
        run.asked.clear()
        with monkeypatch.context() as only:
            only.setattr(mod, "_git", unexpected)
            code = mod.main(["ref", *([] if repo is None else ["--source-repo", repo]), *flags])
        return code, json.loads(capsys.readouterr().out)

    run.call = call
    return run


class TestRef:
    """ref: what resolve would read, found through GitHub."""

    @pytest.mark.parametrize("flags", [
        (),
        ("--target-ref", "v1"),
        ("--target-ref", "main"),
        ("--target-ref", "topic/x"),
        ("--target-ref", "hEaD", "--version", "1"),
        ("--target-ref", "null", "--version", "none"),
        ("--target-ref", "gone"),
        ("--target-ref", "gone", "--version", "1"),
        ("--target-ref", "gone", "--version", "8.0.0", "--implicit"),
        ("--target-ref", "no such ref"),
        # GitHub's own API reads these. resolve does not: no tag and no branch has the name.
        ("--target-ref", "tags/v1"),
        ("--target-ref", "heads/main", "--version", "1"),
        ("--target-ref", "refs/tags/v1"),
        ("--target-ref", "refs/heads/main"),
        ("--target-ref", "@", "--version", "2", "--implicit"),
        ("--target-ref", "SHORT"),
        ("--target-ref", "v"),
        ("--target-ref", "v1..v2"),
        ("--target-ref", "both"),
        ("--version", "2", "--implicit"),
        ("--version", "v2", "--name", "lib"),
        ("--version", "7.0.0", "--name", "lib"),
        ("--version", "6.0.0", "--name", "lib"),
        ("--version", "3.0.0", "--name", "lib"),
        ("--version", "3.0.0", "--name", "lib", "--implicit"),
        ("--version", "4.0.0"),
        ("--version", "8.0.0"),
        ("--version", "not-a-version"),
    ])
    def test_picks_the_ref_resolve_picks(self, env, github, flags):
        """One rule for both: the same ref, the same record and the same warnings, with more than a page of the probe's
        own output of newer tags."""
        _tag(env, "@acme/lib@3.0.0", "4.0.0", "v4.0.0", "lib/v7.0.0", "lib-v7.0.0", "@acme/lib@7.0.0", "@zed/lib@6.0.0", "both")
        _tag(env, *(f"v9.{minor}.0" for minor in range(25)))
        _g(env.bare, "branch", "topic/x", "v1")
        _g(env.bare, "branch", "both", "v1")
        flags = [env.sha("v1")[:8] if flag == "SHORT" else flag for flag in flags]
        code, found = github.call(*flags)
        read = _resolve(env, *flags).json
        assert (code, found["source_ref"], found["tag_resolution"]) == (0, read["source_ref"], read["tag_resolution"])
        assert found["warnings"] == read["warnings"]
        assert found["status"] == {"ready": "found", "ambiguous": "ambiguous"}[read["status"]]
        assert found["message"] == (read["message"] and read["message"].replace("Run resolve again", "Run ref again"))

    def test_a_commit_is_looked_up_in_lower_case(self, env, github):
        code, found = github.call("--target-ref", env.sha("v1").upper())
        assert (code, found["source_ref"], found["via"]) == (0, env.sha("v1"), "gh")
        code, found = github.call("--target-ref", "a" * 40, "--version", "1")
        assert (found["source_ref"], found["tag_resolution"]["status"], found["via"]) == ("v1", "matched", "gh")
        assert any("target_ref" in w and "falling back to version matching" in w for w in found["warnings"])

    def test_head_and_nothing_given_ask_github_nothing(self, env, github):
        for flags in ((), ("--target-ref", "HEAD"), ("--target-ref", "hEaD")):
            code, found = github.call(*flags)
            assert (code, found["source_ref"], found["via"], github.asked) == (0, "HEAD", None, [])

    @pytest.mark.parametrize("ref", ["@", "v1..v2", "a/../../../../acme/other", "v1.", "x.lock", "no such ref"])
    def test_a_name_no_ref_can_have_is_not_asked_for(self, github, ref):
        """Nor a version that would give one: the tag list alone answers for it."""
        assert github.call("--target-ref", ref)[1]["tag_resolution"]["reason"] == "target-ref-not-found"
        assert github.asked == []
        github.call("--version", f"{ref}..")
        assert github.asked == ["/tags?per_page=100"]

    @pytest.mark.parametrize("flags, paths, wanted, requested", [
        (("--target-ref", "v1", "--version", "2"), ["git/matching-refs/tags/v1"], "the ref v1", "v1"),
        (("--target-ref", "main"), ["git/matching-refs/heads/main"], "the ref main", "main"),
        (("--target-ref", "b" * 40), ["git/trees/" + "b" * 40], "the ref " + "b" * 40, "b" * 40),
        (("--version", "5"), ["git/matching-refs/tags/5", "tags?per_page=100"], "a tag of version 5", "5"),
    ])
    @pytest.mark.parametrize("result, says", [("network", "Could not reach GitHub to read acme/lib"),
                                              ("forbidden", "GitHub refused access to acme/lib")])
    def test_no_answer_reads_head_and_names_the_ref_wanted(self, github, monkeypatch, flags, paths, wanted, requested, result, says):
        """GitHub that does not answer, or refuses to (HTTP 403), is no proof that the ref is missing: the run is told, and
        reads HEAD."""
        github.said.update({f"repos/acme/lib/{path}": (result, "", "gh: no") for path in paths})
        monkeypatch.setattr(github.probe, "_api", lambda path: ("network", "", "no network"))
        monkeypatch.setattr(github.probe, "_git", lambda *args: ("network", "", "no network"))
        code, found = github.call(*flags)
        assert (code, found["status"], found["source_ref"], found["via"]) == (3, "unavailable", "HEAD", None)
        record = found["tag_resolution"]
        assert (record["status"], record["reason"], record["requested"]) == ("fallback-head", "not-read", requested)
        assert found["warnings"] == [f"GitHub did not say whether {URL} has {wanted}; reading HEAD, the default branch"]
        assert found["message"].startswith(says)

    @pytest.mark.parametrize("flags, path", [(("--target-ref", "v1", "--version", "2"), "git/matching-refs/tags/v1"),
                                             (("--target-ref", "b" * 40, "--version", "2"), "git/trees/" + "b" * 40)])
    def test_a_repository_github_does_not_show_is_no_proof_either(self, github, monkeypatch, flags, path):
        """Its 404 says nothing about the ref, so the run does not go on to the version as if the ref were missing."""
        github.said.update({f"repos/acme/lib/{path}": ("not-found", "", "gh: Not Found (HTTP 404)"),
                            "repos/acme/lib": ("not-found", "", "gh: Not Found (HTTP 404)"),
                            "users/acme": ("ok", "{}", ""), "user": ("ok", '{"login": "me"}', "")})
        monkeypatch.setattr(github.probe, "_git", lambda *args: ("not-found", "", "remote: Repository not found."))
        code, found = github.call(*flags)
        assert (code, found["status"], found["source_ref"], found["tag_resolution"]["reason"]) == (3, "unavailable", "HEAD", "not-read")
        assert "does not resolve" not in found["warnings"][0] and found["message"].startswith("acme/lib was not found")

    @pytest.mark.parametrize("flags", [("--version", "5", "--implicit"), ("--version", "5")])
    @pytest.mark.parametrize("result", ["timeout", "network"])
    def test_a_version_with_no_name_on_github_has_no_tag_without_the_list_too(self, github, monkeypatch, flags, result):
        """GitHub answered for every name its tag can have. Only the nearest tags are not known then."""
        github.said["repos/acme/lib/tags?per_page=100"] = (result, "", "gh gave no list")
        monkeypatch.setattr(github.probe, "_git", lambda *args: ("missing", "", "git is not installed"))
        code, found = github.call(*flags)
        assert (code, found["status"], found["source_ref"], found["via"], found["message"]) == (0, "found", "HEAD", "gh", None)
        record = found["tag_resolution"]
        assert (record["status"], record["reason"], record["nearest"]) == ("fallback-head", "no-matching-tag", [])
        assert found["warnings"] == [
            f"no tag of {URL} matches version 5; reading HEAD, the default branch (the tag list could not be read, so the "
            "nearest tags are not known: gh gave no list; git is not installed)"]

    @pytest.mark.parametrize("result, says", [("missing", "git is not installed"), ("auth-required", "fatal: could not read Username")])
    def test_a_scoped_tag_that_could_match_is_not_read_without_the_list(self, github, monkeypatch, result, says):
        """No call by name can ask for `@<any scope>/lib@5`. GitHub answered for the repository through its API, so the
        message does not call it private: it names what kept the list from being read, and no other failed call."""
        github.said["users/acme"] = ("network", "", "HTTP 500 from users/acme")
        there = github.probe._gh
        monkeypatch.setattr(github.probe, "_gh", lambda *args: ("missing", "", "gh is not installed"))
        monkeypatch.setattr(github.probe, "_api", there)
        monkeypatch.setattr(github.probe, "_git", lambda *args: (result, "", says))
        code, found = github.call("--version", "5", "--name", "lib")
        assert (code, found["status"], found["source_ref"], found["tag_resolution"]["reason"]) == (3, "unavailable", "HEAD", "not-read")
        assert found["warnings"] == [f"GitHub did not say whether {URL} has a tag of version 5; reading HEAD, the default branch"]
        assert found["message"] == (f"GitHub answered for {URL}, but its tag list could not be read (gh is not installed; "
                                    f"{says}).")

    @pytest.mark.parametrize("listed, candidates", [("", ["v2"]), ("[]", ["v2"]),
                                                    ('[{"name": "@acme/lib@2"}, {"name": "v2"}]', ["v2", "@acme/lib@2"])])
    def test_a_list_adds_to_the_names_found(self, github, listed, candidates):
        """A tag GitHub has just confirmed by name stays one when the list leaves it out."""
        github.said["repos/acme/lib/tags?per_page=100"] = ("ok", listed, "")
        code, found = github.call("--version", "2", "--name", "lib")
        assert (code, found["tag_resolution"]["candidates"], found["warnings"]) == (0, candidates, [])
        assert found["source_ref"] == ("v2" if len(candidates) == 1 else None)

    @pytest.mark.parametrize("result, asked", [("timeout", ["/git/matching-refs/tags/3.0.0"]),
                                               ("network", ["/git/matching-refs/tags/3.0.0", "/tags?per_page=100"])])
    def test_a_gh_that_has_just_hung_is_not_asked_for_the_list(self, env, github, monkeypatch, result, asked):
        """It would take all the time that is left, and git can read the list in that time."""
        _tag(env, "@acme/lib@3.0.0")
        there, seconds = github.probe._gh, []

        def by_name(path):
            answer = there(path)
            github.asked.pop()
            return answer

        def git(*args):
            seconds.append(github.probe._budget())
            return "ok", "".join(f"{env.sha(tag)}\trefs/tags/{tag}\n" for tag in _g(env.bare, "tag").splitlines()), ""

        monkeypatch.setattr(github.probe, "_gh", lambda *args: (there(*args), (result, "", "gh gave no answer"))[1])
        monkeypatch.setattr(github.probe, "_api", by_name)
        monkeypatch.setattr(github.probe, "_git", git)
        code, found = github.call("--version", "3.0.0", "--name", "lib")
        assert (code, found["source_ref"], found["via"], found["warnings"]) == (0, "@acme/lib@3.0.0", "git", [])
        assert github.asked == asked and 80 < seconds[0] <= 100

    def test_a_version_found_by_name_needs_no_tag_list(self, github):
        """Every name an implicit version can have was asked for, so the list can add none."""
        for flags in (("--version", "2", "--implicit"), ("--version", "2")):
            code, found = github.call(*flags)
            assert (code, found["source_ref"], found["via"], found["warnings"]) == (0, "v2", "gh", [])
            assert github.asked == ["/git/matching-refs/tags/2", "/git/matching-refs/tags/v2"]

    @pytest.mark.parametrize("tags, source_ref, candidates", [
        (["lib/v3.0.0"], "lib/v3.0.0", ["lib/v3.0.0"]),
        (["lib/v3.0.0", "@acme/lib@3.0.0"], "lib/v3.0.0", ["lib/v3.0.0"]),
        (["lib@3.0.0", "lib-v3.0.0"], None, ["lib@3.0.0", "lib-v3.0.0"]),
    ])
    def test_the_names_found_decide_when_the_list_is_not_read_to_its_end(self, env, github, monkeypatch, tags, source_ref, candidates):
        """A scoped tag can match too, and only the list has it: the run is told that it was not read whole."""
        _tag(env, *tags)
        github.said["repos/acme/lib/tags?per_page=100"] = ("timeout", "", "gh did not answer within 90 seconds")
        monkeypatch.setattr(github.probe, "_git", lambda *args: ("timeout", "", "no time was left to run git"))
        code, found = github.call("--version", "3.0.0", "--name", "lib")
        assert (code, found["source_ref"], found["tag_resolution"]["candidates"], found["via"]) == (0, source_ref, candidates, "gh")
        assert found["status"] == ("found" if source_ref else "ambiguous")
        assert found["warnings"] == [f"the tag list of {URL} was not read to its end; version 3.0.0 was looked up by name "
                                     f"({', '.join(candidates)}), and another tag can match it too"]

    def test_the_names_found_before_a_call_failed_decide_too(self, env, github, monkeypatch):
        _tag(env, "3.0.0")
        github.said["repos/acme/lib/git/matching-refs/tags/v3.0.0"] = ("timeout", "", "gh did not answer")
        github.said["repos/acme/lib/tags?per_page=100"] = ("timeout", "", "gh did not answer")
        monkeypatch.setattr(github.probe, "_api", lambda path: ("timeout", "", "no answer"))
        monkeypatch.setattr(github.probe, "_git", lambda *args: ("timeout", "", "no answer"))
        code, found = github.call("--version", "3.0.0", "--implicit")
        assert (code, found["source_ref"], found["via"], len(found["warnings"])) == (0, "3.0.0", "gh", 1)

    @pytest.mark.parametrize("flags, limit", [(("--timeout", "90"), 90), ((), 100)])
    def test_the_tag_list_gets_the_time_that_is_left(self, github, flags, limit):
        """One name gets 20 seconds at most. A list of thousands of tags needs more than that, and the step's command
        names no time limit of its own."""
        github.call("--version", "5", *flags)
        assert limit - 10 < github.seconds["/tags?per_page=100"] <= limit
        assert github.seconds["/git/matching-refs/tags/5"] == github.seconds["/git/matching-refs/tags/v5"] == 20

    def test_a_time_limit_an_earlier_test_left_reaches_no_other(self, request):
        """The check of a name below asks git, which an old limit gives no time: every name was wrong then."""
        mod = _mod()
        mod._start_clock(0)
        assert not mod._ref_ok("v1")
        with _own_clock():
            assert mod._ref_ok("v1")
            mod._start_clock(0)
        assert mod._ref_ok("v1")
        assert "own_clock" in request.fixturenames

    @pytest.mark.parametrize("ref", ["v1", "a/b", "a.b", "a@b", "@a/b@1", "a-", "a/-b", "@", "a..b", "a//b", "a/", "a.", "a/.b", "a.lock",
                                     "a.lock/b", "a.b/c.d", ".a", "-a", "a b", "a~1", "a^", "a:b", "", "a./b", "a/b.lock"])
    def test_a_name_is_checked_without_git_as_git_checks_it(self, ref):
        assert _mod()._ref_ok_without_git(ref) == _mod()._ref_ok(ref)

    @pytest.mark.parametrize("repo", ["https://gitlab.com/acme/lib", "git@git.example.com:acme/lib.git"])
    def test_another_host_is_skipped_and_never_asked_for(self, github, repo):
        """GitHub's repository of that name is another one."""
        code, found = github.call("--target-ref", "v1", repo=repo)
        assert (code, found["status"], found["skip_reason"], found["source_ref"]) == (0, "skipped", "not-github", None)
        assert github.asked == []

    @pytest.mark.parametrize("fields, ref, mode", [
        ("target_ref: v1\nversion: 2", "v1", None),
        ("target_ref: null\ntarget_version: 3.0.0\nversion: 2", "lib/v3.0.0", "explicit"),
        ("version: 3.0.0", "HEAD", "implicit"),
        ("version: '2'", "v2", "implicit"),
    ])
    def test_reads_the_brief_as_resolve_does(self, env, github, tmp_path, fields, ref, mode):
        _tag(env, "lib/v3.0.0")
        brief = tmp_path / "skill-brief.yaml"
        brief.write_text(f"name: lib\n{fields}\n", encoding="utf-8")
        code, found = github.call("--brief", str(brief))
        assert (code, found["source_ref"], found["tag_resolution"]["mode"]) == (0, ref, mode)

    def test_the_brief_gives_the_repository_too(self, env, github):
        """With the brief alone ref prints what it prints with its repository typed; a chosen tag then replaces the brief's
        ref and version, and nothing else."""
        _tag(env, "@acme/lib@2")
        brief = _brief(env, name="lib", source_repo=URL, target_version="2")
        given = github.call("--brief", brief, repo=None)
        assert given == github.call("--brief", brief)
        assert (given[0], given[1]["status"], given[1]["tag_resolution"]["candidates"]) == (0, "ambiguous", ["v2", "@acme/lib@2"])
        for chosen in ("v2", "HEAD"):
            code, found = github.call("--brief", brief, "--target-ref", chosen, repo=None)
            assert (code, found["status"], found["source_ref"]) == (0, "found", chosen)
        for repo in ("https://gitlab.com/acme/lib", "./lib", None):
            code, found = github.call("--brief", _brief(env, source_repo=repo, target_ref="v1"), repo=None)
            assert (code, found["status"], found["skip_reason"], github.asked) == (0, "skipped", "not-github", []), repo

    def test_makes_no_tree_and_gives_no_commit(self, env, github):
        """A commit in metadata.json has the drift sentinel ask git for a repository git could not read."""
        _code, found = github.call("--target-ref", "v1")
        assert set(found) == {"status", "skip_reason", "message", "source_ref", "tag_resolution", "via", "warnings"}
        assert _trees(env) == [] and not env.clone.exists()

    def test_the_time_limit_reaches_the_probe(self, github, monkeypatch):
        seen = []
        monkeypatch.setattr(_mod()._github_probe(), "_start_clock", seen.append)
        github.call("--target-ref", "v1", "--timeout", "7")
        assert seen == [7.0]

    def test_without_the_probe_beside_it_ref_is_an_error(self, tmp_path):
        """One line on stderr and exit 1: the step then reads HEAD with its own warning."""
        alone = tmp_path / HELPER.name
        shutil.copy(HELPER, alone)
        ran = subprocess.run([sys.executable, str(alone), "ref", "--source-repo", URL], capture_output=True,
                             encoding="utf-8", stdin=subprocess.DEVNULL)
        assert (ran.returncode, ran.stdout, json.loads(ran.stderr)["status"]) == (1, "", "error")


class TestSplitVersion:
    """Also sorts tags for skf-check-workspace-drift.py upstream and skf-github-probe.py."""

    @pytest.mark.parametrize("name, prefix", [
        ("1.2.3", ""),
        ("v1.2.3", "v"),
        ("V2", "V"),
        ("pkg@1.2.3", "pkg@"),
        ("@scope/pkg@1.2.3", "@scope/pkg@"),
        ("tokio/v1.0.0", "tokio/v"),
        ("tokio-v1.0.0", "tokio-v"),
        ("lib2-v1.0", "lib2-v"),
        ("go1.21.0", "go"),
        ("release-2024.01", "release-"),
        ("v1.0.0-rc1", "v"),
        ("v2.0.0rc1", "v"),
        ("1.0.0+build.5", ""),
    ])
    def test_prefix(self, name, prefix):
        split = _mod().split_version(name)
        assert split is not None and split[0] == prefix, split

    @pytest.mark.parametrize("name", ["stable", "latest", "", "v", "1.0.0_beta"])
    def test_no_version(self, name):
        assert _mod().split_version(name) is None

    def test_order(self):
        ordered = ["1.0.0-alpha", "1.0.0-alpha.2", "1.0.0-alpha.10", "1.0.0-beta", "1.0.0-rc.1", "1.0.0",
                   "1.0.1", "1.2", "1.10.0", "2.0.0-rc1", "2.0.0", "10.0.0"]
        keys = [_mod().split_version(name)[1] for name in ordered]
        assert keys == sorted(keys)
        assert len(set(keys)) == len(keys)

    def test_trailing_zeros_do_not_count(self):
        split = _mod().split_version
        assert split("v1.2")[1] == split("v1.2.0")[1] == split("1.2.0.0")[1]

    def test_prerelease_flag(self):
        assert _mod().split_version("v1.0.0-rc.1")[1][1] == 0
        assert _mod().split_version("v1.0.0")[1][1] == 1


class TestMatchTags:
    TAGS = ["0.5.0", "v0.5.0", "lib@0.5.0", "@acme/lib@0.5.0", "@zed/lib@0.5.0", "lib/v0.5.0", "lib/0.5.0",
            "lib-v0.5.0", "other@0.5.0", "lib@0.6.0", "@acme/libx@0.5.0"]

    def test_seven_forms_in_order(self):
        assert _mod().match_tags(self.TAGS, "0.5.0", "lib") == [
            "0.5.0", "v0.5.0", "lib@0.5.0", "@acme/lib@0.5.0", "@zed/lib@0.5.0", "lib/v0.5.0", "lib/0.5.0",
            "lib-v0.5.0"]

    def test_implicit_tries_two_forms(self):
        assert _mod().match_tags(self.TAGS, "0.5.0", "lib", implicit=True) == ["0.5.0", "v0.5.0"]
        assert _mod().match_tags(["lib@0.5.0"], "0.5.0", "lib", implicit=True) == []

    def test_without_a_name_only_two_forms(self):
        assert _mod().match_tags(self.TAGS, "0.5.0") == ["0.5.0", "v0.5.0"]

    @pytest.mark.parametrize("tag", ["lib@0.5.0", "@acme/lib@0.5.0", "lib/v0.5.0", "lib/0.5.0", "lib-v0.5.0"])
    def test_each_monorepo_form_alone(self, tag):
        assert _mod().match_tags([tag, "lib@0.4.0"], "0.5.0", "lib") == [tag]

    def test_leading_v_of_the_version(self):
        assert _mod().match_tags(["v1.2.0", "lib/v1.2.0"], "v1.2.0", "lib") == ["v1.2.0", "lib/v1.2.0"]

    def test_regex_characters_in_the_name_are_literal(self):
        assert _mod().match_tags(["@s/a.b@1.0", "@s/axb@1.0"], "1.0", "a.b") == ["@s/a.b@1.0"]


class TestNearestTags:
    def test_five_nearest_newest_first(self):
        tags = ["v1", "v1.0.1", "v2", "v2.4.0", "v2.6.0", "v3.0.0", "latest"]
        assert _mod().nearest_tags(tags, "2.5.0") == ["v3.0.0", "v2.6.0", "v2.4.0", "v2", "v1.0.1"]

    def test_fewer_tags_and_no_version(self):
        assert _mod().nearest_tags(["v1", "stable"], "9.0") == ["v1"]
        assert _mod().nearest_tags(["v1"], "not-a-version") == []
        assert _mod().nearest_tags([], "1.0") == []


def _brief(env, **fields) -> str:
    """A brief as SKF 1.x wrote it, closed by a second `---`. Its one value is JSON, which is YAML."""
    path = env.tmp_path / "skill-brief.yaml"
    path.write_text(f"---\n{json.dumps(fields)}\n---\n", encoding="utf-8")
    return str(path)


class TestTheFileInPlaceOfItsValues:
    """--brief and --metadata read what a step used to type; each gives what the flags it stands for give."""

    @pytest.mark.parametrize("fields, flags", [
        ({"target_ref": "v1", "version": "2.0.0"}, ("--target-ref", "v1", "--version", "2.0.0", "--implicit")),
        ({"target_version": "2", "version": "2"}, ("--version", "2", "--name", "lib")),
        ({"target_version": "9.0.0", "version": "9.0.0"}, ("--version", "9.0.0", "--name", "lib")),
        ({"version": "2"}, ("--version", "2", "--implicit")),
        ({"version": "9.0.0"}, ("--version", "9.0.0", "--implicit")),
        ({"target_ref": None, "target_version": None, "version": 2}, ()),
        ({"target_ref": "the user's branch", "version": "2"}, ("--target-ref=the user's branch", "--version", "2",
                                                               "--implicit")),
        ({"target_ref": "--upload-pack=x", "version": "2"}, ("--target-ref=--upload-pack=x", "--version", "2",
                                                             "--implicit"))],
        ids=["ref", "release", "missing-release", "version", "no-tag", "none", "odd-ref", "dash-ref"])
    def test_a_brief_gives_what_its_flags_give(self, env, fields, flags):
        given = _resolve(env, "--brief", _brief(env, name="lib", **fields))
        typed = _resolve(env, *flags)
        assert given.json is not None, given.stderr
        paths = ("tree", "source_root", "workspace_path")
        assert (given.rc, *({k: v for k, v in r.json.items() if k not in paths} for r in (given,))) == (
            typed.rc, {k: v for k, v in typed.json.items() if k not in paths})

    def test_a_briefs_release_is_looked_up_under_its_name(self, env):
        _tag(env, "lib@3.0.0", at="v1")
        for fields, ref in (({"target_version": "3.0.0", "version": "3.0.0"}, "lib@3.0.0"),
                            ({"version": "3.0.0"}, "HEAD")):
            r = _resolve(env, "--brief", _brief(env, name="lib", **fields))
            assert (r.rc, r.json["source_ref"]) == (0, ref), r.stdout

    @pytest.mark.parametrize("flags", [("--target-ref", "v1"), ("--version", "1", "--name", "lib")])
    def test_a_flag_on_the_command_line_stands_in_place_of_the_brief(self, env, flags):
        brief = _brief(env, name="lib", target_ref="v2", target_version="2", version="2")
        r = _resolve(env, "--brief", brief, *flags)
        assert (r.rc, r.json["source_ref"], r.json["source_commit"]) == (0, "v1", env.sha("v1"))

    def test_metadata_gives_open_the_ref_and_the_pin(self, env):
        env.clone_at("v2")
        metadata = env.tmp_path / "metadata.json"
        metadata.write_text(json.dumps({"source_ref": "v2", "source_commit": env.sha("v2")}), encoding="utf-8")
        given = env.run("open", "--source-repo", URL, "--source-root", str(env.clone), "--metadata", str(metadata))
        typed = env.open(pin=env.sha("v2"), ref="v2")
        assert (given.rc, given.json["status"]) == (0, "ready"), given.stdout
        same = [{k: v for k, v in r.json.items() if k not in ("tree", "source_root", "changed_files")}
                for r in (given, typed)]
        assert same[0] == same[1] and env.sha("v2") in given.stdout

    def test_metadata_gives_advance_the_commit_the_clone_must_hold(self, env):
        env.clone_at("v1")
        metadata = env.tmp_path / "metadata.json"
        for commit, status, reason, head in (("0" * 40, "skipped", "head-moved", "v1"),
                                             (env.sha("v1"), "advanced", None, "v2")):
            metadata.write_text(json.dumps({"source_commit": commit}), encoding="utf-8")
            r = _advance(env, "--metadata", str(metadata), "--target-ref", "v2", target=env.sha("v2"))
            assert (r.json["status"], r.json["skip_reason"]) == (status, reason), r.stdout
            assert _g(env.clone, "rev-parse", "HEAD") == env.sha(head)

    # A repository's address as a file may record it: read as text, it needs no quote and runs no command.
    ODD_REPO = "https://example.com/it's a `$HOME`/lib"

    def _recorded(self, env, name="metadata.json", **fields) -> str:
        path = env.tmp_path / name
        path.write_text(json.dumps(fields), encoding="utf-8")
        return str(path)

    def test_each_command_reads_the_repository_from_its_file(self, env):
        """What each command prints with the file alone is what it prints with the same file and --source-repo."""
        env.clone_at("v1")
        tree = env.open(pin=env.sha("v1"), ref="v2").json["tree"]
        old = {"source_ref": "v1", "source_commit": env.sha("v1")}
        for repo in (URL, "./lib", "", self.ODD_REPO):
            brief, metadata = _brief(env, source_repo=repo, target_ref="v1"), self._recorded(env, source_repo=repo, **old)
            root = ("--source-root", str(env.clone))
            moved = ("--clone", str(env.clone), "--target", env.sha("v1"), "--tree", tree, "--target-ref", "v1")
            for argv in (("resolve", "--brief", brief), ("resolve", "--metadata", metadata, *root, "--target-ref", "v1"),
                         ("open", "--metadata", metadata, *root), ("classify", "--metadata", metadata, *root),
                         ("advance", "--metadata", metadata, *moved)):
                given, typed = env.run(*argv), env.run(*argv, f"--source-repo={repo}")
                assert given.json is not None and given.stderr == typed.stderr == "", (argv, given.stderr)
                paths = ("tree", "source_root", "changed_files")
                same = [(r.rc, {k: v for k, v in r.json.items() if k not in paths}) for r in (given, typed)]
                assert same[0] == same[1], argv
                if argv[0] in ("resolve", "open") and repo == URL:
                    assert given.json["status"] == "ready", given.stdout

    def test_a_file_that_names_no_repository_gives_an_empty_one(self, env):
        for fields in ({}, {"source_repo": None}, {"source_repo": [URL]}):
            for argv in (("resolve", "--brief", _brief(env, **fields)),
                         ("resolve", "--metadata", self._recorded(env, **fields)),
                         ("open", "--metadata", self._recorded(env, **fields))):
                r = env.run(*argv)
                assert (r.rc, r.json["status"], r.json["skip_reason"]) == (0, "skipped", "not-remote"), (argv, r.stdout)

    def test_a_repository_on_the_command_line_stands_in_place_of_the_files(self, env):
        r = env.run("resolve", "--brief", _brief(env, source_repo="./lib", target_ref="v1"), "--source-repo", URL)
        assert (r.rc, r.json["status"], r.json["source_ref"]) == (0, "ready", "v1"), r.stdout

    def test_metadata_gives_resolve_the_repository_and_no_ref(self, env):
        metadata = self._recorded(env, source_repo=URL, target_ref="v1", version="1", name="lib")
        r = env.run("resolve", "--metadata", metadata)
        assert (r.rc, r.json["source_ref"]) == (0, "HEAD"), r.stdout

    def test_resolve_ref_and_advance_need_a_repository_or_its_file(self, env):
        for argv in (("resolve",), ("resolve", "--target-ref", "v1"), ("ref",), ("ref", "--target-ref", "v1"),
                     ("advance", "--clone", str(env.clone), "--target", env.sha("v1"))):
            r = env.run(*argv)
            assert r.rc == 2 and "needs --source-repo, or the file that records it" in r.stderr, (argv, r.stderr)
        both = env.run("resolve", "--brief", _brief(env, source_repo=URL), "--metadata", self._recorded(env))
        assert both.rc == 2 and "not allowed with argument" in both.stderr

    @pytest.mark.parametrize("text", [None, "[1]", "{", "a: b: c"])
    def test_a_file_that_gives_nothing_is_a_usage_error(self, env, text):
        path = env.tmp_path / "file"
        if text is not None:
            path.write_text(text, encoding="utf-8")
        for r in (_resolve(env, "--brief", str(path)),
                  env.run("open", "--source-repo", URL, "--source-root", str(env.clone), "--metadata", str(path))):
            assert r.rc not in (0, 3) and path.as_posix() in r.stdout + r.stderr, (text, r.rc, r.stderr)
        assert not env.clone.exists()


class TestResolve:
    def test_head_by_default_reads_a_private_tree_and_leaves_the_clone(self, env):
        r = _resolve(env)
        assert r.rc == 0, r.stderr
        out = r.json
        assert (out["status"], out["source_ref"], out["ref_kind"]) == ("ready", "HEAD", "head")
        assert out["source_commit"] == env.sha("main")
        assert out["workspace_path"] == str(env.clone) == out["clone"]
        assert out["tag_resolution"]["status"] == "none"
        assert out["clone_status"] is None and out["clone_created"] is False
        tree = Path(out["tree"])
        assert _g(tree, "rev-parse", "HEAD") == env.sha("main")
        assert not (tree / "scripts" / "release.sh").exists()  # deleted on main
        record = json.loads((tree.parent / "run.json").read_text(encoding="utf-8"))
        assert record["target_commit"] == out["source_commit"] and record["tool"] == "skf-source-tree"
        assert not env.clone.exists(), "resolve without --update-clone created the shared clone"

    def test_version_matches_an_annotated_tag(self, env):
        r = _resolve(env, "--version", "2", "--implicit")
        out = r.json
        assert (out["status"], out["source_ref"], out["ref_kind"]) == ("ready", "v2", "tag"), r.stdout
        assert out["source_commit"] == env.sha("v2")
        assert out["tag_resolution"] == {"status": "matched", "mode": "implicit", "requested": "2",
                                         "candidates": ["v2"], "nearest": [], "reason": None}
        assert (Path(out["tree"]) / "src" / "extra.py").is_file()

    @pytest.mark.parametrize("tag", ["lib@3.0.0", "@acme/lib@3.0.0", "lib/v3.0.0", "lib/3.0.0", "lib-v3.0.0"])
    def test_explicit_version_finds_monorepo_tags(self, env, tag):
        _tag(env, tag, at="v1")
        r = _resolve(env, "--version", "3.0.0", "--name", "lib")
        assert (r.json["status"], r.json["source_ref"]) == ("ready", tag), r.stdout
        assert r.json["source_commit"] == env.sha("v1")
        assert r.json["tag_resolution"]["mode"] == "explicit"

    def test_implicit_version_skips_monorepo_tags_and_falls_back(self, env):
        _tag(env, "lib@3.0.0", "v2.9.0")
        r = _resolve(env, "--version", "3.0.0", "--name", "lib", "--implicit")
        out = r.json
        assert (out["status"], out["source_ref"]) == ("ready", "HEAD"), r.stdout
        res = out["tag_resolution"]
        assert (res["status"], res["reason"], res["mode"]) == ("fallback-head", "no-matching-tag", "implicit")
        # nearest by version, whatever the prefix: the monorepo tag hints at --target-ref
        assert res["nearest"] == ["lib@3.0.0", "v2.9.0", "v2", "v1"]
        assert any("no tag of" in w and "3.0.0" in w for w in out["warnings"])

    def test_several_matches_are_ambiguous_and_read_nothing(self, env):
        _tag(env, "3.0.0", "v3.0.0")
        r = _resolve(env, "--version", "3.0.0", "--update-clone")
        out = r.json
        assert r.rc == 0
        assert (out["status"], out["tree"], out["source_ref"], out["source_commit"]) == ("ambiguous", None, None, None)
        assert out["tag_resolution"]["candidates"] == ["3.0.0", "v3.0.0"]
        assert "--target-ref" in out["message"]
        assert _trees(env) == [] and not env.clone.exists()
        again = _resolve(env, "--target-ref", "v3.0.0", "--version", "3.0.0")
        assert (again.json["status"], again.json["source_ref"]) == ("ready", "v3.0.0")
        assert again.json["tag_resolution"]["status"] == "target-ref"

    def test_target_ref_wins_over_the_version(self, env):
        r = _resolve(env, "--target-ref", "v1", "--version", "2")
        assert (r.json["source_ref"], r.json["source_commit"]) == ("v1", env.sha("v1"))
        assert r.json["tag_resolution"]["requested"] == "v1"

    def test_unknown_target_ref_falls_back_with_a_warning(self, env):
        r = _resolve(env, "--target-ref", "nope", "--version", "2")
        assert (r.json["status"], r.json["source_ref"]) == ("ready", "v2")
        assert r.json["tag_resolution"]["status"] == "matched"
        assert any("target_ref (nope) does not resolve" in w for w in r.json["warnings"])
        r = _resolve(env, "--target-ref=-bad")
        assert (r.json["status"], r.json["source_ref"]) == ("ready", "HEAD")
        assert (r.json["tag_resolution"]["status"], r.json["tag_resolution"]["reason"]) == (
            "fallback-head", "target-ref-not-found")

    @pytest.mark.parametrize("ref, kind", [("main", "branch"), ("HEAD", "head"), ("head", "head")])
    def test_target_ref_kinds(self, env, ref, kind):
        r = _resolve(env, "--target-ref", ref)
        assert (r.json["ref_kind"], r.json["source_commit"]) == (kind, env.sha("main"))
        assert r.json["tag_resolution"]["status"] == "target-ref"

    @pytest.mark.parametrize("value", ["null", "None", "NONE", " "])
    def test_null_target_ref_falls_through_to_the_version(self, env, value):
        """A brief's `target_ref: null`, written out, asks for no ref: the version decides, not HEAD."""
        r = _resolve(env, "--target-ref", value, "--version", "2", "--implicit")
        out = r.json
        assert (out["status"], out["source_ref"]) == ("ready", "v2"), r.stdout
        assert out["source_commit"] == env.sha("v2")
        assert out["tag_resolution"] == {"status": "matched", "mode": "implicit", "requested": "2",
                                         "candidates": ["v2"], "nearest": [], "reason": None}
        assert out["warnings"] == []

    def test_null_version_name_and_source_root_are_not_given(self, env):
        _tag(env, "null@3.0.0", "none@3.0.0")
        r = _resolve(env, "--version", "null", "--source-root", "None")
        out = r.json
        assert (out["source_ref"], out["tag_resolution"]["status"], out["tag_resolution"]["reason"]) == (
            "HEAD", "none", None), r.stdout
        assert out["clone"] == out["workspace_path"] == str(env.clone) and out["warnings"] == []
        # A null name is no name: the monorepo forms are not tried with it.
        for name in ("null", "none"):
            r = _resolve(env, "--version", "3.0.0", "--name", name)
            assert (r.json["source_ref"], r.json["tag_resolution"]["reason"]) == ("HEAD", "no-matching-tag")
            assert r.json["tag_resolution"]["candidates"] == []

    def test_commit_the_remote_lacks_is_fetch_failed(self, env):
        """A 40-character commit is taken as given, with no ls-remote, so a missing one ends the run."""
        missing = "0123456789abcdef0123456789abcdef01234567"
        r = _resolve(env, "--target-ref", missing, "--version", "2")
        assert r.rc == 3, r.stdout + r.stderr
        out = r.json
        assert (out["status"], out["reason"], out["tree"], out["source_ref"]) == (
            "unavailable", "fetch-failed", None, missing)
        assert out["tag_resolution"]["status"] == "target-ref" and out["warnings"] == []
        assert _trees(env) == []

    def test_source_root_that_is_no_clone_reads_the_remote_and_moves_nothing(self, env):
        """--source-root is not SKF's clone: the workspace clone is neither read nor moved."""
        env.clone_at("v1")
        other = env.tmp_path / "somewhere" / "lib"
        other.mkdir(parents=True)
        r = _resolve(env, "--source-root", str(other), "--target-ref", "v2", "--update-clone")
        out = r.json
        assert (out["status"], out["clone"], out["clone_status"], out["clone_skip_reason"]) == (
            "ready", None, "skipped", "not-a-clone"), r.stdout
        assert out["workspace_path"] == str(env.clone) and out["source_commit"] == env.sha("v2")
        assert any("is not SKF's clone" in w for w in out["warnings"])
        assert _g(env.clone, "rev-parse", "HEAD") == env.sha("v1")
        assert list(other.iterdir()) == []

    def test_full_sha_reads_from_the_clone_offline(self, env):
        """A relocated clone (another workspace folder) holding the commit serves it with no network."""
        other = env.tmp_path / "other-ws" / "repos" / "github.com" / "acme" / "lib"
        env.clone_at("v1", dest=other)
        env.unreachable()
        r = _resolve(env, "--source-root", str(other), "--target-ref", env.sha("v1").upper())
        assert r.rc == 0, r.stdout + r.stderr
        out = r.json
        assert (out["status"], out["ref_kind"], out["source_commit"]) == ("ready", "commit", env.sha("v1"))
        assert out["clone"] == str(other) and out["workspace_path"] == str(env.clone)

    def test_unreachable_is_unavailable(self, env):
        env.unreachable()
        for extra in ((), ("--version", "2"), ("--target-ref", "v2")):
            r = _resolve(env, *extra)
            assert r.rc == 3, r.stdout
            assert (r.json["status"], r.json["reason"], r.json["tree"]) == ("unavailable", "upstream-unreachable", None)
            assert r.json["message"]
        assert _trees(env) == []

    def test_local_source_skips(self, env):
        r = env.run("resolve", "--source-repo", "./lib")
        assert r.rc == 0
        assert (r.json["status"], r.json["skip_reason"], r.json["workspace_path"]) == ("skipped", "not-remote", None)

    def test_an_address_without_its_scheme_is_read_as_its_url_is(self, env):
        """The tag, the commit, the tree and SKF's clone are the ones the URL gives, unless the project holds a folder
        of that name, as a Go workspace does: then the source is that folder."""
        bare = "github.com/acme/lib"
        first = env.run("resolve", "--source-repo", bare, "--target-ref", "v2", "--update-clone")
        assert first.rc == 0, first.stdout + first.stderr
        assert (first.json["status"], first.json["source_commit"]) == ("ready", env.sha("v2"))
        assert first.json["workspace_path"] == str(env.clone)
        assert _g(env.clone, "config", "--get", "remote.origin.url").strip() == URL
        second = _resolve(env, "--target-ref", "v2", "--update-clone")
        assert (second.json["status"], second.json["clone"]) == ("ready", str(env.clone)), second.stdout
        r = env.run("classify", "--source-repo", bare, "--source-root", str(env.clone))
        assert (r.json["remote"], r.json["skip_reason"], r.json["usable"]) == (True, None, True)
        r = env.run("open", "--source-repo", bare, "--source-root", str(env.clone), "--source-ref", "v2",
                    "--pinned-commit", env.sha("v2"))
        assert (r.json["status"], r.json["target_commit"]) == ("ready", env.sha("v2")), r.stdout
        (env.tmp_path / bare).mkdir(parents=True)  # the helper runs from here
        r = env.run("resolve", "--source-repo", bare, "--target-ref", "v2")
        assert (r.rc, r.json["status"], r.json["skip_reason"]) == (0, "skipped", "not-remote")

    def test_git_missing_is_unavailable(self, env, monkeypatch):
        monkeypatch.setattr(_mod(), "_resolve_outside_cwd", lambda _name: None)
        code, out = _mod().resolve(_args("resolve", "--source-repo", URL))
        assert (code, out["status"], out["reason"]) == (3, "unavailable", "git-unavailable")

    def test_update_clone_creates_then_moves_the_clone(self, env):
        r = _resolve(env, "--version", "1", "--implicit", "--update-clone", "--hygiene-helper", str(HYGIENE))
        out = r.json
        assert (out["status"], out["clone_status"], out["clone_created"]) == ("ready", "ok", True), r.stdout
        assert _g(env.clone, "rev-parse", "HEAD") == env.sha("v1")
        assert (env.clone / ".skf-workspace.lock").is_file()
        first_tree = Path(out["tree"])
        r = _resolve(env, "--target-ref", "v2", "--update-clone", "--hygiene-helper", str(HYGIENE))
        assert (r.json["clone_status"], r.json["clone_skip_reason"], r.json["clone_created"]) == (
            "advanced", None, False), r.stdout
        assert _g(env.clone, "rev-parse", "HEAD") == env.sha("v2")
        assert _g(env.clone, "status", "--porcelain") == ""
        # The first run's tree never moved with the clone.
        assert _g(first_tree, "rev-parse", "HEAD") == env.sha("v1")
        assert not (first_tree / "src" / "extra.py").exists()

    def test_update_clone_leaves_local_changes(self, env):
        env.clone_at("v1")
        _write(env.clone / "src" / "core.py", "edited\n")
        r = _resolve(env, "--target-ref", "v2", "--update-clone")
        out = r.json
        assert (out["status"], out["clone_status"], out["clone_skip_reason"]) == ("ready", "skipped", "local-changes")
        assert _g(env.clone, "rev-parse", "HEAD") == env.sha("v1")
        assert (env.clone / "src" / "core.py").read_text(encoding="utf-8") == "edited\n"
        assert (Path(out["tree"]) / "src" / "extra.py").is_file()

    def test_update_clone_takes_the_workspace_lock(self, env):
        env.clone_at("v1")
        with _held_lock(env.clone / ".skf-workspace.lock"):
            r = _resolve(env, "--target-ref", "v2", "--update-clone", "--lock-timeout", "0.5")
        assert (r.json["status"], r.json["clone_status"], r.json["clone_skip_reason"]) == (
            "ready", "skipped", "lock-busy")
        assert _g(env.clone, "rev-parse", "HEAD") == env.sha("v1")

    def test_update_clone_never_takes_a_foreign_folder(self, env):
        env.clone.mkdir(parents=True)
        (env.clone / "mine.txt").write_bytes(b"not a clone\n")
        r = _resolve(env, "--update-clone")
        out = r.json
        assert (out["status"], out["clone"], out["clone_status"], out["clone_skip_reason"]) == (
            "ready", None, "skipped", "not-a-clone")
        assert sorted(p.name for p in env.clone.iterdir()) == ["mine.txt"]

    def test_update_clone_leaves_a_clone_another_run_is_still_writing(self, env):
        """create-skill clones before it locks: a clone with no HEAD yet is not this run's to move."""
        env.clone.mkdir(parents=True)
        _g(env.clone, "init", "-q")
        _g(env.clone, "remote", "add", "origin", URL)
        exclude = env.clone / ".git" / "info" / "exclude"
        before = exclude.read_bytes() if exclude.exists() else None
        r = _resolve(env, "--target-ref", "v2", "--update-clone", "--hygiene-helper", str(HYGIENE))
        out = r.json
        assert (out["status"], out["clone"], out["clone_status"], out["clone_skip_reason"]) == (
            "ready", str(env.clone), "skipped", "head-unverified"), r.stdout
        assert out["source_commit"] == env.sha("v2") and (Path(out["tree"]) / "src" / "extra.py").is_file()
        assert _g(env.clone, "for-each-ref") == ""
        assert _g(env.clone, "rev-parse", "--verify", "-q", "HEAD", check=False) == ""
        assert _g(env.clone, "count-objects").startswith("0 objects"), "resolve fetched into the clone"
        assert (exclude.read_bytes() if exclude.exists() else None) == before, "the hygiene helper ran there"

    def test_close_removes_a_resolved_tree(self, env):
        tree = _resolve(env).json["tree"]
        r = env.run("close", "--tree", tree)
        assert r.json["status"] == "removed"
        assert not Path(tree).parent.exists()

    def test_cli_shape(self, env):
        _tag(env, "3.0.0", "v3.0.0")
        results = [(_resolve(env), 0), (_resolve(env, "--version", "3.0.0"), 0),
                   (env.run("resolve", "--source-repo", "./x"), 0)]
        env.unreachable()
        results.append((_resolve(env), 3))
        keys = {"status", "skip_reason", "reason", "message", "workspace_path", "clone", "source_ref", "ref_kind",
                "source_commit", "tree", "tag_resolution", "clone_status", "clone_skip_reason", "clone_created",
                "warnings"}
        for result, rc in results:
            assert result.rc == rc, (result.stdout, result.stderr)
            assert result.stdout.count("\n") == 1 and result.stdout.isascii()
            assert set(result.json) == keys
            assert set(result.json["tag_resolution"]) == {"status", "mode", "requested", "candidates", "nearest",
                                                          "reason"}
        assert [r.json["status"] for r, _rc in results] == ["ready", "ambiguous", "skipped", "unavailable"]
        assert env.run("resolve").rc == 2


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


class TestCli:
    def test_one_ascii_line_and_exit_codes(self, env):
        env.clone_at("v2")
        ready = env.open(pin=env.sha("v2"))
        skipped = env.run("open", "--source-repo", "./x", "--source-root", str(env.tmp_path))
        unavailable = env.open("--target-ref", "nope", pin=env.sha("v2"))
        advanced = _advance(env, target=env.sha("v2"))
        closed = env.run("close", "--tree", ready.json["tree"])
        for result, rc in ((ready, 0), (skipped, 0), (unavailable, 3), (advanced, 0), (closed, 0)):
            assert result.rc == rc, (result.stdout, result.stderr)
            assert result.stdout.count("\n") == 1 and result.stdout.isascii()
        assert set(ready.json) == {"status", "skip_reason", "reason", "message", "tree", "clone", "target_ref",
                                   "ref_kind", "target_commit", "moved", "diff_status", "changed_files",
                                   "changed_counts", "warnings"}
        assert set(skipped.json) == set(ready.json) == set(unavailable.json)
        assert set(advanced.json) == {"status", "skip_reason", "head_sha", "created", "lock", "hygiene",
                                      "log_message", "warnings"}
        assert env.run("bogus").rc == 2

    def test_reason_vocabularies(self):
        """Every reason the code returns is listed, in the constant and the docstring."""
        mod = _mod()
        tree = ast.parse(HELPER.read_text(encoding="utf-8"))
        open_found, advance_found = set(), set()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
                continue
            args = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
            if node.func.id == "_unavailable_or_late" and args:
                open_found.add(args[0])
            elif node.func.id == "_unavailable" and args:
                open_found.add(args[0])
            elif node.func.id == "finish" and len(args) == 2:
                advance_found.add(args[1])
        assert open_found | {"timed-out"} == set(mod.OPEN_REASONS), open_found
        assert advance_found == set(mod.ADVANCE_SKIP_REASONS), advance_found
        doc = mod.__doc__
        for name, values in (("OPEN_REASONS", mod.OPEN_REASONS), ("ADVANCE_SKIP_REASONS", mod.ADVANCE_SKIP_REASONS)):
            end = doc.index(f"({name})")
            start = doc.rindex("null |", 0, end)
            assert re.findall(r'"([a-z-]+)"', doc[start:end]) == list(values), name

    def test_unexpected_error_exits_1(self, monkeypatch, capsys):
        mod = _mod()

        def boom(_args):
            raise RuntimeError("boom")

        monkeypatch.setattr(mod, "open_tree", boom)
        assert mod.main(["open", "--source-repo", URL]) == 1
        captured = capsys.readouterr()
        assert captured.out == ""
        assert json.loads(captured.err)["status"] == "error"


# --------------------------------------------------------------------------
# Pinned copies
# --------------------------------------------------------------------------


def _node(path: Path, name: str):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return node
    raise AssertionError(f"{name} not found at the top level of {path.name}")


def _without_docstring(node) -> str:
    node = copy.deepcopy(node)
    first = node.body[0] if node.body else None
    if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
        node.body = node.body[1:]
    return ast.dump(node)


class TestPinnedCopies:
    @pytest.mark.parametrize("name, source", [
        ("_acquire_lock", ATOMIC_WRITE),
        ("_release_lock", ATOMIC_WRITE),
        ("_same_path", HYGIENE),
        ("classify_match", DRIFT),
        ("is_skippable_pinned", DRIFT),
        ("GIT_LOCATION_VARS", DRIFT),
    ])
    def test_copies_identical(self, name, source):
        assert HELPER.is_file(), f"missing helper: {HELPER}"
        assert ast.dump(_node(HELPER, name)) == ast.dump(_node(source, name)), (
            f"{name} in skf-source-tree.py differs from {source.name}; keep the copies identical")

    def test_cwd_guard_code_matches_merge_helper(self):
        assert HELPER.is_file(), f"missing helper: {HELPER}"
        assert _without_docstring(_node(HELPER, "_resolve_outside_cwd")) == _without_docstring(
            _node(MERGE_CCC, "_resolve_outside_cwd"))

    def test_keep_identical_notes(self):
        text = HELPER.read_text(encoding="utf-8")
        for note in ("Keep identical to _acquire_lock in skf-atomic-write.py",
                     "Keep identical to _release_lock in skf-atomic-write.py",
                     "Keep identical to _same_path in skf-ccc-git-hygiene.py",
                     "Keep identical to classify_match in skf-check-workspace-drift.py",
                     "Keep identical to is_skippable_pinned in skf-check-workspace-drift.py",
                     "Keep identical to GIT_LOCATION_VARS in skf-check-workspace-drift.py",
                     "tests/bmod-skf/test_skf_source_tree.py pins"):
            assert note in text, note


class TestImporterComment:
    def test_the_comment_names_every_script_that_loads_this_file(self):
        """The comment above split_version names each script under src/ that loads skf-source-tree.py, or reaches
        it through skf-github-probe.py's _sibling(), so a change to the names they use is checked against each of
        them (#1072)."""
        assert HELPER.is_file(), f"missing helper: {HELPER}"
        text = HELPER.read_text(encoding="utf-8")
        start = text.index("# skf-check-workspace-drift.py (upstream)")
        comment = " ".join(line.lstrip("# ") for line in text[start:text.index("\ndef ", start)].splitlines())
        named = set(re.findall(r"(?<![\w/-])(?:skf|campaign)-[\w-]+\.py", comment))
        loaders = set()
        for path in sorted((REPO_ROOT / "skills").rglob("*.py")):
            if path == HELPER:
                continue
            nodes = list(ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))))
            strings = {n.value for n in nodes if isinstance(n, ast.Constant) and isinstance(n.value, str)}
            loads = any(isinstance(n, ast.Attribute) and n.attr == "spec_from_file_location" for n in nodes) and bool(
                strings & {"skf-source-tree.py", "skf-source-tree"})
            through_probe = "skf-github-probe.py" in strings and any(
                isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "_sibling"
                and not n.args and not n.keywords for n in nodes)
            if loads or through_probe:
                loaders.add(path.name)
        # The scan must still find the loader #1072 added: had it found none and the comment named none, the check
        # below would pass. If that script stops loading this file, name another loader here.
        assert "skf-extract-public-api.py" in loaders, (
            f"the scan no longer finds skf-extract-public-api.py loading skf-source-tree.py; found: {sorted(loaders)}")
        assert loaders == named, (
            f"missing from the comment above split_version in skf-source-tree.py: {sorted(loaders - named)}; "
            f"named there but no longer load it: {sorted(named - loaders)}")


def test_one_rule_says_which_ref_a_step_may_type():
    """Each of these scripts holds the characters of a ref that a shell reads inside quotes, and none loads another
    for them."""
    rules = {name: re.findall(r"^_SHELL_ACTIVE_RE = (.+)$", (HELPER.parent / name).read_text(encoding="utf-8"), re.M)
             for name in ("skf-source-tree.py", "skf-validate-pins.py", "skf-resolve-package.py")}
    typed = _mod().can_be_typed
    [rule] = {line for lines in rules.values() for line in lines}
    assert all(len(lines) == 1 for lines in rules.values()), rules
    refused = {char for char in map(chr, range(0x2100)) if not typed(f"v1{char}0")}
    assert refused == {*map(chr, range(0x20)), "\x7f", *"\"'`$\\", *map(chr, range(0x2018, 0x2020))}, rule
    assert not typed("-v1.0") and typed("v1-0")
    for ref in ("$v1", "v1`", "'v1"):
        assert not typed(ref), ref
