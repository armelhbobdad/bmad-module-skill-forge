#!/usr/bin/env python3
"""Tests for read-command-surface.py (skf-test-skill coverage-check.md §2b): the commands a CLI's source declares,
read statically, and which surface decides the verdict.

`read` is pinned per form it reads (click, Typer, argparse, commander, yargs, a dispatch switch, cobra), and on
the two CLI skills of the 14.0.2 re-baseline (test/fixtures/command-surface): the excerpt of each tool's CLI
source reads the commands `read` found over the whole pinned tree. `select` is pinned rule by rule: 14.x adds the
command surface and takes nothing away, so only a run that would halt `indeterminate-surface` takes it on its own.
"""

from __future__ import annotations

import importlib.util
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).parents[2]
SCRIPTS = REPO_ROOT / "skills" / "skf-test-skill" / "scripts"
SCRIPT = SCRIPTS / "read-command-surface.py"
FIXTURES = REPO_ROOT / "test" / "fixtures" / "command-surface"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


mod = _load("skf_read_command_surface", SCRIPT)
reconcile = _load("skf_reconcile_for_command_surface", SCRIPTS / "reconcile-coverage.py")
compute = _load("skf_compute_score_for_command_surface", SCRIPTS / "compute-score.py")


def _tree(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def _names(result: dict) -> dict[str, list[str]]:
    return {c["name"]: c["aliases"] for c in result["commands"]}


# --------------------------------------------------------------------------
# read: Python
# --------------------------------------------------------------------------

CLICK = '''import click

@click.group()
def cli():
    """the program itself: no command"""

@cli.command()
def init_db():
    pass

@cli.command("serve")
@click.option("--port")
def run_server(port):
    pass

@cli.group(name="db")
def database():
    pass

@database.command()
def migrate_command():
    pass
'''


def test_click_commands_and_groups_take_their_names_and_paths(tmp_path):
    result = mod.read(str(_tree(tmp_path, {"app/cli.py": CLICK})))
    # the function name in lower case with `_` as `-`; click 8.2's suffix-less name as an alias
    assert _names(result) == {"init-db": [], "serve": [], "db": [], "db migrate-command": ["migrate"]}
    serve = next(c for c in result["commands"] if c["name"] == "serve")
    assert (serve["file"], serve["line"], serve["function"], serve["framework"]) == \
        ("app/cli.py", 11, "run_server", "click-or-typer")
    # a `group` decorator is click's alone; `@cli.command()` may be either framework's
    assert result["frameworks"] == {"click": 1, "click-or-typer": 3}


TYPER = '''import typer

app = typer.Typer()
users = typer.Typer()
app.add_typer(users, name="users")

@app.command()
def hello(name: str):
    pass

@users.command("create")
def create_user():
    pass
'''


def test_typer_sub_apps_prefix_their_commands_and_count_as_commands(tmp_path):
    result = mod.read(str(_tree(tmp_path, {"main.py": TYPER})))
    assert set(_names(result)) == {"hello", "users", "users create"}


ARGPARSE = '''import argparse

parser = argparse.ArgumentParser(prog="tool")
sub = parser.add_subparsers(dest="command")
deploy = sub.add_parser("deploy", aliases=["d"])
inner = deploy.add_subparsers()
inner.add_parser("status")
sub.add_parser("clean")
'''


def test_argparse_subparsers_nest_and_keep_their_aliases(tmp_path):
    result = mod.read(str(_tree(tmp_path, {"tool.py": ARGPARSE})))
    assert _names(result) == {"deploy": ["d"], "deploy status": [], "clean": []}


# --------------------------------------------------------------------------
# read: JavaScript and TypeScript
# --------------------------------------------------------------------------

COMMANDER = '''import { Command } from 'commander';
const program = new Command();
program.name('tool');
// program.command('commented') is not a declaration
const help = "program.command('quoted')";
program.command('build [dir]').alias('b').action(build);
const db = program.command('db');
db.command('migrate <to>').action(migrate);
program.command('<legacy>');
export const plugin = new Command('plugin');
'''


def test_commander_commands_aliases_and_bound_receivers(tmp_path):
    result = mod.read(str(_tree(tmp_path, {"src/cli.ts": COMMANDER})))
    # a placeholder word names no command; comments and strings declare none
    assert _names(result) == {"build": ["b"], "db": [], "db migrate": [], "plugin": []}
    assert {c["framework"] for c in result["commands"]} == {"commander"}


SWITCH = '''const [cmd, sub] = process.argv.slice(2);
switch (cmd) {
  case 'start':
  case 'run':
    start();
    break;
  case 'config': {
    switch (sub) {
      case 'get': get(); break;
      case 'set': set(); break;
    }
    break;
  }
  default:
    usage();
}
switch (mode) {
  case 'fast': break;
}
'''


def test_a_dispatch_switch_gives_commands_aliases_and_subcommands(tmp_path):
    result = mod.read(str(_tree(tmp_path, {"bin/tool.js": SWITCH})))
    # fall-through labels are one command; a switch on anything else declares none
    assert _names(result) == {"start": ["run"], "config": [], "config get": [], "config set": []}
    assert result["frameworks"] == {"dispatch-switch": 4}


# --------------------------------------------------------------------------
# read: Go
# --------------------------------------------------------------------------

COBRA = '''package create

func NewCmdCreate(f *Factory) *cobra.Command {
	cmd := &cobra.Command{
		Use:     "create [<name>]",
		Aliases: []string{"new"},
		Short:   "Create a thing",
	}
	return cmd
}
'''


def test_cobra_use_fields_take_their_constructor(tmp_path):
    result = mod.read(str(_tree(tmp_path, {"pkg/cmd/pr/create/create.go": COBRA,
                                           "pkg/cmd/issue/create/create.go": COBRA})))
    # one `create` per file: whose parent a static read of `Use:` does not know
    assert [(c["name"], c["file"], c["function"], c["functionLine"], c["aliases"]) for c in result["commands"]] == [
        ("create", "pkg/cmd/issue/create/create.go", "NewCmdCreate", 3, ["new"]),
        ("create", "pkg/cmd/pr/create/create.go", "NewCmdCreate", 3, ["new"]),
    ]


# --------------------------------------------------------------------------
# read: scope
# --------------------------------------------------------------------------


def test_tests_vendored_trees_and_out_of_scope_files_are_not_read(tmp_path):
    root = _tree(tmp_path, {"src/cli.ts": "program.command('real');\n",
                            "src/cli.test.ts": "program.command('in-a-test');\n",
                            "node_modules/x/index.js": "program.command('vendored');\n",
                            "scripts/dev.ts": "program.command('dev-only');\n"})
    assert set(_names(mod.read(str(root)))) == {"real", "dev-only"}
    brief = tmp_path / "skill-brief.yaml"
    brief.write_text("name: t\nscope:\n  type: full-library\n  include: ['src/**']\n  exclude: []\n",
                     encoding="utf-8")
    assert set(_names(mod.read(str(root), str(brief)))) == {"real"}


def test_a_source_with_no_framework_it_reads_has_no_command(tmp_path):
    result = mod.read(str(_tree(tmp_path, {"src/main.rs": "fn main() {}\n", "lib.py": "def f():\n    pass\n"})))
    assert result["commands"] == [] and result["frameworks"] == {}


# --------------------------------------------------------------------------
# The two CLI skills of the 14.0.2 re-baseline
# --------------------------------------------------------------------------


@pytest.mark.parametrize("skill, framework, count", [
    ("qmd-cli", "dispatch-switch", 35),
    ("skill-check-rules", "commander", 9),
])
def test_each_excerpt_reads_the_commands_of_the_whole_pinned_source(skill, framework, count):
    full = json.loads((FIXTURES / skill / "commands.json").read_text(encoding="utf-8"))
    excerpt = mod.read(str(FIXTURES / skill))
    key = lambda result: sorted((c["name"], tuple(c["aliases"]), c["framework"]) for c in result["commands"])  # noqa: E731
    assert key(excerpt) == key(full)
    assert full["frameworks"] == {framework: count}


def test_qmd_reads_its_nested_subcommands_and_leaves_the_skills_helper_switch():
    names = _names(mod.read(str(FIXTURES / "qmd-cli")))
    assert names["collection remove"] == ["rm"] and names["vsearch"] == ["vector-search"]
    assert names["context rm"] == ["remove"]
    # `skills list` and the rest live in a helper's own switch, outside any command's case: not read
    assert "skills" in names and not any(n.startswith("skills ") for n in names)
    # a switch on another value inside a case (`stopped.outcome`) declares no subcommand
    assert not any(n.startswith("mcp ") for n in names)


def _command_coverage(skill: str) -> dict:
    inventory = json.loads((FIXTURES / skill / "inventory.json").read_text(encoding="utf-8"))
    commands = json.loads((FIXTURES / skill / "commands.json").read_text(encoding="utf-8"))
    return reconcile.reconcile({"denominatorSource": "command", "commands": commands["commands"],
                                "exports": inventory["exports"]})


@pytest.mark.parametrize("skill, reference_app, documented, denominator, missing, score, verdict", [
    # its export score is 22.48 FAIL over 38 SDK barrel exports; the command surface is its shadow, or its
    # verdict when the brief asks for it
    ("qmd-cli", True, 34, 35, ["skill help"], 97.66, "PASS"),
    # 100 PASS on its export surface; the command surface agrees
    ("skill-check-rules", False, 9, 9, [], 100.0, "PASS"),
])
def test_the_re_baseline_skills_score_on_the_command_surface(skill, reference_app, documented, denominator,
                                                            missing, score, verdict):
    coverage = _command_coverage(skill)
    assert (coverage["documented"], coverage["denominator"], coverage["missing"]) == \
        (documented, denominator, missing)
    scores = dict.fromkeys(("signatureAccuracy", "typeCoverage", "coherence"), None if reference_app else 100.0)
    scored = compute.compute_score({"mode": "naive", "tier": "Deep", "threshold": 90, "referenceApp": reference_app,
                                    "scores": {**scores, "coherence": None,
                                               "exportCoverage": coverage["exportCoverage"],
                                               "externalValidation": 100.0}})
    assert (scored["totalScore"], scored["result"]) == (score, verdict)


# --------------------------------------------------------------------------
# select
# --------------------------------------------------------------------------

COMMANDS = {"commands": [{"name": "build", "file": "src/cli.ts", "line": 3}]}
BARREL = {"denominator": {"branch": "barrel", "surfaceSet": "all"}, "sets": {"all": ["a", "b"]}}
EMPTY_BARREL = {"denominator": {"branch": "barrel", "surfaceSet": "all"}, "sets": {"all": []}}


@pytest.mark.parametrize("case, kwargs, verdict, why, shadow", [
    # rule 5: a run that gets an export score keeps it, and shows the command score beside it
    ("default", {"surface": BARREL}, "export", "default", "command"),
    # rule 3: the run used to halt `indeterminate-surface`; the commands now score it
    ("halt-now-scores", {"surface": EMPTY_BARREL}, "command", "no-export-surface", None),
    ("scalar-zero", {"surface": {"denominator": {"branch": "scalar"}},
                     "coverage_inputs": {"effectiveDenominator": 0}}, "command", "no-export-surface", None),
    # rule 4: asked for, by the flag or the brief; the flag wins
    ("flag", {"surface": BARREL, "requested": "command"}, "command", "requested", "export"),
    ("brief", {"surface": BARREL, "brief_value": "command"}, "command", "requested", "export"),
    ("flag-over-brief", {"surface": BARREL, "requested": "export", "brief_value": "command"},
     "export", "default", "command"),
    # an export surface asked for keeps the halt it had
    ("export-keeps-halt", {"surface": EMPTY_BARREL, "requested": "export"}, "export", "default", None),
    # rules 1 and 2: no command surface to show
    ("docs-only", {"surface": BARREL, "requested": "command", "docs_only": True}, "export", "default", None),
    ("stack", {"surface": EMPTY_BARREL, "stack": True}, "export", "default", None),
])
def test_select_follows_its_rules(case, kwargs, verdict, why, shadow):
    out = mod.select(COMMANDS, **kwargs)
    assert (out["verdict"], out["why"], out["shadow"]) == (verdict, why, shadow)


def test_select_without_commands_keeps_the_export_surface_and_says_why():
    out = mod.select({"commands": []}, EMPTY_BARREL, requested="command")
    assert (out["verdict"], out["shadow"], out["commandCount"]) == ("export", None, 0)
    assert "found no command declaration" in out["notes"][0]


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, encoding="utf-8")


