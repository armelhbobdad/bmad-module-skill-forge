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
        ("app/cli.py", 11, "run_server", "click")
    # a command decorated on a click group is click's; the root group is the program, listed as not counted
    assert result["frameworks"] == {"click": 4}
    assert [(c["name"], c["why"]) for c in result["notCounted"]] == [("cli", "program")]
    assert all(c["parentKnown"] for c in result["commands"])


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


GH_ROOT = """package root
import (
	"github.com/spf13/cobra"
	prCmd "github.com/cli/cli/v2/pkg/cmd/pr"
	authCmd "github.com/cli/cli/v2/pkg/cmd/auth"
	telemetryCmd "github.com/cli/cli/v2/pkg/cmd/send-telemetry"
)
func NewCmdRoot(f *Factory) *cobra.Command {
	cmd := &cobra.Command{
		Use: "gh <command> <subcommand> [flags]",
	}
	cmd.AddCommand(prCmd.NewCmdPR(f))
	cmd.AddCommand(authCmd.NewCmdAuth(f))
	cmd.AddCommand(telemetryCmd.NewCmdSendTelemetry(f))
	return cmd
}
"""
GH_PR = """package pr
import (
	"github.com/spf13/cobra"
	cmdMerge "github.com/cli/cli/v2/pkg/cmd/pr/merge"
	cmdCreate "github.com/cli/cli/v2/pkg/cmd/pr/create"
	"github.com/cli/cli/v2/pkg/cmdutil"
)
func NewCmdPR(f *Factory) *cobra.Command {
	cmd := &cobra.Command{
		Use: "pr <command>",
	}
	cmdutil.AddGroup(cmd, "General commands", cmdCreate.NewCmdCreate(f, nil), cmdMerge.NewCmdMerge(f, nil))
	return cmd
}
"""
GH_LEAF = """package {pkg}
import "github.com/spf13/cobra"
func NewCmd{fn}(f *Factory, runF func() error) *cobra.Command {{
	cmd := &cobra.Command{{
		Use:     "{use}",
		Aliases: []string{{"{alias}"}},
	}}
	return cmd
}}
"""
# The constructor returns `leaf`; the `return cmd` of the closure inside it is the closure's.
GH_MERGE = """package merge
import "github.com/spf13/cobra"
func NewCmdMerge(f *Factory, runF func() error) *cobra.Command {
	leaf := &cobra.Command{
		Use:     "merge [<number>]",
		Aliases: []string{"m"},
	}
	leaf.AddCommand(func() *cobra.Command {
		cmd := &cobra.Command{Use: "view"}
		return cmd
	}())
	return leaf
}
"""
GH_AUTH = """package auth
import (
	"github.com/spf13/cobra"
	authLoginCmd "github.com/cli/cli/v2/pkg/cmd/auth/login"
)
func NewCmdAuth(f *Factory) *cobra.Command {
	cmd := &cobra.Command{Use: "auth <command>"}
	loginCmd := authLoginCmd.NewCmdLogin(f, nil)
	cmd.AddCommand(loginCmd)
	cmd.AddCommand(&cobra.Command{Use: "git-credential", Hidden: true})
	return cmd
}
"""
GH_TELEMETRY = """package telemetry
import "github.com/spf13/cobra"
func NewCmdSendTelemetry(f *Factory) *cobra.Command {
	return &cobra.Command{
		Use:    "send-telemetry",
		Hidden: true,
	}
}
"""


def _gh_tree(root: Path) -> Path:
    return _tree(root, {
        "pkg/cmd/root/root.go": GH_ROOT, "pkg/cmd/pr/pr.go": GH_PR, "pkg/cmd/auth/auth.go": GH_AUTH,
        "pkg/cmd/send-telemetry/send_telemetry.go": GH_TELEMETRY,
        "pkg/cmd/pr/merge/merge.go": GH_MERGE,
        "pkg/cmd/pr/create/create.go": GH_LEAF.format(pkg="create", fn="Create", use="create", alias="new"),
        "pkg/cmd/auth/login/login.go": GH_LEAF.format(pkg="login", fn="Login", use="login", alias="signin"),
    })


def test_cobra_commands_take_their_parents_from_the_add_command_calls_across_packages(tmp_path):
    """gh's layout: each package's constructor returns its command, and the parent's package adds it by import
    path (`AddCommand`, gh's `cmdutil.AddGroup`, a variable assigned from a constructor). A closure's own
    `return cmd` is not the constructor's."""
    result = mod.read(str(_gh_tree(tmp_path)))
    assert _names(result) == {"pr": [], "pr create": ["new"], "pr merge": ["m"], "pr merge view": [], "auth": [],
                              "auth login": ["signin"]}
    assert all(c["parentKnown"] for c in result["commands"])
    merge = next(c for c in result["commands"] if c["name"] == "pr merge")
    assert (merge["file"], merge["line"], merge["function"], merge["functionLine"]) == \
        ("pkg/cmd/pr/merge/merge.go", 5, "NewCmdMerge", 3)
    view = next(c for c in result["commands"] if c["name"] == "pr merge view")
    assert (view["line"], view["function"]) == (9, "NewCmdMerge")
    # the root is the program; `Hidden: true` leaves a command, and whatever sits under it, out
    assert [(c["name"], c["why"]) for c in result["notCounted"]] == [
        ("auth git-credential", "hidden"), ("gh", "program"), ("send-telemetry", "hidden")]


