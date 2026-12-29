#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# ///
"""Skill Forge 13 on BMAD v7, end to end: install, set up and migrate the way a user does.

Three scenarios, each in a scratch project under a work folder outside this checkout:

  fresh    An empty project. `npx skills add` installs BMAD-METHOD's core-tools at the
           --bmad release, then Skill Forge from this checkout; `setup.py` sets it up with
           the default answers. Checks: `setup.py --status` is current (or only a newer
           Skill Forge release keeps it from being so), the skf record's
           version is package.json's, no member skill is missing, every declared module
           script is installed under `_bmad/skf/scripts/` (non-.py files of schemas/,
           shared/ and knowledge/ included), every installed skill equals its source,
           every skf skill names the preflight and preflight `--config-only` returns ok
           (and `--helpers` resolves every helper the skill names), and BMAD-METHOD's
           own `validate_manifests.py` accepts this checkout's skills/.

  upgrade  A copy of test/fixtures/v12-install (an SKF 12 install, each leading @ of a
           path segment dropped, as test/test-cli-integration.js copies it), committed
           to git. Installs and sets up as above, then runs what `bmad migrate skf` runs
           (skills/bmod-skf/migration-1.toml): `migrate --dry-run`, `--yes --json`, a
           second dry run and a second `--yes` that find nothing to do, through
           `node tools/cli/skf-cli.js` (the npx package runs the same file), then
           `setup.py --remove-retired` with each name the record's retired.toml
           retires. Checks each `checklist` item of
           migration-1.toml, that the sidecar, the output folders and the user's own
           skill are untouched, and the fresh checks above (all but
           `validate_manifests.py`).

  bmad-upgrade
           An empty project, installed and set up as in fresh on the oldest BMAD release
           Skill Forge accepts, with answers that are not the defaults. It then moves to
           the --bmad release: core-tools added again at that tag, `setup.py`, and
           `--remove-retired` with each skill BMAD reports retired. Checks the installed
           core-tools release before and after the move, that BMAD reports exactly the
           installed skills its new record retires, that the skf answers and
           `_bmad/skf/scripts/` are unchanged, and the fresh checks above on the new
           release (all but `validate_manifests.py`).

--bmad is the core-tools release: by default the one the helper CLI's install steps add
(CORE_TOOLS_RELEASE in tools/cli/lib/v13-defaults.js), or the oldest one Skill Forge
accepts (`required_skills` in skills/bmod-skf/bmod.toml). The skills CLI is the one the
helper names (SKILLS_CLI in tools/cli/lib/skills-cli.js), so the test installs Skill
Forge, and by default the core tools, with what users are told to run.

--core-tools-by bmad-installer adds the core tools with the skills CLI that BMAD's own
installer (`npx bmad-method`, the way from BMAD v6 to v7) bundles at that release, and with
the options it passes, but at the --bmad tag, where the installer takes the default branch unless it
is given a ref. Skill Forge is still added with SKILLS_CLI.

Each project folder has a space in its name by default, so every command is known to take
a path with a space.

Run it locally from anywhere (network: npm for the skills CLI, GitHub for BMAD-METHOD):

  python3 test/e2e/v7_e2e.py fresh
  python3 test/e2e/v7_e2e.py upgrade --bmad 7.2.1
  python3 test/e2e/v7_e2e.py upgrade --core-tools-by bmad-installer
  python3 test/e2e/v7_e2e.py bmad-upgrade
  python3 test/e2e/v7_e2e.py all --keep          # keep the work folder to look at

It needs Python 3.11 or later, Node.js with npx, uv, and git; the upgrade scenario also
needs this checkout's node_modules (`npm ci`). The work folder is a new folder under
TMPDIR, or `--work <folder>` (a folder that does not exist yet, or an empty one). It must
be outside this checkout; nothing is installed into the checkout. The work folder is
removed after a passing run unless `--keep`; one that cannot be removed in full is reported
and does not fail the run. After a failure it stays, with the output of every command under
`<work>/logs/`.

The skills CLI also finds skills in a source's agent folders (`.claude/skills/` and the
like), which a developer checkout may link to its own BMAD install. So Skill Forge is
added from `<work>/source/`, a copy of the files git tracks or would track here (what
`npx skills add armelhbobdad/bmad-module-skill-forge` clones), not from the checkout.

Exit status: 0 when every check passes, 1 on the first failed check or command, 2 on a
bad argument or work folder.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path, PurePosixPath

CHECKOUT = Path(__file__).resolve().parents[2]
FIXTURE = CHECKOUT / "test" / "fixtures" / "v12-install"
CLI = CHECKOUT / "tools" / "cli" / "skf-cli.js"


def cli_constant(file: str, pattern: str) -> str:
    """The one value `pattern` finds in tools/cli/lib/<file>, so this test never holds a copy of it."""
    found = re.findall(pattern, (CHECKOUT / "tools" / "cli" / "lib" / file).read_text(encoding="utf-8"), re.M)
    if len(found) != 1:
        raise SystemExit(f"error: tools/cli/lib/{file} has {len(found)} matches of {pattern!r}, not one")
    return found[0]


def required_bmad() -> str:
    """The oldest `bmad` release Skill Forge accepts, from its record."""
    record = tomllib.loads((CHECKOUT / "skills" / "bmod-skf" / "bmod.toml").read_text(encoding="utf-8"))["bmod"]
    return next(entry["version"] for entry in record["required_skills"] if entry["skill"] == "bmad")


def bmad_source(release: str) -> str:
    """The core-tools source at a release, as the docs and the helper CLI name it."""
    return f"bmad-code-org/BMAD-METHOD/skills/core-tools#v{release}"


SKILLS_CLI = cli_constant("skills-cli.js", r"^const SKILLS_CLI = '(skills@[^']+)';$")
CORE_TOOLS_RELEASE = cli_constant("v13-defaults.js", r"^const CORE_TOOLS_RELEASE = '(\d+\.\d+\.\d+)';$")
REQUIRED_BMAD = required_bmad()
# Oldest first: the minimum and what the install steps add, one release when the two are the same.
BMAD_RELEASES = sorted({REQUIRED_BMAD, CORE_TOOLS_RELEASE}, key=lambda release: tuple(map(int, release.split("."))))
# What BMAD's own installer runs, by BMAD-METHOD release: the skills CLI its package.json pins, and the options its
# src/skills-cli.js passes (--metadata aside, which is for telemetry). It copies the skills when it installs for one
# agent. test/test-v7-e2e-pins.py asks for an entry for each release tested: read both files of a new one.
INSTALLER = {
    "7.2.1": ("skills@1.9.1", ("-y", "--json")),
    "7.3.0": ("skills@1.9.1", ("-y", "--json")),
}
# Who adds the core tools: the docs' command, or BMAD's own installer.
CORE_TOOLS_BY = ("skills-cli", "bmad-installer")
AGENT = "claude-code"
SKILLS_DIR = Path(".claude", "skills")
MODULE = "skf"
RECORD = "bmod-skf"
CORE_TOOLS_RECORD = "bmod-core-tools"
PREFLIGHT_REF = "{project-root}/_bmad/skf/scripts/skf-preflight.py"
BACKUP_PREFIX = ".skf-v12-backup-"

# What migrate restores from the fixture's config.yaml: each key whose SKF 13 value is
# still the default and differs from SKF 12's (forge_data_folder is the same folder).
FIXTURE_RESTORES = {
    "skills_output_folder": "{project-root}/compiled-skills",
    "health_check_repo": "acme-org/skf-fork",
    "health_check_autosubmit": True,
    "ides": ["claude-code", "cursor"],
}
# The fixture's user state that migrate must leave as it is.
FIXTURE_KEPT = (
    "_bmad/_memory/forger-sidecar",
    "compiled-skills",
    "forge-data",
    ".claude/skills/acme-own-skill",
)

# The answers bmad-upgrade gives, so an answer that is kept is not mistaken for a default that is asked again.
UPGRADE_ANSWERS = {
    "skills_output_folder": "{project-root}/compiled-skills",
    "forge_data_folder": "{project-root}/forge-work",
}

# No telemetry from the skills CLI, no colour codes or npm notices in the logs.
QUIET_ENV = {
    "DO_NOT_TRACK": "1",
    "DISABLE_TELEMETRY": "1",
    "NO_COLOR": "1",
    "npm_config_update_notifier": "false",
    "npm_config_fund": "false",
}

GIT_IDENTITY = [
    "-c",
    "user.name=skf-e2e",
    "-c",
    "user.email=skf-e2e@example.invalid",
    "-c",
    "commit.gpgsign=false",
    "-c",
    "core.hooksPath=/dev/null",
]


class Failure(Exception):
    """A check or a command failed: the run stops and exits 1."""


def check(condition: object, message: str, detail: object = "") -> None:
    """Print `message` when condition holds; otherwise stop the run, with `detail` when there is one."""
    if not condition:
        raise Failure(f"check failed: {message}" + (f" ({detail})" if detail not in ("", None, [], {}) else ""))
    print(f"  ok  {message}", flush=True)


def heading(title: str) -> None:
    print(f"\n==> {title}", flush=True)


def tool(name: str) -> str:
    """The full path of a command on PATH (npx is npx.cmd on Windows)."""
    found = shutil.which(name)
    if not found:
        raise Failure(f"{name} is not on PATH")
    return found


class Runner:
    """Runs one command with an explicit cwd and keeps its output under <work>/logs/."""

    def __init__(self, logs: Path) -> None:
        self.logs = logs
        self.count = 0

    def __call__(
        self, args: list[object], *, cwd: Path, label: str, ok: tuple[int, ...] = (0,), home: Path | None = None
    ) -> subprocess.CompletedProcess[str]:
        """`home`: the folder the command takes as the home folder (HOME, and USERPROFILE on Windows)."""
        argv = [str(arg) for arg in args]
        self.count += 1
        log = self.logs / f"{self.count:03d}-{label}.log"
        env = {**os.environ, **QUIET_ENV}
        if home is not None:
            env.update(HOME=str(home), USERPROFILE=str(home))
        try:
            proc = subprocess.run(
                argv,
                cwd=cwd,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=900,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise Failure(f"{label}: no answer after {error.timeout} seconds: {shlex.join(argv)}") from error
        log.write_text(
            f"$ {shlex.join(argv)}\n# cwd: {cwd}\n# exit: {proc.returncode}\n"
            f"--- stdout\n{proc.stdout}\n--- stderr\n{proc.stderr}",
            encoding="utf-8",
        )
        if proc.returncode not in ok:
            tail = "\n".join((proc.stdout + proc.stderr).strip().splitlines()[-25:])
            raise Failure(f"{label}: exit {proc.returncode} (expected {ok}), log {log}\n$ {shlex.join(argv)}\n{tail}")
        return proc


def json_of(proc: subprocess.CompletedProcess[str], label: str) -> object:
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as error:
        raise Failure(f"{label}: stdout is not one JSON value ({error}): {proc.stdout[:400]!r}") from error


def inside(path: Path, folder: Path) -> bool:
    return path == folder or folder in path.parents


def file_hashes(root: Path, skip: tuple[str, ...] = ()) -> dict[str, str]:
    """sha256 of every file under root by POSIX path, without .git/, __pycache__/ and `skip` folders."""
    out: dict[str, str] = {}
    if root.is_file():
        return {"": hashlib.sha256(root.read_bytes()).hexdigest()}
    for current, folders, files in os.walk(root):
        rel_dir = Path(current).relative_to(root)
        folders[:] = sorted(
            name for name in folders if name not in (".git", "__pycache__") and (rel_dir / name).as_posix() not in skip
        )
        for name in files:
            out[(rel_dir / name).as_posix()] = hashlib.sha256((Path(current) / name).read_bytes()).hexdigest()
    return out


def differences(left: dict[str, str], right: dict[str, str]) -> list[str]:
    names = sorted(set(left) | set(right))
    return [name for name in names if left.get(name) != right.get(name)]


class Context:
    def __init__(self, work: Path, bmad: str, core_tools_by: str) -> None:
        self.work = work
        self.bmad = bmad
        self.core_tools_by = core_tools_by
        self.logs = work / "logs"
        self.logs.mkdir(parents=True, exist_ok=True)
        self.run = Runner(self.logs)
        self.npx = tool("npx")
        self.uv = tool("uv")
        self.git = tool("git")
        self.node = tool("node")
        self.version = json.loads((CHECKOUT / "package.json").read_text(encoding="utf-8"))["version"]
        self._source: Path | None = None

    # -- the Skill Forge source ---------------------------------------------------

    def source(self) -> Path:
        """<work>/source/: the files git tracks or would track in this checkout."""
        if self._source is not None:
            return self._source
        heading("Export this checkout as the skills CLI would clone it")
        dest = self.work / "source"
        dest.mkdir()
        listed = self.run(
            [self.git, "-C", CHECKOUT, "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=CHECKOUT,
            label="git-ls-files",
        ).stdout
        copied = 0
        for rel in sorted({name for name in listed.split("\0") if name}):
            src = CHECKOUT / rel
            dst = dest / rel
            if src.is_symlink():
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.symlink_to(src.readlink(), target_is_directory=src.is_dir())
            elif src.is_file():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
            else:
                continue  # deleted in the working tree: not part of a clone either
            copied += 1
        check((dest / "skills" / RECORD / "bmod.toml").is_file(), f"{copied} files copied to {dest}")
        self._source = dest
        return dest

    # -- install and set up ---------------------------------------------------------

    def skills_add(
        self,
        project: Path,
        source: object,
        label: str,
        cli: str = SKILLS_CLI,
        flags: tuple[str, ...] = ("-y", "--copy"),
    ) -> None:
        self.run(
            [self.npx, "-y", cli, "add", source, "--skill", "*", "-a", AGENT, *flags],
            cwd=project,
            label=label,
        )

    def add_core_tools(self, project: Path, bmad: str, label: str) -> None:
        if self.core_tools_by == "bmad-installer":
            self.skills_add(project, bmad_source(bmad), label, *INSTALLER[bmad])
        else:
            self.skills_add(project, bmad_source(bmad), label)
        skills = project / SKILLS_DIR
        core = self.record(project, CORE_TOOLS_RECORD)
        check(core["version"] == bmad, f"core-tools {bmad} installed in {SKILLS_DIR.as_posix()}/", core["version"])
        absent = [name for name in core["skills"] if not (skills / name / "SKILL.md").is_file()]
        check(not absent, f"all {len(core['skills'])} skills of core-tools {bmad} are there", {"absent": absent})

    def install(self, project: Path, bmad: str) -> None:
        source = self.source()
        cli = INSTALLER[bmad][0] if self.core_tools_by == "bmad-installer" else SKILLS_CLI
        heading(f"Install BMAD core-tools {bmad} with {cli} and Skill Forge with {SKILLS_CLI}")
        self.add_core_tools(project, bmad, "skills-add-core-tools")
        self.skills_add(project, source, "skills-add-skf")
        self.check_installed_skills(project)

    def check_installed_skills(self, project: Path) -> None:
        heading("Skill Forge's record and installed skills")
        source = self.source()
        members = self.record(project)["skills"]
        expected = sorted(
            entry.name
            for entry in (source / "skills").iterdir()
            if entry.is_dir() and entry.name != RECORD and (entry / "SKILL.md").is_file()
        )
        check(sorted(members) == expected, f"the record lists the {len(expected)} skill folders of skills/")
        for name in [RECORD, *members]:
            diff = differences(file_hashes(project / SKILLS_DIR / name), file_hashes(source / "skills" / name))
            check(not diff, f"{name}: the installed copy equals skills/{name}", {"differs": diff[:5]} if diff else "")

    def retired(self, project: Path, record: str = RECORD) -> dict[str, str | None]:
        """Each skill an installed record's retired.toml retires, with the name it was renamed to (None if removed)."""
        data = tomllib.loads((project / SKILLS_DIR / record / "retired.toml").read_text(encoding="utf-8"))
        names: dict[str, str | None] = {entry["from"]: entry["to"] for entry in data.get("renamed", [])}
        names.update(dict.fromkeys(data.get("removed", [])))
        return names

    def record(self, project: Path, name: str = RECORD) -> dict:
        return tomllib.loads((project / SKILLS_DIR / name / "bmod.toml").read_text(encoding="utf-8"))["bmod"]

    def setup_py(self, project: Path, *flags: object, label: str, ok: tuple[int, ...] = (0,)) -> object:
        bmad = project / SKILLS_DIR / "bmad"
        proc = self.run(
            [
                self.uv,
                "run",
                "--no-cache",
                bmad / "scripts" / "setup.py",
                "--project-root",
                project,
                "--skill",
                bmad,
                "--root",
                project / SKILLS_DIR,
                *flags,
            ],
            cwd=project,
            label=label,
            ok=ok,
        )
        return json_of(proc, label)

    def headless_setup(self, project: Path, name: str, skf_answers: dict[str, str] | None = None) -> dict:
        given = "skf answers that are not the defaults" if skf_answers else "the default answers"
        heading(f"Set up headless: --list-config-questions, {given}, --module-answers")
        questions = self.setup_py(project, "--list-config-questions", label="setup-questions")
        check(isinstance(questions, list), f"{len(questions)} config questions listed")
        keys = {(q["module"], q["key"]) for q in questions}
        check(
            {(MODULE, "skills_output_folder"), (MODULE, "forge_data_folder")} <= keys,
            "skf asks skills_output_folder and forge_data_folder",
        )
        flags: list[object] = []
        if questions:
            answers = self.work / f"answers-{name}.toml"
            answers.write_text(answers_toml(questions, skf_answers or {}), encoding="utf-8")
            flags = ["--module-answers", answers]
        result = self.setup_py(project, *flags, label="setup")
        check(result.get("problems") == [], f"setup.py ran ({result.get('status')}) with no problems")
        check(result.get("pending_questions") == [], "no config question is left unanswered")
        return result

    def skf_settings(self, project: Path, label: str = "resolve-config") -> dict:
        """[modules.skf] as BMAD's resolve_config.py reads it, the record's defaults included."""
        resolver = project / "_bmad" / "scripts" / "resolve_config.py"
        proc = self.run(
            [self.uv, "run", "--no-cache", resolver, "--project-root", project, "--key", f"modules.{MODULE}"],
            cwd=project,
            label=label,
        )
        return json_of(proc, label).get(f"modules.{MODULE}", {})

    # -- checks the scenarios share ---------------------------------------------------

    def check_status(self, project: Path, bmad: str) -> None:
        heading("setup.py --status")
        status = self.setup_py(project, "--status", label="setup-status")
        skf_state = [
            {key: entry.get(key) for key in ("module", "version", "scripts", "absent_skills")}
            for entry in status.get("modules", [])
        ]
        detail = {"next": status.get("next"), "modules": skf_state}
        updates = {entry.get("module"): entry.get("update") or {} for entry in status.get("modules", [])}
        newer = updates.get(MODULE, {}).get("state") == "newer-available"
        if newer:
            # The status reads the newest version from main, so a branch made before a release is never current. Its
            # install is right all the same when the update is all that is open and a second setup changes nothing.
            latest = updates[MODULE].get("source_version")
            check(status.get("next") == "npx skills update", f"skf {latest} is out, newer than this checkout", detail)
            settled = {"current", "ahead", "plugin-managed", "pinned", "could-not-check"}
            others = {name: update.get("state") for name, update in updates.items() if name != MODULE}
            check(set(others.values()) <= settled, "no other module has an update open", others)
            again = self.setup_py(project, label="setup-again")
            check(again.get("status") == "current", "a second setup changes nothing", {"status": again.get("status")})
        else:
            check(status.get("current") is True, "current is true", detail)
        installed = (status.get("bmad") or {}).get("version")
        check(installed == bmad, f"bmad {bmad}", {"status names": installed})
        modules = [entry for entry in status.get("modules", []) if entry.get("module") == MODULE]
        check(len(modules) == 1, "one skf module is installed")
        skf = modules[0]
        check(
            skf.get("version") == self.version, f"skf {skf.get('version')} is package.json's version ({self.version})"
        )
        check(skf.get("scripts") == "current", "skf module scripts are current")
        check(skf.get("absent_skills") == [], "no skf member skill is absent (not a partial install)")
        for key in (
            "problems",
            "duplicate_skills",
            "missing_module_records",
            "unmet_requirements",
            "pending_questions",
            "retired_skills",
        ):
            check(status.get(key) == [], f"{key} is empty")
        check(not status.get("pending_defaults"), "pending_defaults is empty")

    def check_module_scripts(self, project: Path) -> None:
        heading("Module scripts under _bmad/skf/scripts/")
        record_dir = project / SKILLS_DIR / RECORD
        root = project / "_bmad" / MODULE / "scripts"
        declared = self.record(project)["scripts"]
        wrong = []
        for rel in declared:
            parts = PurePosixPath(rel).parts
            installed = root.joinpath(*parts[1:])
            source = record_dir.joinpath(*parts)
            if parts[0] != "scripts" or not installed.is_file() or installed.read_bytes() != source.read_bytes():
                wrong.append(rel)
        check(
            not wrong,
            f"all {len(declared)} declared scripts are installed, byte for byte",
            {"not": wrong[:5]} if wrong else "",
        )
        for folder in ("schemas", "shared", "knowledge"):
            files = [path for path in (root / folder).rglob("*") if path.is_file() and path.suffix != ".py"]
            check(files, f"{len(files)} non-.py files under _bmad/skf/scripts/{folder}/")

    def preflight(self, project: Path, *flags: object, label: str) -> dict:
        script = project / "_bmad" / MODULE / "scripts" / "skf-preflight.py"
        proc = self.run(
            [self.uv, "run", script, "--project-root", project, *flags], cwd=project, label=label, ok=(0, 1)
        )
        return json_of(proc, label)

    def check_preflight_per_skill(self, project: Path) -> None:
        heading("Preflight for every skf skill")
        for name in self.record(project)["skills"]:
            skill = project / SKILLS_DIR / name
            text = (skill / "SKILL.md").read_text(encoding="utf-8")
            config = self.preflight(project, "--config-only", label=f"preflight-{name}")
            helpers = self.preflight(
                project, "--allow-missing-sidecar", "--helpers", skill, label=f"preflight-helpers-{name}"
            )
            resolved = helpers.get("helpers") or {}
            missing = sorted(key for key, value in resolved.items() if value is None)
            problems = {
                "SKILL.md does not name": None if PREFLIGHT_REF in text else PREFLIGHT_REF,
                "--config-only": None if config.get("status") == "ok" else [config.get("code"), config.get("error")],
                "warnings": config.get("warnings") or None,
                "--helpers": None if helpers.get("status") == "ok" else [helpers.get("code"), helpers.get("error")],
                "helpers missing": missing or None,
                "no helpers": None if resolved else True,
            }
            problems = {key: value for key, value in problems.items() if value is not None}
            check(
                not problems,
                f"{name}: names the preflight, --config-only is ok with no warning, "
                f"--helpers resolves {len(resolved)} helpers",
                problems,
            )

    def migrate(
        self, project: Path, *flags: str, label: str, ok: tuple[int, ...] = (0,)
    ) -> subprocess.CompletedProcess[str]:
        """Run migrate with an empty home folder: it looks there for Skill Forge too, and one that whoever runs this has
        installed would take Cursor out of agents_left. Every other command keeps the real one, for npm's and uv's
        caches. The empty one covers migrate's own fallback to uv too, when no Python on PATH is 3.11 or later: that uv
        finds none of the real one's caches and Pythons."""
        home = self.work / "empty-home"
        home.mkdir(exist_ok=True)
        argv = [self.node, CLI, "migrate", "--project-root", project, *flags]
        return self.run(argv, cwd=project, label=label, ok=ok, home=home)

    def migrate_json(self, project: Path, *flags: str, label: str, ok: tuple[int, ...] = (0,)) -> dict:
        return json_of(self.migrate(project, *flags, "--json", label=label, ok=ok), label)

    # -- scenarios ------------------------------------------------------------------------

    def fresh(self, name: str) -> None:
        project = self.work / name
        project.mkdir()
        print(f"\n### fresh: {project}")
        self.run([self.git, "init", "-q", "."], cwd=project, label="git-init-fresh")
        self.install(project, self.bmad)
        self.headless_setup(project, "fresh")
        self.check_status(project, self.bmad)
        self.check_module_scripts(project)
        self.check_preflight_per_skill(project)
        heading("BMAD-METHOD's validate_manifests.py on this checkout")
        validator = project / SKILLS_DIR / "bmad" / "scripts" / "validate_manifests.py"
        proc = self.run(
            [self.uv, "run", "--no-cache", validator, "--project-root", CHECKOUT],
            cwd=project,
            label="validate-manifests",
        )
        check(
            "bmod files valid" in proc.stdout,
            proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else "no output",
        )

    def upgrade(self, name: str) -> None:
        project = self.work / name
        print(f"\n### upgrade: {project}")
        heading("Copy the SKF 12 fixture and commit it")
        copy_fixture(project)
        self.run([self.git, "init", "-q", "."], cwd=project, label="git-init-upgrade")
        self.run([self.git, "add", "-A"], cwd=project, label="git-add")
        self.run([self.git, *GIT_IDENTITY, "commit", "-q", "-m", "SKF 12 install"], cwd=project, label="git-commit")
        kept = {rel: file_hashes(project / rel) for rel in FIXTURE_KEPT}
        check(all(kept.values()), f"user state recorded: {', '.join(FIXTURE_KEPT)}")
        check(detect_signals(project), f"migration-1.toml detect finds SKF 12: {detect_signals(project)}")

        self.install(project, self.bmad)

        heading("migrate refuses before bmad setup skf, and changes nothing")
        before = file_hashes(project)
        refused = self.migrate_json(project, "--dry-run", label="migrate-before-setup", ok=(1,))
        check(
            refused.get("status") == "refused" and refused.get("reason") == "not-set-up",
            f"status refused, reason {refused.get('reason')}",
        )
        check(not differences(before, file_hashes(project)), "no file changed")

        result = self.headless_setup(project, "upgrade")
        reported = {entry.get("skill"): entry.get("renamed_to") for entry in result.get("retired_skills", [])}
        retired = self.retired(project)
        check(retired, f"retired.toml retires {sorted(retired)}")
        for name, renamed_to in retired.items():
            check(
                name in reported and reported[name] == renamed_to,
                f"setup reports {name} retired" + (f", renamed to {renamed_to}" if renamed_to else ""),
                {"retired_skills": result.get("retired_skills")},
            )
        warned = self.preflight(project, "--config-only", label="preflight-before-migrate")
        check(
            warned.get("status") == "ok" and any("SKF 12" in str(w) for w in warned.get("warnings", [])),
            "preflight --config-only warns about the SKF 12 files before migrate",
        )

        heading("migrate --dry-run, the plan bmad migrate skf shows")
        before = file_hashes(project)
        text = self.migrate(project, "--dry-run", label="migrate-dry-run-text").stdout
        check("Dry run: nothing was changed." in text, "the text plan ends with: Dry run: nothing was changed.")
        plan = self.migrate_json(project, "--dry-run", label="migrate-dry-run")
        check(plan.get("status") == "planned", "--json status planned")
        restores = {entry["key"]: entry["value"] for entry in plan.get("restores", [])}
        check(restores == FIXTURE_RESTORES, f"restores {sorted(restores)}")
        check(not differences(before, file_hashes(project)), "no file changed")

        heading("migrate --yes --json")
        applied = self.migrate_json(project, "--yes", label="migrate-yes")
        check(applied.get("status") == "migrated", "status migrated")
        checks = applied.get("checks") or {}
        backup = project / str(applied.get("backup"))
        check(
            [entry.get("ide") for entry in applied.get("agents_left", [])] == ["cursor"],
            "agents_left names cursor, the IDE left without SKF 13 skills",
        )

        heading("Second run: nothing to do")
        before = file_hashes(project)
        again = self.migrate_json(project, "--dry-run", label="migrate-second-dry-run")
        check(again.get("status") == "nothing-to-do", "second --dry-run --json: status nothing-to-do")
        again = self.migrate_json(project, "--yes", label="migrate-second-yes")
        check(again.get("status") == "nothing-to-do", "second --yes --json: status nothing-to-do")
        check(not differences(before, file_hashes(project)), "no file changed")

        heading(f"setup.py --remove-retired {' '.join(retired)}")
        removed = self.setup_py(project, "--remove-retired", *retired, label="setup-remove-retired")
        check(
            removed.get("mode") == "remove-retired", f"removed {removed.get('removed')} (migrate moved SKF 12's copies)"
        )
        left = [
            (folder / name).relative_to(project).as_posix()
            for folder in skills_folders(project)
            for name in retired
            if (folder / name).exists()
        ]
        check(not left, "no skills folder holds a retired skill", {"left": left})

        heading("migration-1.toml checklist")
        resolved = self.skf_settings(project)
        check(
            all(resolved.get(key) == value for key, value in restores.items()) and resolved == applied.get("effective"),
            "1. resolve_config --key modules.skf prints every restored value, as effective does",
        )
        check(
            sorted(entry.name for entry in (project / "_bmad" / MODULE).iterdir()) == ["scripts"]
            and checks.get("module_folder_holds_only_scripts") is True,
            "2. _bmad/skf/ holds only scripts/",
        )
        manifest = Path("_bmad", "_config", "skf-manifest.yaml")
        check(
            not (project / manifest).exists()
            and (backup / manifest).is_file()
            and checks.get("no_skf_manifest") is True,
            "3. _bmad/_config/skf-manifest.yaml is gone and is in the backup",
        )
        leftovers = ide_leftovers(project)
        check(
            not leftovers and checks.get("no_ide_leftovers") is True and checks.get("ide_leftovers") == [],
            "4. no skills folder holds shared/scripts/skf-preflight.py or an skf-* folder without bmod.toml",
            {"left": leftovers, "checks": checks},
        )
        moved = applied.get("moved") or []
        absent = [rel for rel in moved if not (backup / rel).exists()]
        ignore = (
            (backup / ".gitignore").read_text(encoding="utf-8").strip() if (backup / ".gitignore").is_file() else None
        )
        listed = [
            line
            for line in self.run(
                [self.git, "status", "--porcelain", "--untracked-files=all"], cwd=project, label="git-status"
            ).stdout.splitlines()
            if BACKUP_PREFIX in line
        ]
        check(
            backup.is_dir()
            and moved
            and not absent
            and (backup / "skf-migrate-report.json").is_file()
            and ignore == "*"
            and checks.get("backup_ignores_itself") is True
            and not listed,
            f"5. {backup.name}/ holds the {len(moved)} moved entries and a .gitignore of *, "
            "and git status does not list it",
            {"missing": absent[:5], ".gitignore": ignore, "git status": listed[:3], "checks": checks},
        )
        after = self.preflight(project, "--config-only", label="preflight-after-migrate")
        check(
            after.get("status") == "ok" and after.get("warnings") == [],
            '6. preflight --config-only prints "status": "ok" with no warning about SKF 12 files',
            {"status": after.get("status"), "code": after.get("code"), "warnings": after.get("warnings")},
        )
        last = self.migrate_json(project, "--dry-run", label="migrate-final-dry-run")
        check(
            last.get("status") == "nothing-to-do" and not detect_signals(project),
            "7. a second migrate --dry-run --json prints nothing-to-do, and no detect signal is present",
            {"status": last.get("status"), "signals": detect_signals(project)},
        )

        heading("The user's files are untouched")
        for rel, hashes in kept.items():
            diff = differences(hashes, file_hashes(project / rel))
            check(not diff, f"{rel} is unchanged", {"differs": diff[:5]} if diff else "")

        self.check_installed_skills(project)
        self.check_status(project, self.bmad)
        self.check_module_scripts(project)
        self.check_preflight_per_skill(project)

    def bmad_upgrade(self, name: str) -> None:
        project = self.work / name
        project.mkdir()
        print(f"\n### bmad-upgrade, {REQUIRED_BMAD} to {self.bmad}: {project}")
        self.run([self.git, "init", "-q", "."], cwd=project, label="git-init-bmad-upgrade")
        self.install(project, REQUIRED_BMAD)
        start = self.record(project, CORE_TOOLS_RECORD)["version"]
        check(start == REQUIRED_BMAD, f"the project starts on core-tools {REQUIRED_BMAD}", {"installed": start})
        self.headless_setup(project, "bmad-upgrade", UPGRADE_ANSWERS)
        self.check_status(project, REQUIRED_BMAD)
        settings = self.skf_settings(project, "resolve-config-before")
        check(
            {key: settings.get(key) for key in UPGRADE_ANSWERS} == UPGRADE_ANSWERS,
            f"the skf answers are not the defaults: {sorted(UPGRADE_ANSWERS)}",
            settings,
        )
        scripts = file_hashes(project / "_bmad" / MODULE / "scripts")

        heading(f"Move to BMAD core-tools {self.bmad}: add it again, set up, remove what it retires")
        self.add_core_tools(project, self.bmad, "skills-add-core-tools-again")
        # What the new record retires of the skills that are there: the older release's, which the add leaves in place.
        leaving = sorted(
            name for name in self.retired(project, CORE_TOOLS_RECORD) if (project / SKILLS_DIR / name).exists()
        )
        result = self.setup_py(project, label="setup-after-bmad-move")
        entries = result.get("retired_skills", [])
        retired = sorted(entry["skill"] for entry in entries)
        # A retired skill is a problem of its own until it is removed: the new record does not list it.
        others = [problem for problem in result.get("problems", []) if problem.get("skill") not in retired]
        check(not others, f"setup.py ran ({result.get('status')}), with no problem but the retired skills", others)
        check(result.get("pending_questions") == [], "no config question is left unanswered")
        check(
            retired == leaving and all(entry.get("module") == "core-tools" for entry in entries),
            f"setup.py reports what the core tools retire, and nothing else: {', '.join(leaving) or 'none'}",
            {"installed and retired": leaving, "retired_skills": entries},
        )
        if leaving:
            self.setup_py(project, "--remove-retired", *leaving, label="setup-remove-retired-bmad")
        left = [name for name in leaving if (project / SKILLS_DIR / name).exists()]
        check(not left, f"the {len(leaving)} retired skills are gone", {"left": left})
        end = self.record(project, CORE_TOOLS_RECORD)["version"]
        check(end == self.bmad, f"the project is now on core-tools {self.bmad}", {"installed": end})
        after = self.skf_settings(project, "resolve-config-after")
        check(after == settings, "the skf answers are unchanged", {"before": settings, "after": after})
        diff = differences(scripts, file_hashes(project / "_bmad" / MODULE / "scripts"))
        check(
            scripts and not diff,
            f"the {len(scripts)} files of _bmad/skf/scripts/ are unchanged",
            {"differs": diff[:5]},
        )
        self.check_installed_skills(project)
        self.check_status(project, self.bmad)
        self.check_module_scripts(project)
        self.check_preflight_per_skill(project)