def test_the_cli_reads_the_brief_key_and_refuses_a_value_it_does_not_know(tmp_path):
    commands, surface, out = tmp_path / "commands.json", tmp_path / "surface.json", tmp_path / "choice.json"
    commands.write_text(json.dumps(COMMANDS), encoding="utf-8")
    surface.write_text(json.dumps(BARREL), encoding="utf-8")
    brief = tmp_path / "skill-brief.yaml"
    brief.write_text("name: t\nscope:\n  coverage_surface: command\n", encoding="utf-8")
    proc = _run("select", "--commands", str(commands), "--surface", str(surface), "--brief", str(brief),
                "--output", str(out))
    assert proc.returncode == 0, proc.stderr
    choice = json.loads(out.read_text(encoding="utf-8"))
    assert (choice["verdict"], choice["requestedBy"]) == ("command", "brief")
    brief.write_text("name: t\nscope:\n  coverage_surface: pattern\n", encoding="utf-8")
    proc = _run("select", "--commands", str(commands), "--surface", str(surface), "--brief", str(brief),
                "--output", str(out))
    assert proc.returncode == 1 and "scope.coverage_surface is 'pattern'" in proc.stderr


def test_the_cli_writes_the_read_and_prints_its_summary(tmp_path):
    out = tmp_path / "commands.json"
    proc = _run("read", "--source-root", str(FIXTURES / "skill-check-rules"), "--output", str(out))
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["commands"] == 9
    assert len(json.loads(out.read_text(encoding="utf-8"))["commands"]) == 9
    assert _run("read", "--source-root", str(tmp_path / "missing"), "--output", str(out)).returncode == 1


