#!/usr/bin/env python3
"""Tests for tools/v13-layout/codemod.py, the SKF 13 layout move.

Stage 3 of the v13 migration runs the codemod once on the whole tree, so its
effect is checked where it matters: on an export of this repository's HEAD
(`git archive HEAD`) in a temp folder, never on the checkout itself.

- A dry run (the default) changes nothing, and its counts match what the
  export holds: every `*ProbeOrder` key collapsed or named as a sibling-skill
  read the decouple work removes, one test moved per script scan_scripts
  lints, every file under src/ moved.
- A real apply on a git work tree of the export leaves no src/, no bare
  `skf-setup` and no old path in scope, no whitespace-free backticked
  `_bmad/skf/` or `skills/` path in a skill's Markdown, the moved tests at
  tests/<skill>/test_<stem>.py, and the frozen envelope and schema
  identifiers unchanged.
- A second apply changes nothing (idempotence).
- On a tree already in the 13 layout, a run changes nothing.
- The text rules hold on small inputs: the retired-name boundary, the probe
  collapse, the dev-path pairs, the backtick rule and the Python path chains.
- The spike behind `pytest test tests --import-mode=importlib`: two test files
  with one name in two folders are both collected, which the default import
  mode refuses.
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import re
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
TOOL = REPO / "tools" / "v13-layout"
CODEMOD = TOOL / "codemod.py"
GIT_ID = ["-c", "user.name=SKF test", "-c", "user.email=skf-test@example.invalid", "-c", "commit.gpgsign=false"]

FRONTMATTER_RE = re.compile(r"\A---\r?\n(.*?\r?\n)---\r?\n", re.DOTALL)
PROBE_KEY_RE = re.compile(r"^\w+ProbeOrder:", re.MULTILINE)
# A backticked path into `_bmad/skf/`: check_skill's BACKTICK_REF_RE (bmad-toolsmith v7.3.0, the one scan_paths had
# in v7.2.1), then the folder.
BACKTICK_REF_RE = re.compile(r"`([^`\s]+/[^`\s]+\.(?:md|yaml|yml|toml|json|csv|txt|xml|py|html))`")
SKF_DIR_RE = re.compile(r"(?:^|/)_bmad/skf/")
WHITESPACE_FREE_PATH_RE = re.compile(r"`(?:\{project-root\}/)?(?:_bmad/skf|skills)/[^`\s]*`")
FENCE_RE = re.compile(r"^[ \t]*(```|~~~).*?^[ \t]*\1[ \t]*$", re.MULTILINE | re.DOTALL)
RETIRED_RE = re.compile(r"(?<![\w-])skf-setup(?![\w-])")


def _load_codemod():
    spec = importlib.util.spec_from_file_location("v13_layout_codemod", CODEMOD)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cm = _load_codemod()


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True
    ).stdout


def _export_head(dest: Path) -> None:
    data = subprocess.run(
        ["git", "-C", str(REPO), "archive", "--format=tar", "HEAD"], capture_output=True, check=True
    ).stdout
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        if hasattr(tarfile, "data_filter"):
            tar.extractall(dest, filter="data")
        else:  # Python before 3.11.4
            tar.extractall(dest)


def _run(root: Path, *args: str) -> dict:
    proc = subprocess.run(
        [sys.executable, str(CODEMOD), "--root", str(root), *args], capture_output=True, text=True
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    return json.loads(proc.stdout)


def _digest(root: Path) -> str:
    sha = hashlib.sha256()
    for path in sorted(p for p in root.rglob("*") if p.is_file() and ".git" not in p.relative_to(root).parts):
        sha.update(path.relative_to(root).as_posix().encode("utf-8") + b"\0" + path.read_bytes() + b"\0")
    return sha.hexdigest()


def _skill_text(root: Path):
    for path in sorted((root / "skills").rglob("*")):
        if path.is_file() and (path.suffix == ".md" or path.name == "customize.toml"):
            yield path, path.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def export(tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("v13-export")
    _export_head(root)
    return root


@pytest.fixture(scope="module")
def old_layout(export) -> bool:
    return (export / "src").is_dir()


@pytest.fixture(scope="module")
def dry(export) -> dict:
    before = _digest(export)
    summary = _run(export)
    assert _digest(export) == before, "a dry run changed the export"
    return summary


@pytest.fixture(scope="module")
def applied(export, dry, tmp_path_factory) -> tuple[Path, dict, dict]:
    """A git work tree of the export, the codemod applied, committed, then applied again."""
    root = tmp_path_factory.mktemp("v13-apply")
    _export_head(root)
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, *GIT_ID, "commit", "-q", "-m", "base")
    first = _run(root, "--apply")
    _git(root, "add", "-A")
    _git(root, *GIT_ID, "commit", "-q", "--allow-empty", "-m", "moved")
    second = _run(root, "--apply")
    return root, first, second


# ---------------------------------------------------------------- dry run on the export


def test_dry_run_reports_a_consistent_plan(dry):
    assert dry["mode"] == "dry-run"
    assert "errors" not in dry
    assert dry["module_root"] == "{project-root}/_bmad/skf/scripts"


def test_every_probe_is_collapsed_or_a_sibling_skill_read(export, old_layout, dry):
    if not old_layout:
        pytest.skip("HEAD is already in the 13 layout")
    keys = 0
    for path in (export / "src").rglob("*.md"):
        m = FRONTMATTER_RE.match(path.read_text(encoding="utf-8"))
        if m:
            keys += len(PROBE_KEY_RE.findall(m.group(1)))
    assert keys > 0
    collapsed = dry["counts"].get("probes_collapsed", 0)
    unresolved = dry["unresolved_probes"]
    assert collapsed + len(unresolved) == keys
    # Only a read of another skill's file has no home under the module root; the decouple work moves those
    # files to shared/references/, after which nothing is left unresolved.
    for probe in unresolved:
        assert re.match(r"\{project-root\}/_bmad/skf/skf-[a-z-]+/", probe["first"]), probe
    assert collapsed > len(unresolved)


def test_one_test_moves_per_linted_script(export, old_layout, dry):
    if not old_layout:
        pytest.skip("HEAD is already in the 13 layout")
    scripts = sorted([*(export / "src" / "shared" / "scripts").glob("*.py"), *(export / "src").glob("skf-*/scripts/*.py")])
    assert len(scripts) > 100
    assert dry["tests"]["missing"] == []
    assert dry["tests"]["stale_overrides"] == []
    assert dry["tests"]["moved"] == len(scripts)
    assert dry["moves"]["tests"] == len(scripts)


def test_every_file_under_src_moves(export, old_layout, dry):
    if not old_layout:
        pytest.skip("HEAD is already in the 13 layout")
    files = [p for p in (export / "src").rglob("*") if p.is_file()]
    assert dry["moves"]["total"] == len(files) + dry["moves"]["tests"] + dry["moves"].get("other", 0)


def test_the_backticked_module_paths_are_counted(export, old_layout, dry):
    """The 100 paths scan_paths reads as reaches into an `skf` skill (design A3), all rewritten."""
    if not old_layout:
        pytest.skip("HEAD is already in the 13 layout")
    found = 0
    for path in (export / "src").rglob("*"):
        if path.is_file() and (path.suffix == ".md" or path.name == "customize.toml"):
            body = re.sub(r"```.*?```", "", path.read_text(encoding="utf-8"), flags=re.DOTALL)
            found += sum(1 for m in BACKTICK_REF_RE.finditer(body) if SKF_DIR_RE.search(m.group(1)))
    assert found > 0
    assert dry["counts"].get("backticks_unquoted", 0) >= found


# ---------------------------------------------------------------- apply on the export


def test_the_apply_moves_the_tree(applied, old_layout):
    root, first, _ = applied
    if not old_layout:
        assert first["moves"]["total"] == 0
        return
    assert not (root / "src").exists()
    assert (root / "skills" / "skf-init-forge" / "SKILL.md").is_file()
    assert not (root / "skills" / "skf-setup").exists()
    assert (root / "skills" / "bmod-skf" / "scripts" / "skf-preflight.py").is_file()
    assert (root / "skills" / "bmod-skf" / "scripts" / "schemas").is_dir()
    for folder in ("shared", "knowledge", "forger"):
        assert (root / "skills" / "bmod-skf" / "scripts" / folder).is_dir(), folder
    for name in ("module.yaml", "module-help.csv", "README.md"):
        assert (root / "skills" / name).is_file(), name
    assert (root / "conftest.py").is_file() and not (root / "test" / "conftest.py").exists()
    # The two build-result-context.py tests, one name in two folders.
    for skill in ("skf-audit-skill", "skf-test-skill"):
        assert (root / "tests" / skill / "test_build_result_context.py").is_file(), skill
    # Every linted script has its test where scan_scripts looks.
    for script in (root / "skills").glob("*/scripts/*.py"):
        skill = script.parent.parent.name
        test = root / "tests" / skill / f"test_{script.stem.replace('-', '_')}.py"
        assert test.is_file(), script
    # git sees the moves as renames, so `git log --follow` and blame keep their history.
    renames = _git(root, "diff", "--find-renames", "--name-status", "HEAD~1", "HEAD")
    assert "\tsrc/skf-quick-skill/SKILL.md\tskills/skf-quick-skill/SKILL.md" in renames
    assert "\tsrc/skf-setup/SKILL.md\tskills/skf-init-forge/SKILL.md" in renames


def test_no_old_path_or_name_is_left_in_scope(applied, old_layout):
    root, first, _ = applied
    totals = first["residue"]["totals"]
    for name in ("src-path", "skf-setup", "project-root/src", "_bmad/skf/shared", "backticked-path"):
        assert totals.get(f"in:{name}", 0) == 0, (name, {p: v for p, v in first["residue"]["in_scope"].items() if name in v})


def test_shipped_markdown_follows_the_path_rules(applied, old_layout):
    root, first, _ = applied
    if not old_layout:
        pytest.skip("HEAD is already in the 13 layout")
    unresolved = {p["path"] for p in first["unresolved_probes"]}
    for path, text in _skill_text(root):
        rel = path.relative_to(root).as_posix()
        body = FENCE_RE.sub("", text)
        assert not WHITESPACE_FREE_PATH_RE.search(body), (rel, WHITESPACE_FREE_PATH_RE.search(body).group(0))
        assert not RETIRED_RE.search(text), rel
        m = FRONTMATTER_RE.match(text)
        if m and rel not in unresolved:
            assert "ProbeOrder" not in m.group(1), rel
        if path.suffix == ".md" and rel not in unresolved:
            assert "ProbeOrder" not in text, rel


def test_collapsed_probes_name_the_module_root(applied, old_layout):
    root, first, _ = applied
    if not old_layout:
        pytest.skip("HEAD is already in the 13 layout")
    helpers = 0
    for path, text in _skill_text(root):
        m = FRONTMATTER_RE.match(text)
        if not m:
            continue
        for key, value in re.findall(r"^(\w+Helper): '([^']*)'$", m.group(1), re.MULTILINE):
            if value.startswith("{project-root}/_bmad/skf/"):
                helpers += 1
                assert value.startswith("{project-root}/_bmad/skf/scripts/"), (path, key, value)
                rel = value[len("{project-root}/_bmad/skf/scripts/"):]
                assert (root / "skills" / "bmod-skf" / "scripts" / rel).is_file(), (path, key, value)
    assert helpers == first["counts"]["probes_collapsed"]


def test_frozen_identifiers_keep_their_names(export, applied, old_layout):
    root, _, _ = applied
    if not old_layout:
        pytest.skip("HEAD is already in the 13 layout")
    schemas = root / "skills" / "bmod-skf" / "scripts" / "schemas"
    setup = schemas / "skf-setup-result-envelope.v1.json"
    assert setup.is_file()
    # A schema's $id is an identifier: it keeps its src/ form after the move.
    before = export / "src" / "shared" / "scripts" / "schemas"
    for schema in before.glob("*.json"):
        sid = json.loads(schema.read_text(encoding="utf-8"))["$id"]
        assert json.loads((schemas / schema.name).read_text(encoding="utf-8"))["$id"] == sid, schema.name
    text = setup.read_text(encoding="utf-8")
    assert '"wrapper": "skf_setup"' in text and "SKF_SETUP_RESULT_JSON" in text
    assert (root / "skills" / "bmod-skf" / "scripts" / "skf-setup-args.py").is_file()


def test_python_lookups_follow_the_move(applied, old_layout):
    root, first, _ = applied
    if not old_layout:
        pytest.skip("HEAD is already in the 13 layout")
    scripts = root / "skills" / "bmod-skf" / "scripts"
    detect = (scripts / "skf-detect-tools.py").read_text(encoding="utf-8")
    assert 'Path(__file__).resolve().parent / "shared" / "tool-requirements.yaml"' in detect
    assert "MODULE_ROOT = HERE.parent\n" in (scripts / "skf-health-check-seen.py").read_text(encoding="utf-8")
    assert first["counts"]["data_lookups"] >= 5
    # A per-skill script finds the shared helpers in the record beside its skill.
    for script in (root / "skills").glob("skf-*/scripts/*.py"):
        assert not re.search(r"""\.parent\s*/\s*['"]shared['"]\s*/\s*['"]scripts['"]""", script.read_text(encoding="utf-8")), script
    assert first["counts"]["per_skill_imports"] >= 14
    # A moved test reaches the repository root two folders up.
    moved = (root / "tests" / "bmod-skf" / "test_skf_preflight.py").read_text(encoding="utf-8")
    assert "Path(__file__).resolve().parent.parent\n" not in moved
    assert "parents[2]" in moved


def test_a_second_apply_changes_nothing(applied):
    root, _, second = applied
    assert second["moves"]["total"] == 0
    assert second["files_changed"] == 0
    assert second["layout_before"] == "skills"
    assert _git(root, "status", "--porcelain") == ""


def test_a_run_on_head_in_the_new_layout_changes_nothing(old_layout, dry):
    if old_layout:
        pytest.skip("HEAD is still in the 12 layout: the apply tests cover the move")
    assert dry["moves"]["total"] == 0
    assert dry["files_changed"] == 0


# ---------------------------------------------------------------- the text rules on small inputs


@pytest.fixture()
def transformer(tmp_path):
    cfg = cm.Config(TOOL / "map.toml", TOOL / "tests_map.toml", None)
    tree = {
        "src/shared/scripts/skf-x.py",
        "src/shared/references/r.md",
        "src/shared/data/d.json",
        "src/skf-setup/SKILL.md",
        "src/skf-quick-skill/SKILL.md",
        "src/skf-quick-skill/scripts/q.py",
        "test/test-skf-x.py",
        "test/test-skf-q.py",
        "test/conftest.py",
    }
    moves, _, errors = cm.plan_moves(cfg, sorted(tree))
    assert errors == []
    return cm.Transformer(cfg, moves, {moves.get(p, p) for p in tree}), moves


def test_the_plan_maps_each_kind_of_file(transformer):
    _, moves = transformer
    assert moves["src/shared/scripts/skf-x.py"] == "skills/bmod-skf/scripts/skf-x.py"
    assert moves["src/shared/references/r.md"] == "skills/bmod-skf/scripts/shared/references/r.md"
    assert moves["src/skf-setup/SKILL.md"] == "skills/skf-init-forge/SKILL.md"
    assert moves["src/skf-quick-skill/scripts/q.py"] == "skills/skf-quick-skill/scripts/q.py"
    assert moves["test/test-skf-x.py"] == "tests/bmod-skf/test_skf_x.py"
    assert moves["test/test-skf-q.py"] == "tests/skf-quick-skill/test_q.py"
    assert moves["test/conftest.py"] == "conftest.py"


def test_the_rename_keeps_the_envelope_identifiers(transformer):
    t, _ = transformer
    text = (
        "Run /skf-setup (skf-setup's run). Keep skf-setup-result-envelope.v1.json, skf-setup-args.py, "
        "skf_setup and SKF_SETUP_RESULT_JSON: and _bmad/custom/skf-setup.toml.\n"
    )
    out = t.transform("docs/x.md", text)
    assert out == (
        "Run /skf-init-forge (skf-init-forge's run). Keep skf-setup-result-envelope.v1.json, skf-setup-args.py, "
        "skf_setup and SKF_SETUP_RESULT_JSON: and _bmad/custom/skf-init-forge.toml.\n"
    )


def test_a_probe_order_collapses_to_one_module_root_path(transformer):
    t, _ = transformer
    text = (
        "---\n"
        "name: s\n"
        "# Resolve `{xHelper}` from xProbeOrder.\n"
        "xProbeOrder:\n"
        "  - '{project-root}/_bmad/skf/shared/scripts/skf-x.py'\n"
        "  - '{project-root}/src/shared/scripts/skf-x.py'\n"
        "schemaProbeOrder:\n"
        "  - '{project-root}/_bmad/skf/shared/references/r.md'\n"
        "  - '{project-root}/src/shared/references/r.md'\n"
        "---\n\nResolve `{xHelper}` from `{xProbeOrder}`.\n"
    )
    out = t.transform("skills/skf-quick-skill/references/s.md", text)
    assert out == (
        "---\n"
        "name: s\n"
        "# Resolve `{xHelper}` from xHelper.\n"
        "xHelper: '{project-root}/_bmad/skf/scripts/skf-x.py'\n"
        "schemaHelper: '{project-root}/_bmad/skf/scripts/shared/references/r.md'\n"
        "---\n\nResolve `{xHelper}` from `{xHelper}`.\n"
    )
    assert t.transform("skills/skf-quick-skill/references/s.md", out) == out


def test_the_module_root_is_a_parameter(tmp_path):
    cfg = cm.Config(TOOL / "map.toml", TOOL / "tests_map.toml", "{skill-root}/../bmod-skf/scripts")
    t = cm.Transformer(cfg, {}, set())
    text = "---\nxProbeOrder:\n  - '{project-root}/_bmad/skf/shared/scripts/skf-x.py'\n  - 'b'\n---\n"
    assert t.transform("skills/skf-a/references/s.md", text) == "---\nxHelper: '{skill-root}/../bmod-skf/scripts/skf-x.py'\n---\n"


def test_a_dev_path_pair_keeps_the_installed_path(transformer):
    t, _ = transformer
    text = (
        "- `{h}` ← `{project-root}/_bmad/skf/shared/scripts/skf-x.py`, else "
        "`{project-root}/src/shared/scripts/skf-x.py` (the first that exists). Run it.\n"
        "- Bare `shared/` paths resolve from the module root (`{project-root}/_bmad/skf/` installed, `src/` in dev).\n"
        "- The schema `{project-root}/_bmad/skf/shared/references/r.md` "
        "(`{project-root}/src/shared/references/r.md` in a dev checkout) holds it.\n"
    )
    out = t.transform("skills/skf-quick-skill/SKILL.md", text)
    assert out == (
        "- `{h}` ← {project-root}/_bmad/skf/scripts/skf-x.py. Run it.\n"
        "- Bare `shared/` paths resolve from the module root ({project-root}/_bmad/skf/scripts/).\n"
        "- The schema {project-root}/_bmad/skf/scripts/shared/references/r.md holds it.\n"
    )
    assert t.transform("skills/skf-quick-skill/SKILL.md", out) == out


def test_backticked_paths_in_skill_markdown(transformer):
    t, _ = transformer
    text = (
        "See `{project-root}/_bmad/skf/config.yaml`, `src/skf-quick-skill/references/a.md`, "
        "`src/skf-setup/references/b.md` and `shared/references/r.md`.\n"
        "```\nuv run `{project-root}/_bmad/skf/shared/scripts/skf-x.py`\n```\n"
    )
    out = t.transform("skills/skf-quick-skill/SKILL.md", text)
    assert out == (
        "See {project-root}/_bmad/skf/config.yaml, `references/a.md`, "
        "skills/skf-init-forge/references/b.md and `shared/references/r.md`.\n"
        "```\nuv run `{project-root}/_bmad/skf/scripts/skf-x.py`\n```\n"
    )
    # Outside a skill the backticks stay: docs may show a path as code.
    assert t.transform("docs/x.md", "`_bmad/skf/shared/scripts/skf-x.py`") == "`_bmad/skf/scripts/skf-x.py`"


def test_python_path_chains(transformer):
    t, _ = transformer
    text = (
        "REPO = Path(__file__).resolve().parent.parent\n"
        'SRC = REPO / "src"\n'
        'A = REPO / "src" / "shared" / "scripts" / "skf-x.py"\n'
        'B = SRC / "skf-setup" / "SKILL.md"\n'
        'C = SRC / "shared" / "references"\n'
        'D = tmp_path / "_bmad" / "skf" / "shared" / "scripts"\n'
        'E = (installed, ("_bmad", "skf", "shared", "data"))\n'
        'F = tmp_path / "src" / "shared"\n'
        'G = (REPO / "src").rglob("*.py")\n'
        'H = REPO / "test" / "test-skf-x.py"\n'
        'I = Path(__file__).parent / "fixtures" / "f.json"\n'
    )
    out = t.transform("tests/bmod-skf/test_skf_x.py", text)
    assert out == (
        "REPO = Path(__file__).resolve().parents[2]\n"
        'SRC = REPO / "skills"\n'
        'A = REPO / "skills" / "bmod-skf" / "scripts" / "skf-x.py"\n'
        'B = SRC / "skf-init-forge" / "SKILL.md"\n'
        'C = SRC / "bmod-skf" / "scripts" / "shared" / "references"\n'
        'D = tmp_path / "_bmad" / "skf" / "scripts"\n'
        'E = (installed, ("_bmad", "skf", "scripts", "shared", "data"))\n'
        'F = tmp_path / "src" / "shared"\n'
        'G = (REPO / "skills").rglob("*.py")\n'
        'H = REPO / "tests" / "bmod-skf" / "test_skf_x.py"\n'
        'I = Path(__file__).parents[2] / "test" / "fixtures" / "f.json"\n'
    )
    assert t.transform("tests/bmod-skf/test_skf_x.py", out) == out


def test_module_and_per_skill_script_lookups(transformer):
    t, _ = transformer
    module = 'DATA = Path(__file__).resolve().parent.parent / "data" / "d.json"\nOTHER = Path(__file__).parent.parent / "x"\n'
    assert t.transform("skills/bmod-skf/scripts/skf-x.py", module) == (
        'DATA = Path(__file__).resolve().parent / "shared" / "data" / "d.json"\nOTHER = Path(__file__).parent.parent / "x"\n'
    )
    per_skill = 'SHARED = Path(__file__).resolve().parent.parent.parent / "shared" / "scripts"\n'
    assert t.transform("skills/skf-quick-skill/scripts/q.py", per_skill) == (
        'SHARED = Path(__file__).resolve().parent.parent.parent / "bmod-skf" / "scripts"\n'
    )


def test_an_out_of_scope_file_is_left_alone(transformer):
    t, _ = transformer
    for path in ("CHANGELOG.md", "changes/x.yaml", "tools/covered-surfaces.js", "test/test-changes.js"):
        text = "src/skf-setup/SKILL.md and skf-setup and _bmad/skf/shared/scripts/x.py\n"
        assert t.transform(path, text) == text, path


# ---------------------------------------------------------------- the pytest collection spike


def _pytest(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-o", "python_files=test-*.py test_*.py",
         f"--basetemp={cwd / 'basetemp'}", *args],
        cwd=cwd, capture_output=True, text=True,
    )


