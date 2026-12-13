"""Helpers that load a sibling helper leave no `__pycache__` in a user's project.

`bmad setup skf` copies the module's scripts into `_bmad/skf/scripts/`, and each
skill's own scripts land in the agent's skills folder. A helper there that loads
another helper by path (importlib's spec_from_file_location) makes Python cache
that sibling's bytecode beside it, so `_bmad/skf/scripts/__pycache__/` shows up in
`git status` after a Setup Forge or Stack Skill run (#1315). Every such loader
turns the cache off at module level, before its first load, as the forger's
scripts already did.
"""

from __future__ import annotations

import ast
import json
import os
import pathlib
import shutil
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SKILLS = REPO_ROOT / "skills"
SCRIPTS = SKILLS / "bmod-skf" / "scripts"


def _is_switch(node: ast.stmt) -> bool:
    """`sys.dont_write_bytecode = True`."""
    return (isinstance(node, ast.Assign) and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Attribute) and node.targets[0].attr == "dont_write_bytecode"
            and isinstance(node.targets[0].value, ast.Name) and node.targets[0].value.id == "sys"
            and isinstance(node.value, ast.Constant) and node.value.value is True)


def _first_load(tree: ast.Module) -> int | None:
    """The line of the module's first spec_from_file_location call, or None."""
    lines = [node.lineno for node in ast.walk(tree)
             if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
             and node.func.attr == "spec_from_file_location"]
    return min(lines) if lines else None


def _loaders() -> dict[pathlib.Path, ast.Module]:
    found = {}
    for path in sorted(SKILLS.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        if _first_load(tree) is not None:
            found[path] = tree
    return found


def test_every_sibling_loader_turns_the_bytecode_cache_off_before_it_loads():
    loaders = _loaders()
    names = {path.name for path in loaders}
    # The loaders a Setup Forge and a Stack Skill run reach, among the rest.
    assert {"skf-merge-ccc-exclusions.py", "skf-forge-tier-rw.py", "skf-render-stack-metadata.py",
            "forge-status.py"} <= names
    missing = []
    for path, tree in loaders.items():
        switch = [node.lineno for node in tree.body if _is_switch(node)]
        if not switch or switch[0] > _first_load(tree):
            missing.append(path.relative_to(REPO_ROOT).as_posix())
    assert missing == [], "set sys.dont_write_bytecode = True at module level before the first load: " + \
        ", ".join(missing)


def test_a_helper_that_loads_its_sibling_leaves_no_cache_in_the_installed_scripts(tmp_path):
    """Stack Skill's metadata call with --skf-root loads skf-render-quick-metadata.py beside it."""
    scripts = tmp_path / "project" / "_bmad" / "skf" / "scripts"
    scripts.mkdir(parents=True)
    for name in ("skf-render-stack-metadata.py", "skf-render-quick-metadata.py", "skf-render-metadata-stats.py"):
        shutil.copy2(SCRIPTS / name, scripts / name)
    data = tmp_path / "stack.json"
    data.write_text(json.dumps({"mode": "compose", "libraries": [{"name": "react", "confidence": "T1"}],
                                "integrations": []}), encoding="utf-8")
    home = tmp_path / "home"
    home.mkdir()
    env = {key: value for key, value in os.environ.items() if key != "PYTHONDONTWRITEBYTECODE"}
    env.update(HOME=str(home), USERPROFILE=str(home))
    done = subprocess.run([sys.executable, str(scripts / "skf-render-stack-metadata.py"), "metadata",
                           "--input", str(data), "--skf-root", str(scripts.parent)],
                          capture_output=True, text=True, env=env, timeout=60)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["skf_version"] == "unknown"
    assert sorted(path.name for path in scripts.iterdir()) == ["skf-render-metadata-stats.py",
                                                               "skf-render-quick-metadata.py",
                                                               "skf-render-stack-metadata.py"]