def test_a_cobra_command_no_call_adds_is_read_with_its_parent_unknown(tmp_path):
    result = mod.read(str(_tree(tmp_path, {"pkg/cmd/pr/merge/merge.go": GH_LEAF.format(
        pkg="merge", fn="Merge", use="merge", alias="m")})))
    assert [(c["name"], c["parentKnown"]) for c in result["commands"]] == [("merge", False)]


COBRA_INIT = {"cmd/root.go": """package cmd
import "github.com/spf13/cobra"
var rootCmd = &cobra.Command{Use: "app"}
func Execute() error { return rootCmd.Execute() }
""", "cmd/serve.go": """package cmd
import "github.com/spf13/cobra"
var serveCmd = &cobra.Command{
	Use: "serve",
}
func init() {
	rootCmd.AddCommand(serveCmd)
}
"""}


def test_cobra_cli_package_variables_added_in_init_hang_under_the_root(tmp_path):
    result = mod.read(str(_tree(tmp_path, COBRA_INIT)))
    assert [(c["name"], c["parentKnown"]) for c in result["commands"]] == [("serve", True)]
    assert [(c["name"], c["why"]) for c in result["notCounted"]] == [("app", "program")]


COBRA_INLINE = """package cmd
import "github.com/spf13/cobra"
func init() {
	cfg := &cobra.Command{Use: "config"}
	cfg.AddCommand(&cobra.Command{
		Use: "get",
		Run: func(cmd *cobra.Command, args []string) {
			doGet()
		},
	})
	cfg.AddCommand(&cobra.Command{
		Use: "set",
		Run: func(cmd *cobra.Command, args []string) {
			doSet()
		},
	})
	rootCmd.AddCommand(cfg)
}
"""


def test_a_cobra_literal_span_ends_before_the_next_literal_its_function_declares(tmp_path):
    """A citation of `set` (line 14) cannot credit `get`, though one `init()` declares both."""
    result = mod.read(str(_tree(tmp_path, {**COBRA_INIT, "cmd/inline.go": COBRA_INLINE})))
    spans = {c["name"]: (c["line"], c["end"]) for c in result["commands"] if c["file"] == "cmd/inline.go"}
    assert spans == {"config": (4, 4), "config get": (6, 10), "config set": (12, 18)}


HIDDEN = {
    "py/cli.py": """import argparse, click, typer
@click.group()
def cli():
    pass
@cli.command(hidden=True)
def internal():
    pass
@cli.group(hidden=True)
def debug():
    pass
@debug.command()
def dump():
    pass
@cli.command()
def public():
    pass
app = typer.Typer()
@app.command("run-daemon", hidden=True)
def run_daemon():
    pass
@app.command()
def index():
    pass
@app.command()
def status():
    pass
parser = argparse.ArgumentParser()
sub = parser.add_subparsers()
sub.add_parser("secret", help=argparse.SUPPRESS)
sub.add_parser("shown")
""",
    "js/cli.ts": """import { Command } from 'commander';
const program = new Command();
program.command('secret', { hidden: true }).action(f);
program.command('quiet').hideHelp().action(f);
program.command('open').action(f);
program.parse();
""",
    "js/yargs.js": """const yargs = require('yargs');
yargs(process.argv.slice(2))
  .command('internal', false, () => {}, () => {})
  .command('serve', 'start the server', () => {}, () => {})
  .argv;
""",
}


def test_hidden_commands_and_the_commands_under_them_are_listed_as_not_counted(tmp_path):
    result = mod.read(str(_tree(tmp_path, HIDDEN)))
    assert set(_names(result)) == {"public", "index", "status", "shown", "open", "serve"}
    assert sorted((c["name"], c["why"]) for c in result["notCounted"]) == [
        ("cli", "program"), ("debug", "hidden"), ("debug dump", "hidden"), ("internal", "hidden"),
        ("internal", "hidden"), ("quiet", "hidden"), ("run-daemon", "hidden"), ("secret", "hidden"),
        ("secret", "hidden")]


YARGS = """const yargs = require('yargs');
yargs(process.argv.slice(2))
  .command(['serve [port]', 's'], 'start the server', (y) => y.positional('port', {}), (argv) => {})
  .command('build', 'build the site', () => {}, (argv) => {})
  .alias('h', 'help')
  .alias('v', 'version')
  .help()
  .argv;
"""


def test_yargs_aliases_come_from_the_array_form_never_from_a_top_level_alias(tmp_path):
    result = mod.read(str(_tree(tmp_path, {"src/cli.js": YARGS})))
    # `.alias('h', 'help')` is an option alias of the program, not one of `build`
    assert _names(result) == {"serve": ["s"], "build": []}
    assert result["frameworks"] == {"yargs": 2}
    serve = next(c for c in result["commands"] if c["name"] == "serve")
    assert (serve["line"], serve["end"]) == (3, 3)


SPANS = """import { Command } from 'commander';
const program = new Command();
program.command('alpha').action(runAlpha);

function runAlpha() {
  console.log('alpha');
}

function runBeta() {
  console.log('beta');
}

addShared(
  program
    .command('beta')
    .alias('b'),
).action(runBeta);
program.parse();
"""