def test_importlib_mode_collects_two_same_named_test_files(tmp_path):
    """`pytest test tests --import-mode=importlib` runs tests/skf-audit-skill/test_build_result_context.py and
    tests/skf-test-skill/test_build_result_context.py side by side; the default mode stops on the second."""
    (tmp_path / "conftest.py").write_text("import os\nos.environ['V13_ROOT_CONFTEST'] = '1'\n", encoding="utf-8")
    (tmp_path / "test").mkdir()
    (tmp_path / "test" / "test-other.py").write_text("def test_other():\n    assert True\n", encoding="utf-8")
    for skill in ("skf-audit-skill", "skf-test-skill"):
        folder = tmp_path / "tests" / skill
        folder.mkdir(parents=True)
        (folder / "test_build_result_context.py").write_text(
            "import os\n\n\ndef test_root_conftest_loaded():\n    assert os.environ.get('V13_ROOT_CONFTEST') == '1'\n",
            encoding="utf-8",
        )
    importlib_mode = _pytest(tmp_path, "test", "tests", "--import-mode=importlib")
    assert importlib_mode.returncode == 0, importlib_mode.stdout + importlib_mode.stderr
    assert "3 passed" in importlib_mode.stdout
    default_mode = _pytest(tmp_path, "test", "tests")
    assert default_mode.returncode != 0
    assert "import file mismatch" in default_mode.stdout + default_mode.stderr