def answers_toml(questions: list[dict], skf_answers: dict[str, str]) -> str:
    """An answer to every question, in setup.md's `--module-answers` shape: the one `skf_answers` gives for a key of
    skf's, and the default for any other."""
    by_module: dict[str, list[tuple[str, object]]] = {}
    for question in questions:
        given = skf_answers if question["module"] == MODULE else {}
        value = given.get(question["key"], question.get("default", ""))
        by_module.setdefault(question["module"], []).append((question["key"], value))
    lines: list[str] = []
    for module, entries in by_module.items():
        lines.append(f"[modules.{json.dumps(module)}]")
        for key, value in entries:
            lines.append(f"{json.dumps(key)} = {toml_value(value)}")
        lines.append("")
    return "\n".join(lines)


def toml_value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    # json.dumps writes a valid TOML basic string: its escapes are TOML's.
    return json.dumps("" if value is None else str(value))


def copy_fixture(project: Path) -> None:
    """test/fixtures/v12-install into project, each leading @ of a path segment dropped."""
    for current, folders, files in os.walk(FIXTURE):
        folders.sort()
        for name in sorted(files):
            rel = (Path(current) / name).relative_to(FIXTURE)
            target = project.joinpath(*(part[1:] if part.startswith("@") else part for part in rel.parts))
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(Path(current) / name, target)