def test_a_commander_span_ends_with_its_own_statement(tmp_path):
    """A helper between two registrations is no part of the one before: a citation of `runBeta` cannot credit
    `alpha`. A chain wrapped in a helper's call goes on after its parentheses."""
    result = mod.read(str(_tree(tmp_path, {"src/cli.ts": SPANS})))
    spans = {c["name"]: (c["line"], c["end"], c["aliases"]) for c in result["commands"]}
    assert spans == {"alpha": (3, 3, []), "beta": (15, 17, ["b"])}


NESTED_COMMANDER = """import { Command } from 'commander';
const program = new Command('mytool');
program.version('1.0.0');
const db = new Command('db');
db.command('migrate').action(() => {});
db.command('seed').action(() => {});
program.addCommand(db);
program.command('serve').action(() => {});
program.parse();
"""


def test_a_commander_command_variable_prefixes_its_subcommands_and_the_program_is_no_command(tmp_path):
    result = mod.read(str(_tree(tmp_path, {"src/cli.ts": NESTED_COMMANDER,
                                           "src/plugin.ts": "import { register } from './x';\n"
                                                            "export function add(parent) {\n"
                                                            "  parent.command('extra').action(f);\n}\n"})))
    assert [(c["name"], c["parentKnown"]) for c in result["commands"]] == [
        ("db", True), ("db migrate", True), ("db seed", True), ("serve", True), ("extra", False)]
    assert [(c["name"], c["why"]) for c in result["notCounted"]] == [("mytool", "program")]


SCOPED_RECEIVERS = """import { Command } from 'commander';
function registerDb(program: Command) {
  const cmd = program.command('db');
  cmd.command('migrate').action(() => {});
}
function registerUser(program: Command) {
  const cmd = program.command('user');
  cmd.command('add').action(() => {});
}
function makeCache() {
  const cmd = new Command('cache');
  cmd.command('clear').action(() => {});
  return cmd;
}
function attach(cmd: Command) {
  cmd.command('extra').action(() => {});
}
"""


def test_a_commander_receiver_is_the_binding_in_scope_where_it_is_used(tmp_path):
    """Each register function's own `const cmd`; a parameter of the same name binds nothing."""
    result = mod.read(str(_tree(tmp_path, {"src/cli.ts": SCOPED_RECEIVERS})))
    assert [(c["name"], c["parentKnown"]) for c in result["commands"]] == [
        ("db", True), ("db migrate", True), ("user", True), ("user add", True), ("cache", False),
        ("cache clear", False), ("extra", False)]


SPLIT_CLICK = {
    "tool/main.py": """import click
from tool import users

@click.group()
def cli():
    pass

@cli.group()
def db():
    pass

@click.group(name="admin")
def admin_group():
    pass

cli.add_command(admin_group)
cli.add_command(users.users_group, name="users")
""",
    "tool/db_cmds.py": """from tool.main import db

@db.command()
def migrate():
    pass
""",
    "tool/users.py": """import click

@click.group()
def users_group():
    pass

@users_group.command()
def create():
    pass
""",
    "tool/plugins.py": """from somewhere_else import grp

@grp.command()
def plug():
    pass
""",
}


def test_click_groups_link_across_modules_and_an_unseen_parent_is_marked(tmp_path):
    result = mod.read(str(_tree(tmp_path, SPLIT_CLICK)))
    assert {c["name"]: c["parentKnown"] for c in result["commands"]} == {
        "db": True, "db migrate": True, "admin": True, "users": True, "users create": True, "plug": False}
    assert [(c["name"], c["why"]) for c in result["notCounted"]] == [("cli", "program")]


TYPER_SUBAPPS = {
    "src/tool/main.py": """import typer
from tool import items
from tool.users import app as users_app
app = typer.Typer()
db_app = typer.Typer(name="db")
app.add_typer(db_app)
app.add_typer(users_app, name="users")
app.add_typer(items.app)

@db_app.command()
def migrate():
    pass

@app.command()
def serve():
    pass
""",
    "src/tool/users.py": """import typer
app = typer.Typer()

@app.command()
def create():
    pass
""",
    "src/tool/items.py": """import typer
app = typer.Typer()

@app.command()
def add():
    pass
""",
}


def test_typer_sub_apps_take_their_names_from_add_typer_or_the_typer_and_merge_without_one(tmp_path):
    result = mod.read(str(_tree(tmp_path, TYPER_SUBAPPS)))
    # `Typer(name="db")` names a sub-app added without `name=`; one with no name anywhere merges into its parent
    assert set(_names(result)) == {"db", "db migrate", "users", "users create", "add", "serve"}
    assert all(c["parentKnown"] for c in result["commands"])
    assert {c["framework"] for c in result["commands"]} == {"typer"}


def test_a_typer_program_with_one_command_runs_it_as_itself(tmp_path):
    result = mod.read(str(_tree(tmp_path, {"cli.py": "import typer\napp = typer.Typer()\n@app.command()\n"
                                                     "def main(name: str):\n    pass\n"})))
    assert result["commands"] == [] and [(c["name"], c["why"]) for c in result["notCounted"]] == [("main", "program")]


REEXPORTS = {
    "tool/__init__.py": "",
    "tool/main.py": """import click
import typer
from tool.commands import users_app, db
app = typer.Typer()
app.add_typer(users_app, name="users")

@app.command()
def serve():
    pass

@click.group()
def cli():
    pass

cli.add_command(db)
""",
    "tool/commands/__init__.py": "from .users import users_app\nfrom .db import db\n",
    "tool/commands/users.py": """import typer
users_app = typer.Typer()

@users_app.command()
def create():
    pass
""",
    "tool/commands/db.py": """import click

@click.group()
def db():
    pass

@db.command()
def migrate():
    pass
""",
}