# --------------------------------------------------------------------------
# The step files run these scripts as written
# --------------------------------------------------------------------------

COVERAGE_CHECK = REPO_ROOT / "skills" / "skf-test-skill" / "references" / "coverage-check.md"
# the command surface's text is carved out of coverage-check.md, which keeps to its size budget (#600)
COVERAGE_BRANCHES = COVERAGE_CHECK.with_name("coverage-check-branches.md")


def _commands(text: str, prefix: str) -> list[list[str]]:
    """Each command line of `text` that starts with `prefix`, its optional `[...]` groups kept as plain flags,
    `{coverage_surface}` a surface and each other `{placeholder}` a path."""
    found = []
    for line in text.splitlines():
        if line.strip().startswith(prefix):
            words = line.strip()[len(prefix):].replace("[", "").replace("]", "")
            words = re.sub(r"\{(\w+)\}", r"x-\1", words.replace("{coverage_surface}", "command"))
            found.append(shlex.split(words))
    return found


def test_coverage_check_runs_the_reader_and_the_choice_with_flags_they_take():
    text = COVERAGE_CHECK.read_text(encoding="utf-8")
    branches = COVERAGE_BRANCHES.read_text(encoding="utf-8")
    assert "commandSurfaceScript: 'scripts/read-command-surface.py'" in text
    # §2b and §2c load the carved sections
    assert "load `{coverageBranchesFile}` and follow its **Command Surface** section." in text
    assert "load `{coverageBranchesFile}` and follow its **Command Branch** section." in text
    assert "## Command Surface\n" in branches and "## Command Branch\n" in branches
    text = branches
    commands = _commands(text, "uv run {commandSurfaceScript} ")
    assert [c[0] for c in commands] == ["read", "select"]
    for argv in commands:
        mod._build_parser().parse_args(argv)
    [branch] = _commands(text, "uv run {reconcileScript} --denominator-source command ")
    reconcile._build_parser().parse_args(["--denominator-source", "command", *branch])
    # the HALT the command surface replaces names the choice
    assert "AND the surface choice is not `command`:** HALT" in COVERAGE_CHECK.read_text(encoding="utf-8")
    assert "`surface-choice.json` `verdict` is the surface choice" in branches