def skills_folders(project: Path) -> list[Path]:
    """Every folder named skills in the project, four levels deep at most, outside _bmad/, .git/ and backups."""
    found = []
    for current, folders, _ in os.walk(project):
        depth = len(Path(current).relative_to(project).parts)
        folders[:] = [
            name
            for name in folders
            if depth < 4 and name not in (".git", "_bmad", "node_modules") and not name.startswith(BACKUP_PREFIX)
        ]
        found.extend(Path(current) / name for name in folders if name == "skills")
    return sorted(found)


def ide_leftovers(project: Path) -> list[str]:
    """SKF 12 copies in a skills folder: shared/scripts/skf-preflight.py, knowledge/skf-knowledge-index.csv (the
    installers before SKF 12 copied knowledge/ there too), or an skf-* folder without bmod.toml."""
    left = []
    for folder in skills_folders(project):
        if (folder / "shared" / "scripts" / "skf-preflight.py").exists():
            left.append((folder / "shared").relative_to(project).as_posix())
        if (folder / "knowledge" / "skf-knowledge-index.csv").exists():
            left.append((folder / "knowledge").relative_to(project).as_posix())
        for entry in sorted(folder.glob("skf-*")):
            if entry.is_dir() and not (entry / "bmod.toml").is_file():
                left.append(entry.relative_to(project).as_posix())
    return left