def test_a_sub_app_or_group_a_package_re_exports_hangs_under_its_parent(tmp_path):
    result = mod.read(str(_tree(tmp_path, REEXPORTS)))
    assert {c["name"]: c["parentKnown"] for c in result["commands"]} == {
        "users": True, "users create": True, "serve": True, "db": True, "db migrate": True}
    assert [(c["name"], c["why"]) for c in result["notCounted"]] == [("cli", "program")]


def test_a_sub_app_the_reader_cannot_find_is_still_the_command_add_typer_names(tmp_path):
    """Its parent holds a sub-app, so the parent's one command is no program."""
    result = mod.read(str(_tree(tmp_path, {"tool/main.py": "import typer\nfrom elsewhere import users_app\n"
                                                           "app = typer.Typer()\n"
                                                           "app.add_typer(users_app, name=\"users\")\n"
                                                           "@app.command()\ndef serve():\n    pass\n"})))
    assert [(c["name"], c["framework"]) for c in result["commands"]] == [("users", "typer"), ("serve", "typer")]
    assert result["notCounted"] == []


def test_a_typer_app_with_commands_in_other_modules_is_no_one_command_program(tmp_path):
    result = mod.read(str(_tree(tmp_path, {
        "tool/app.py": "import typer\napp = typer.Typer()\n@app.command()\ndef serve():\n    pass\n",
        "tool/build.py": "from tool.app import app\n@app.command()\ndef build():\n    pass\n"})))
    assert set(_names(result)) == {"serve", "build"} and result["notCounted"] == []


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

COMMANDS = {"commands": [{"name": "build", "file": "src/cli.ts", "line": 3, "framework": "commander"}]}
SWITCH_ONLY = {"commands": [{"name": "editor.format", "file": "src/server.ts", "line": 4,
                             "framework": "dispatch-switch"}]}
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


def test_a_dispatch_switch_alone_keeps_the_halt_unless_the_command_surface_is_asked_for():
    """A `switch (cmd)` is no sign of a CLI by itself (a webview's message handler): with an empty export surface,
    the run halts `indeterminate-surface` as it did, and the note says how to opt in."""
    out = mod.select(SWITCH_ONLY, EMPTY_BARREL)
    assert (out["verdict"], out["why"], out["shadow"]) == ("export", "default", None)
    assert "dispatch switch only" in out["notes"][0] and "`--surface=command`" in out["notes"][0]
    for kwargs in ({"requested": "command"}, {"brief_value": "command"}):
        asked = mod.select(SWITCH_ONLY, EMPTY_BARREL, **kwargs)
        assert (asked["verdict"], asked["why"]) == ("command", "no-export-surface")
    # with a framework's declaration, the switch happens on its own, and the halt's scope advice stays a note
    framework = mod.select(COMMANDS, EMPTY_BARREL)
    assert (framework["verdict"], framework["why"]) == ("command", "no-export-surface")
    assert "check `scope.include` in the brief" in framework["notes"][0]
    assert "Signature Accuracy and Type Coverage are skipped" in framework["notes"][0]


def test_a_halt_s_note_names_the_commands_found_and_the_flag_that_scores_them():
    """L402: the run halted with fixed text, so a user never learned that commands were found. The halt message ends
    with the notes, so each note of a run that found commands names them, ten at most, and the flag."""
    switch = [{"name": f"do-{n}", "framework": "dispatch-switch"} for n in range(12)]
    [note] = mod.select({"commands": switch}, EMPTY_BARREL)["notes"]
    assert "`do-0`, `do-1`," in note and "`do-9` and 2 more" in note and "`do-10`" not in note
    assert "`--surface=command`" in note
    for kwargs in ({"requested": "export"}, {"brief_value": "export"}):
        out = mod.select(COMMANDS, EMPTY_BARREL, **kwargs)
        assert (out["verdict"], out["exportDenominator"]) == ("export", 0)
        [note] = out["notes"]
        assert all(f"`{c['name']}`" in note for c in COMMANDS["commands"]) and "`--surface=command`" in note
        assert "dispatch switch" not in note
        # a webview's message handler is no CLI: the same caution as without the request
        [note] = mod.select({"commands": switch}, EMPTY_BARREL, **kwargs)["notes"]
        assert "in a dispatch switch only, which a program that is no CLI may hold too" in note


def test_select_without_commands_keeps_the_export_surface_and_says_why():
    out = mod.select({"commands": []}, EMPTY_BARREL, requested="command")
    assert (out["verdict"], out["shadow"], out["commandCount"]) == ("export", None, 0)
    assert "found no command declaration" in out["notes"][0]


def _extraction(**keys) -> dict:
    return {"status": "ok", "exports": [], "files_by_language": {"javascript": 2}, "warnings": [],
            "entry_points": {"status": "empty-barrel"}, **keys}


HALTS = {"verdict": "export", "exportDenominator": 0}
READS = {"readCommonjs": True, "notes": ["the export surface counts no name yet: the runner reads the package's CommonJS "
                                         "modules before the run goes on or halts"]}


@pytest.mark.parametrize("choice, extraction, keys", [
    # the run would halt, and its JavaScript was read for ES module exports alone
    (HALTS, _extraction(), READS),
    (HALTS, _extraction(files_by_language={"c": 3, "typescript": 1}), READS),
    # a run that gets a verdict keeps it
    ({"verdict": "command", "exportDenominator": 0}, _extraction(), {}),
    ({"verdict": "export", "exportDenominator": 3}, _extraction(), {}),
    ({"verdict": "export", "exportDenominator": None}, _extraction(), {}),
    # reading CommonJS could add nothing
    (HALTS, _extraction(files_by_language={"python": 3}), {}),
    (HALTS, _extraction(exports=[{"export_name": "a"}]), {}),
    (HALTS, _extraction(status="no-ast-grep"), {}),
    (HALTS, _extraction(status="incomplete"), {}),
    # read once: what the second pass could not read is for the report, or the halt's message
    (HALTS, _extraction(entry_points={"commonjs": True}, warnings=["left"]), {"commonjsWarnings": ["left"]}),
    ({"verdict": "export", "exportDenominator": 3}, _extraction(entry_points={"commonjs": True}, warnings=["left"]),
     {"commonjsWarnings": ["left"]}),
    (HALTS, _extraction(entry_points={"commonjs": False}, warnings=["a star"]), {}),
], ids=["halts", "a-second-language", "command", "names", "no-denominator", "no-javascript", "exports", "no-ast-grep",
        "incomplete", "still-halts", "scores", "not-read"])
def test_an_extraction_says_whether_commonjs_is_read_before_the_halt(choice, extraction, keys):
    assert mod.commonjs_keys(choice, extraction) == keys


@pytest.mark.parametrize("framework, flags", [("commander", ["--requested", "export"]), ("dispatch-switch", [])])
def test_no_note_says_a_run_halts_that_goes_on_to_read_commonjs(tmp_path, framework, flags):
    paths = {name: tmp_path / f"{name}.json" for name in ("commands", "surface", "extraction", "output")}

    def notes(**keys) -> list[str]:
        for name, data in (("commands", {"commands": [{"name": "go", "framework": framework}]}),
                           ("surface", EMPTY_BARREL), ("extraction", _extraction(**keys))):
            paths[name].write_text(json.dumps(data), encoding="utf-8")
        proc = _run("select", *[word for name, path in paths.items() for word in (f"--{name}", str(path))], *flags)
        assert proc.returncode == 0, proc.stderr
        return json.loads(paths["output"].read_text(encoding="utf-8"))["notes"]
    assert notes() == READS["notes"]
    [halts] = notes(entry_points={"commonjs": True})
    assert "the run halts `indeterminate-surface`" in halts


def _read_names(counted: list[str], found: list[str] = (), others: dict | None = None, branch: str = "barrel",
                members: list[str] = (), **keys) -> dict:
    """A surface read from CommonJS modules, whose set `root` the run counts."""
    return {"denominator": {"branch": branch, "surfaceSet": "root"}, "sets": {"all": [*counted, *found], "root": counted},
            "extraction": {"commonjs": [], "otherNames": others or {}, "members": list(members)}, **keys}


def _entry(item: object) -> object:
    """A documented name, or a member with its owner, as the inventory gives it."""
    if isinstance(item, tuple):
        return {"name": item[0], "kind": "method", "owner": item[1]}
    return {"name": item, "kind": "function"} if isinstance(item, str) else item