def detect_signals(project: Path) -> list[str]:
    """The detect signals of migration-1.toml that are present."""
    found = [
        rel
        for rel in ("_bmad/skf/config.yaml", "_bmad/_config/skf-manifest.yaml", f"_bmad/{MODULE}/shared")
        if (project / rel).exists()
    ]
    return found + ide_leftovers(project)


def make_work(requested: str | None) -> tuple[Path, bool]:
    """The work folder, and whether this run made it (and so may remove it)."""
    if requested is None:
        return Path(tempfile.mkdtemp(prefix="skf-v7-e2e-")).resolve(), True
    work = Path(requested).expanduser().resolve()
    if work.exists() and (not work.is_dir() or any(work.iterdir())):
        raise SystemExit(f"error: --work {work} must be a folder that does not exist yet, or an empty one")
    made = not work.exists()
    work.mkdir(parents=True, exist_ok=True)
    return work, made


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("scenario", choices=("fresh", "upgrade", "bmad-upgrade", "all"))
    parser.add_argument(
        "--bmad",
        choices=BMAD_RELEASES,
        default=CORE_TOOLS_RELEASE,
        help=f"the core-tools release (default: {CORE_TOOLS_RELEASE}, the one the install steps add)",
    )
    parser.add_argument(
        "--core-tools-by",
        choices=CORE_TOOLS_BY,
        default=CORE_TOOLS_BY[0],
        help=f"add the core tools with {SKILLS_CLI} as the docs say (the default), or with the skills CLI that BMAD's own "
        "installer bundles at that release",
    )
    parser.add_argument("--work", help="the work folder (default: a new folder under TMPDIR)")
    parser.add_argument("--keep", action="store_true", help="keep the work folder after a passing run")
    parser.add_argument("--fresh-name", default="fresh project", help="the fresh project's folder name")
    parser.add_argument("--upgrade-name", default="acme app", help="the upgrade project's folder name")
    parser.add_argument("--bmad-upgrade-name", default="bmad move", help="the bmad-upgrade project's folder name")
    args = parser.parse_args(argv)
    if args.scenario == "bmad-upgrade" and args.bmad == REQUIRED_BMAD:
        parser.error(f"bmad-upgrade starts at {REQUIRED_BMAD}: --bmad must be a newer release")
    for name in (args.fresh_name, args.upgrade_name, args.bmad_upgrade_name):
        if not name or Path(name).name != name or name in (".", "..", "logs", "source"):
            parser.error(f"project folder name {name!r} must be one plain folder name")

    # A command's output can hold characters the console's encoding lacks (cp1252 on Windows).
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="backslashreplace")
    try:
        work, made = make_work(args.work)
    except SystemExit as error:
        print(error, file=sys.stderr)
        return 2
    if inside(work, CHECKOUT) or inside(CHECKOUT, work):
        print(f"error: the work folder {work} must be outside this checkout ({CHECKOUT})", file=sys.stderr)
        return 2
    print(f"checkout: {CHECKOUT}\nwork:     {work}")
    try:
        context = Context(work, args.bmad, args.core_tools_by)
        if args.scenario in ("fresh", "all"):
            context.fresh(args.fresh_name)
        if args.scenario in ("upgrade", "all"):
            context.upgrade(args.upgrade_name)
        if args.scenario in ("bmad-upgrade", "all"):
            if args.bmad == REQUIRED_BMAD:
                print(f"\n### bmad-upgrade: not run, {REQUIRED_BMAD} is the release it starts at")
            else:
                context.bmad_upgrade(args.bmad_upgrade_name)
    except Failure as error:
        print(f"\nFAIL: {error}", file=sys.stderr)
        print(f"The work folder stays for a look: {work} (command output under logs/)", file=sys.stderr)
        return 1
    print(f"\nPASS: {args.scenario} (BMAD {args.bmad}, core tools by {args.core_tools_by})")
    if args.keep or not made:
        print(f"Kept: {work}")
    else:
        # Git's objects are read-only, which stops a removal on Windows: that is no reason to fail a run that passed.
        shutil.rmtree(work, ignore_errors=True)
        if work.exists():
            print(f"Not removed in full: {work}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