@pytest.fixture
def choose(tmp_path):
    """What `select` chooses for a run that read CommonJS, or None for one that passes no inventory."""
    def choice(surface: dict, documented: list | None, *flags: str, commands: list[dict] = (), **read) -> dict:
        files = {"commands": {"commands": list(commands)}, "surface": surface,
                 "extraction": _extraction(entry_points={"commonjs": True}, **read),
                 "coverage-inputs": {"effectiveDenominator": len(surface["sets"]["root"])}}  # the scalar branch's count
        if documented is not None:
            files["inventory"] = {"exports": [*map(_entry, documented), "no entry"]}
        argv = ["select", *flags, "--output", str(tmp_path / "choice.json")]
        for name, data in files.items():
            (tmp_path / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
            argv += [f"--{name}", str(tmp_path / f"{name}.json")]
        assert mod.main(argv) == 0
        return json.loads((tmp_path / "choice.json").read_text(encoding="utf-8"))
    return choice


ONE = {"run": ["theTool"]}
OUT = {"outsideScope": [{"name": "x"}, {"name": "y"}, "z"]}


# The names a surface counts and others it found, then the skills that stop the run and the ones that do not.
@pytest.mark.parametrize("branch", ["barrel", "scalar"])
@pytest.mark.parametrize("surface, stop, go_on", [
    (dict(counted=["run"], others=ONE), [["wrapped"], [], ["run", "theTool", "x", "y"]], [["run"], ["theTool"], ["theTool", "x"]]),
    (dict(counted=["a", "b", "c"]), [["x"], ["a", "x", "y"]], [["a", "x"], ["a", "b", "x", "y"], ["a", {"name": ["x"]}]]),
    (dict(counted=["a"], found=["b", "c"]), [["b", "c"]], [["a", "b", "x", "y"]]),
    (dict(counted=[], found=["b"]), [["b"]], []),
    (dict(counted=["a"], exports=[{"name": "b"}, {"name": None}, "x"]), [["b"]], [["a", "b", "x", "y"]]),
    (dict(counted=["a"], excluded=OUT), [["x"], ["a", "x", "v", "w"]], [["a", "x", "y"], ["a", "x", "y", "v"]]),
    (dict(counted=["x"], excluded=OUT), [["y"]], [["x"], ["x", "y", "v"]]),
    (dict(counted=["run", "on"], others=ONE, members=["run.on", "theTool.on", "run.gone", "run.lost"]),
     [[("on", "other")], [("on", None), ("on", ["run"])], [("off", "run")]],
     [[("on", "theTool"), ("off", "theTool"), ("end", "run")], [("on", "run")], ["run", ("gone", "run"), ("lost", "run")]]),
    (dict(counted=["run", "on"], others=ONE, members=["theTool.on"]), [[("on", "run")], ["run", ("on", "run"), "x", "y"]],
     [[("on", "theTool")], ["run", ("on", "run"), "x"]]),
    (dict(counted=["run"], found=["on"], others=ONE, members=["run.on"]), [[("on", "run")]], [["run", ("on", "run"), "x", "y"]]),
    (dict(counted=["a"]), [[{"name": "a", "kind": "command"}], [{"name": "a", "kind": "tool"}]],
     [["a", {"name": "go", "kind": "command"}, {"name": "ask", "kind": "tool"}]]),
], ids=["one-value", "several", "found-and-not-counted", "none-counted", "no-set-holds-it", "scoped-out",
        "scoped-out-and-counted", "members", "members-of-the-instances-too", "a-member-not-counted", "commands"])
def test_a_run_stops_when_the_names_read_and_the_skill_s_disagree(choose, branch, surface, stop, go_on):
    """verdicts-1, verdicts-2: readable-stream ended at 0 of 1 and enhanced-resolve at 1 of 3, where the reading had
    found side names only, and split2 at 0 of 1 on the scalar branch. 14.1.0 stopped."""
    surface = _read_names(branch=branch, **surface)
    for documented in go_on:
        goes = choose(surface, documented)
        assert (goes["exportDenominator"], "commonjsStop" in goes) == (len(surface["sets"]["root"]), False), documented
    for documented in stop:
        stopped = choose(surface, documented)
        assert (stopped["exportDenominator"], "commonjsStop" in stopped) == (0, True), documented


def test_only_a_run_that_read_commonjs_stops_so(choose):
    """Names ast-grep or a fallback scan found are what the source exports, and a skill that names none of them fails."""
    surface = _read_names(["a"])
    assert choose(surface, ["x"])["exportDenominator"] == 0
    for extraction in ({"status": "ok"}, None):
        goes = choose({**surface, "extraction": extraction}, ["x"])
        assert (goes["exportDenominator"], "commonjsStop" in goes) == (1, False)
    for documented, flags in ((None, []), (["x"], ["--stack"]), (["x"], ["--docs-only"])):
        assert "commonjsStop" not in choose(surface, documented, *flags)
    # no name read at all: the halt 14.1.0 gave, with the runner's warnings
    none = choose(_read_names([]), ["x"], warnings=["left"])
    assert (none["exportDenominator"], "commonjsStop" in none, none["commonjsWarnings"]) == (0, False, ["left"])


COUNTS = "The exports the run counts, read from the package's CommonJS modules, are "
DOCUMENT = " Document the names the run counts, then test again."
LACKS = " If the package does not export the names the reading lacks, take them out; if it does, "
CANNOT = "SKF cannot read them without running the code."
NOTHING = "no change to the skill helps: "
OUTNUMBER = " A run goes on only when the names the reading lacks do not outnumber the names it holds."
GOES_BY = ("The only export the run counts is a function or class the source calls `run`, and the code that requires it "
           "picks its name: it goes by `run`, `theTool`. Document it under one of these names, then test again.")
SCOPE = ("The brief's `scope` leaves out {}: change its `include` or `exclude` to bring in what the skill documents, document "
         "the names the run counts, then test again. ")
# members-and-text-3: the member may be the export, or a method the instances have
MEMBER = ", and the skill writes only "
OWN_NAME = (": if it means the export, and not a method of an instance, document it under its own name, then test again. ")


@pytest.mark.parametrize("surface, documented, text", [
    # the one function, under no name that was read
    (dict(counted=["run"], found=["b"], others={"run": ["theTool", "default"]}), ["wrapped"],
     "The skill documents `wrapped`, and the reading lacks `wrapped`. " + GOES_BY.replace("by `run`", "by `default`, `run`")),
    (dict(counted=["run"], others=ONE), [{"name": ["x"], "kind": "function"}], "The skill documents no export. " + GOES_BY),
    # code-texts-3: the next run would stop on these, so the first one names them
    (dict(counted=["run"], others=ONE), ["Writable", "Readable", "Duplex"],
     "The skill documents `Duplex`, `Readable`, `Writable`, and the reading lacks `Duplex`, `Readable`, `Writable`. "
     + GOES_BY + LACKS + NOTHING + CANNOT + OUTNUMBER),
    # code-texts-2: the skill never writes `run`
    (dict(counted=["run"], others=ONE), ["theTool", "y", "x"],
     "The skill documents `theTool`, `x`, `y`, and the reading lacks `x`, `y`. " + COUNTS + "`run`." + LACKS + NOTHING
     + CANNOT + OUTNUMBER),
    (dict(counted=["b", "a", "c"], others=ONE), ["a", "y", "x"],
     "The skill documents `a`, `x`, `y`, and the reading lacks `x`, `y`. " + COUNTS + "`a`, `b`, `c`." + DOCUMENT + LACKS
     + CANNOT + OUTNUMBER),
    # documenting what the run counts leaves more names lacking than held, unless it documents `c` and `d` too
    (dict(counted=["a"], found=["c", "d"]), ["a", "y", "x"],
     "The skill documents `a`, `x`, `y`, and the reading lacks `x`, `y`. " + COUNTS + "`a`." + LACKS + CANNOT + OUTNUMBER),
    # code-texts-1: has-proto and call-bind-apply-helpers, whose root export was read and is not counted
    (dict(counted=["hasMutator", "hasAccessor"], found=["hasProto"]), ["hasProto"],
     "The skill documents `hasProto`. The run read `hasProto`, which it does not count. " + COUNTS
     + "`hasAccessor`, `hasMutator`." + DOCUMENT),
    (dict(counted=["applyBind"], found=["callBindBasic"], others={"applyBind": []}), ["callBindBasic"],
     "The skill documents `callBindBasic`. The run read `callBindBasic`, which it does not count. " + COUNTS
     + "`applyBind`." + DOCUMENT),
    (dict(counted=["a"], found=["theRun"], others={"theRun": ["b"]}), ["b", "x"],
     "The skill documents `b`, `x`, and the reading lacks `x`. The run read `b`, which it does not count. " + COUNTS
     + "`a`." + DOCUMENT + LACKS + CANNOT),
    (dict(counted=[], found=["b", "a"]), ["b"],
     "The skill documents `b`. The run counts none of the names it read from the package's CommonJS modules, `a`, `b`: set "
     "`scope.type` in the brief to `specific-modules` and `scope.include` to the files that export them, then test again."),
    # the brief scopes the names out: `run` is another function, not theirs under another name
    (dict(counted=["run"], others=ONE, excluded=OUT), ["x", "y"],
     "The skill documents `x`, `y`. " + SCOPE.format("`x`, `y`") + COUNTS + "`run`."),
    (dict(counted=["a"], excluded=OUT), ["x", "ghost"],
     "The skill documents `ghost`, `x`, and the reading lacks `ghost`. " + SCOPE.format("`x`") + COUNTS + "`a`." + LACKS
     + CANNOT),
    # members-and-text-5: a change of the brief may help, so the text does not say that nothing does
    (dict(counted=["a"], excluded=OUT), ["x", "g1", "g2"],
     "The skill documents `g1`, `g2`, `x`, and the reading lacks `g1`, `g2`. " + SCOPE.format("`x`") + COUNTS + "`a`." + LACKS
     + CANNOT + OUTNUMBER),
    # members-and-text-4: the run read `run` in a file out of scope, whatever the skill calls it
    (dict(counted=["a"], others={"x": ["theTool"]}, excluded=OUT), ["theTool"],
     "The skill documents `theTool`. " + SCOPE.format("`theTool`") + COUNTS + "`a`."),
    (dict(counted=[], excluded=OUT), ["x"],
     "The skill documents `x`. " + SCOPE.format("`x`").replace(", document the names the run counts", "").strip()),
    # rule-3: path-exists, whose arrow function has no name, and whose `sync` has one
    (dict(counted=["sync"]), ["pathExists", ("sync", "pathExists")],
     "The skill documents `pathExists`, and the reading lacks `pathExists`. The run counts `sync` as an export" + MEMBER
     + "`pathExists.sync`" + OWN_NAME + COUNTS + "`sync`." + LACKS + CANNOT),
    (dict(counted=["run", "on"], others=ONE), [("on", "run")],
     "The skill documents `run.on`, but no name as an export. The run counts `on` as an export" + MEMBER + "`run.on`"
     + OWN_NAME + COUNTS + "`on`, `run`."),
    (dict(counted=["on", "off"]), [("on", "run"), ("off", "run")],
     "The skill documents `run.off`, `run.on`, but no name as an export. The run counts `off`, `on` as exports" + MEMBER
     + "`run.off`, `run.on`" + OWN_NAME + COUNTS + "`off`, `on`."),
    (dict(counted=["default"], others={"default": ["theTool"]}), ["wrapped"],
     "The skill documents `wrapped`, and the reading lacks `wrapped`. " + GOES_BY.replace(
         "a function or class the source calls `run`", "the module's `default`").replace("by `run`", "by `default`")),
    (dict(counted=["sync"]), ["sync", "x", "y", ("sync", "x")],
     "The skill documents `sync`, `x`, `y`, and the reading lacks `x`, `y`. " + COUNTS + "`sync`." + LACKS + NOTHING + CANNOT
     + OUTNUMBER),
    (dict(counted=["a", "b"]), [("fake", "a"), ("on", ["a"]), {"name": "b", "kind": "command"}],
     "The skill documents `a.fake`, `b`, `on`, but no name as an export. " + COUNTS + "`a`, `b`." + DOCUMENT),
    # code-texts-7: one of two names is not the only one, and ten names are all listed
    (dict(counted=["run", "on"], others={**ONE, "on": []}), ["x"],
     "The skill documents `x`, and the reading lacks `x`. " + COUNTS + "`on`, `run`." + DOCUMENT + LACKS + CANNOT),
    (dict(counted=[f"n{i:02}" for i in range(10)]), [],
     "The skill documents no export. " + COUNTS + ", ".join(f"`n{i:02}`" for i in range(10)) + "." + DOCUMENT),
    (dict(counted=[f"n{i:02}" for i in range(12)]), [],
     "The skill documents no export. " + COUNTS + ", ".join(f"`n{i:02}`" for i in range(10)) + " and 2 more." + DOCUMENT),
], ids=["one-value", "no-entry", "one-value-and-others", "one-value-held", "several", "several-none-left", "not-counted",
        "not-counted-one-value", "not-counted-and-lacking", "none-counted", "scoped-out", "scoped-out-and-lacking",
        "scoped-out-and-more-lacking", "scoped-out-by-another-name", "all-scoped-out",
        "a-member", "a-member-of-a-name-read", "two-members", "a-default", "a-member-counted-already", "members-and-commands", "one-of-two", "ten", "twelve"])
def test_the_text_of_such_a_stop_says_what_was_found_and_what_helps(choose, surface, documented, text):
    """code-texts-1: it told the has-proto skill that SKF cannot read `hasProto`, which it had read."""
    stopped = choose(_read_names(**surface), documented, warnings=["left"])
    assert (stopped.get("commonjsStop"), stopped["commonjsWarnings"], stopped["notes"]) == (text, ["left"], [])


@pytest.mark.parametrize("commands, flags", [
    ([], []), ([], ["--requested", "command"]), ([{"name": "go", "framework": "commander"}], ["--requested", "export"]),
    ([{"name": "go", "framework": "dispatch-switch"}], []),
], ids=["no-command", "command-asked", "export-asked", "a-dispatch-switch"])
def test_select_stops_such_a_run_each_way_it_comes_to_commonjs(choose, commands, flags):
    """The four ways a run comes to read CommonJS: each one stopped before it did."""
    surface = _read_names(["run", "on"], others=ONE)
    stopped = choose(surface, ["wrapped"], *flags, commands=commands)
    assert (stopped["verdict"], stopped["exportDenominator"], stopped["shadow"], stopped["notes"]) == ("export", 0, None, [])
    assert "readCommonjs" not in stopped and "commonjsStop" in stopped
    assert choose(surface, ["theTool"], *flags, commands=commands)["exportDenominator"] == 2


@pytest.mark.parametrize("surface", [dict(counted=[], excluded=OUT), dict(counted=[], found=["b"])],
                         ids=["all-scoped-out", "none-counted"])
def test_a_stop_that_counts_no_name_still_names_the_commands_found(choose, surface):
    """The halt names them when no name is read at all, and the text of a CommonJS stop says nothing of commands."""
    commander, switch = ({"name": "go", "framework": name} for name in ("commander", "dispatch-switch"))
    for commands, flags in (([commander], ["--requested", "export"]), ([switch], [])):
        stopped = choose(_read_names(**surface), ["x"], *flags, commands=commands)
        assert (stopped["verdict"], stopped["notes"]) == (
            "export", mod.select({"commands": commands}, EMPTY_BARREL, requested=(flags or [None])[-1])["notes"])
        assert "commonjsStop" in stopped and "`go`" in stopped["notes"][0]
    # the surface choice of a run that never halts keeps its own reason out of the text
    assert choose(_read_names(**surface), ["x"], commands=[commander])["notes"] == []


def test_select_reads_the_extraction_of_a_run_that_is_no_stack(tmp_path):
    paths = {name: tmp_path / f"{name}.json" for name in ("commands", "surface", "extraction", "output")}
    for name, data in (("commands", {"commands": []}), ("surface", EMPTY_BARREL), ("extraction", _extraction())):
        paths[name].write_text(json.dumps(data), encoding="utf-8")
    flags = [word for name, path in paths.items() for word in (f"--{name}", str(path))]

    def choice(*more: str) -> dict:
        proc = _run("select", *flags, *more)
        assert proc.returncode == 0, proc.stderr
        return json.loads(paths["output"].read_text(encoding="utf-8"))
    assert choice()["readCommonjs"] is True
    assert "readCommonjs" not in choice("--stack") and "readCommonjs" not in choice("--docs-only")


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
    # without it no run would read CommonJS before it halts
    assert mod._build_parser().parse_args(commands[1]).extraction.endswith("run_dir/extract-full.json")
    assert mod._build_parser().parse_args(commands[1]).inventory.endswith("run_dir/inventory.json")
    [branch] = _commands(text, "uv run {reconcileScript} --denominator-source command ")
    reconcile._build_parser().parse_args(["--denominator-source", "command", *branch])
    # a run whose names disagree with the skill's stops with its own message, not with `0 exports discovered`
    section = branches[branches.index("## CommonJS Names\n"):branches.index("## Command Branch\n")]
    assert "\n   {commonjsStop}\n" in section and "write this one in its place" in section
    assert "0 exports discovered" not in section
    contract = COVERAGE_CHECK.with_name("invocation-contract.md").read_text(encoding="utf-8")
    [row] = [line for line in contract.splitlines() if line.startswith("| `indeterminate-surface` |")]
    assert "CommonJS modules that disagree with the names the skill documents" in row
    # the HALT the command surface replaces names the choice
    assert "AND the surface choice is not `command`:** HALT" in COVERAGE_CHECK.read_text(encoding="utf-8")
    assert "`surface-choice.json` `verdict` is the surface choice" in branches
