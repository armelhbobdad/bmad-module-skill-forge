# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""SKF Preflight: the config and sidecar loader for every SKF skill.

Reads SKF's config through BMAD v7's resolver, validates sidecar_path, loads
preferences.yaml and forge-tier.yaml, and prints one JSON object for the
workflow to bind. Ferris (skf-forger) runs it at activation and again for WS,
with --allow-missing-sidecar; the other workflows run it with --config-only.

CLI: run it through `uv run`, which resolves the PEP 723 PyYAML dependency
declared above on its first call and caches it. --config-only reads no YAML,
so it also runs on the standard library alone:

  uv run skf-preflight.py --project-root <project-root>
  uv run skf-preflight.py --project-root <project-root> --config-only
  uv run skf-preflight.py --project-root <project-root> --allow-missing-sidecar
  uv run skf-preflight.py --project-root <project-root> --helpers <skill-root>

The project root may also be given as the first positional argument.

Config: the only source is `<project-root>/_bmad/scripts/resolve_config.py
--project-root <project-root> --key core --key modules.skf`, BMAD v7's
resolver, run with this interpreter. `core` gives project_name and
output_folder; `[modules.skf]`, which `bmad setup skf` writes, gives
skills_output_folder, forge_data_folder, sidecar_path, health_check_repo and
health_check_autosubmit, plus the optional ides and
snippet_skill_root_override a project may set in `_bmad/custom/config.toml`.
health_check_repo is null when no layer sets it, and a table or an array is
written as its JSON text, which the health check reads as invalid.
author_name is `git config user.name` in the project, "" when it is unset.
The SKF 12 config file is never read: its presence only picks the halt.

--config-only: validate the config and print `{"status", "config",
"warnings"}` without the sidecar files, `derived` or helpers. It still halts
on SIDECAR_UNDEFINED; it never halts on SIDECAR_MISSING.

--allow-missing-sidecar: a sidecar folder that does not exist yet (a first
run, before skf-init-forge writes it) is not a halt. The run goes on with empty
preferences and forge tier, and `sidecar.missing` is true.

--helpers <skill-root>: also resolve the skill's helpers, so a workflow can
halt once at activation instead of at the stage that runs a missing one.
Every `<stem>Helper` path in the YAML frontmatter of a `.md` file under
`<skill-root>/references/` (at any depth) gives one key of `helpers`,
{<stem>: absolute path or null}, sorted, plus `resolveCustomization`, the
customization helper every activation runs. A workflow binds `{<stem>}` and
`{<stem>Helper}` from `helpers.<stem>`. A path's leading `{project-root}`
becomes the project root (SKF's helpers sit under the module root,
`{project-root}/_bmad/skf/scripts/`), a relative path is joined to the skill
root (a skill's own `scripts/<name>.py`), and a path that holds any other
`{...}` never matches. A path that names no existing file is null, which
makes the run a HELPERS_MISSING halt, with `helpers_missing` listing the
missing file names. A skill root that is not a folder, a frontmatter that is
not YAML, a `*Helper` that is not a path, or one stem declared with two
different paths is a HELPERS_MALFORMED halt, with `helpers` null. A config
halt comes first and keeps its own code, with `helpers` attached.
HELPERS_MISSING's error says to run `bmad setup skf`, which installs the
helpers. HELPERS_MALFORMED's is about the skill's own files, which the
skills CLI installs: add Skill Forge again with it at the installed version
(the [bmod] version of bmod-skf/bmod.toml beside the skill), then run
`bmad setup skf`, then retry.

Folder values: `bmad setup` writes each folder as `{project-root}/<value>`;
a relative value is read from the project root. `config` keeps each raw
value and adds its absolute path: `output_folder_resolved`,
`skills_output_folder_resolved`, `forge_data_folder_resolved` ("" for an
empty value) and `sidecar_path_resolved`. A sidecar_path that is empty, or
still holds a placeholder once `{project-root}` is expanded, halts with
SIDECAR_UNDEFINED, flag or not. `bmad setup skf` keeps a value that is
there, empty or not, so its error names only the `_bmad/custom/config.toml`
line and Skill Forge's migration, which repairs both, as
`npx bmad-module-skill-forge@14 migrate --dry-run`, then the same with
`--yes`, from the project folder. Neither reaches past
`_bmad/custom/config.user.toml`, the top layer, which the migration never
writes, so the error also says to set the line there when that file sets
sidecar_path (BMAD's resolver reads that file; this script does not).

Output: JSON to stdout with the resolved config and the sidecar state.
`warnings` lists what the run should display and go on from, such as SKF 12
files left beside an SKF 13 config. `sidecar.preferences` and
`sidecar.forge_tier` are {} for a file that is not there yet, and
`sidecar.preferences_error` or `sidecar.forge_tier_error` appears only for a
file that is there but did not load. `derived` holds what a greeting needs:
`tier`, `tier_source`, `headless_mode` (true only for `headless_mode: true`
in preferences.yaml), `offer_fresh_session` (true only for
`offer_fresh_session: true`, the opt-in to the forger's fresh-session
question in a chain) and `is_first_run`.
Exit 0 on success, exit 1 on a hard halt, whose `code` is CONFIG_MISSING
(SKF is not set up: no BMAD v7 resolver, no `_bmad/config.toml` or no
`[modules.skf]`, so the error names `bmad setup skf`), CONFIG_LEGACY (SKF
12's config file, LEGACY_CONFIG, and no `[modules.skf]`: the error names
`bmad setup skf`, then `bmad migrate skf`), CONFIG_MALFORMED (the resolver failed
or printed no JSON object), SIDECAR_UNDEFINED or, without
--allow-missing-sidecar and --config-only, SIDECAR_MISSING; with --helpers,
HELPERS_MISSING or HELPERS_MALFORMED after those. A usage error exits 1
too, with the usage on stderr and no JSON.
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import stat
import subprocess
import sys
import tomllib
from pathlib import Path

try:
    import yaml
except ImportError:  # --config-only needs none; main() reports it for the rest.
    yaml = None

MISSING_DEPENDENCY = {
    "status": "hard-halt",
    "error": (
        "PyYAML not installed. Invoke via uv run, which resolves the PEP 723 dependencies, "
        "or install it with pip install pyyaml."
    ),
    "code": "MISSING_DEPENDENCY",
}

# The resolver BMAD v7 installs, relative to the project root, and the
# `[modules.skf]` keys only `bmad setup skf` writes: a table without either
# holds no more than the shipped defaults of an installed record.
RESOLVER = Path("_bmad") / "scripts" / "resolve_config.py"
CENTRAL_CONFIG = Path("_bmad") / "config.toml"
SKF_TABLE = "modules.skf"
SETUP_KEYS = ("skills_output_folder", "forge_data_folder")
RESOLVER_TIMEOUT = 60
LEGACY_CONFIG = Path("_bmad/skf/config.yaml")  # CONFIG_LEGACY detection only: SKF 12's file is never read.
SETUP_REMEDY = "Ask the bmad skill to run bmad setup skf from the project root, then retry."
LEGACY_REMEDY = (
    "Ask the bmad skill to run bmad setup skf, then bmad migrate skf, which moves the SKF 12 files "
    "into a backup, then retry."
)

# `bmad setup` writes folder values as `{project-root}/<value>`. Only a whole
# leading segment is the placeholder.
PROJECT_ROOT_RE = re.compile(r"\A\{project-root\}(?:[/\\]+|\Z)")
PLACEHOLDER_RE = re.compile(r"\{[^{}]*\}")
FOLDER_KEYS = ("output_folder", "skills_output_folder", "forge_data_folder")
# The record's sidecar_path default, which `bmad setup skf` writes into [modules.skf] only when the key is absent.
DEFAULT_SIDECAR_PATH = "{project-root}/_bmad/_memory/forger-sidecar"
# A SIDECAR_UNDEFINED halt's remedy, for an empty value and a placeholder alike: `bmad setup skf` keeps a value
# that is there, so it names the custom config line, ready to paste, and the migration, which repairs both. The
# migration's command is the one the helper CLI prints (tools/cli/lib/steps.js, migrateByHand). Neither reaches
# past the top layer, which the migration never writes, so the last sentence names it for a value set there: a
# skill's script leaves override files to BMAD's resolver (Toolsmith's custom-io rule), so this one does not read
# that file to find out.
SIDECAR_REMEDY = (
    f'Set sidecar_path = "{DEFAULT_SIDECAR_PATH}" under [modules.skf] in _bmad/custom/config.toml, or run Skill '
    "Forge's migration (npx bmad-module-skill-forge@14 migrate --dry-run, then the same with --yes, from the "
    "project folder), and retry. If _bmad/custom/config.user.toml sets sidecar_path, set it there instead: that "
    "file overrides the others, and the migration does not write it."
)

# --helpers: a `<stem>Helper` key in a stage's frontmatter, the frontmatter
# itself, and the helper no stage declares because every SKILL.md activation
# runs it.
HELPER_KEY_RE = re.compile(r"\A([A-Za-z][A-Za-z0-9]*)Helper\Z")
FRONTMATTER_RE = re.compile(r"\A---\n(.*?)^---[ \t]*$", re.MULTILINE | re.DOTALL)
BUILT_IN_HELPERS = {
    "resolveCustomization": "{project-root}/_bmad/skf/scripts/skf-resolve-customization.py",
}
# The helpers sit in the module root, _bmad/skf/scripts/, which `bmad setup skf` installs.
HELPERS_REMEDY = "Ask the bmad skill to run bmad setup skf from the project root, then retry."
# Where the skills CLI adds Skill Forge's member skills from, at a release tag.
SKF_SKILLS_SOURCE = "armelhbobdad/bmad-module-skill-forge"
# The skills CLI at the version the docs pin, and who runs it: before it installs, it shows a person the findings of
# third-party scanners and asks, and since 1.12.1 it stops an agent when one is critical. The same text in each
# script that names the command (READD_SCRIPTS in tests/bmod-skf/test_skf_preflight.py and skf-preflight.py).
SKILLS_CLI = "npx skills@~1.13.1"
REVIEW = ("a person runs it and reads the security findings before answering, in their own terminal, not one a coding "
          "agent opened, where the skills CLI asks nothing, and an agent never runs it with a flag that skips them")
VERSION_RE = re.compile(r"\A[0-9A-Za-z][0-9A-Za-z.+-]*\Z")


def malformed_remedy(skill_root):
    """HELPERS_MALFORMED's remedy, one line: a skill's step files come from the skills CLI, not `bmad setup skf`.

    The command names the installed version, the [bmod] version of the record bmod-skf/bmod.toml beside the skill,
    when it reads as a version (so nothing else reaches a command the user runs); else `X.Y.Z` and where to read it.
    The source is quoted, since zsh with EXTENDED_GLOB reads its `#` as a pattern.
    """
    version = None
    try:
        record = Path(skill_root).absolute().parent / "bmod-skf" / "bmod.toml"
        table = tomllib.loads(record.read_text(encoding="utf-8-sig")).get("bmod")
        version = table.get("version") if isinstance(table, dict) else None
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError, RecursionError, ValueError):
        pass
    if isinstance(version, str) and VERSION_RE.match(version.strip()):
        tag, where = f"v{version.strip().removeprefix('v')}", ""
    else:
        tag = "vX.Y.Z"
        where = " (X.Y.Z is the version under [bmod] in bmod-skf/bmod.toml in your skills folder)"
    return (f"Add Skill Forge again with the skills CLI at the installed version: {SKILLS_CLI} add "
            f'"{SKF_SKILLS_SOURCE}#{tag}" --skill "*"{where}, with -g for a global install ({REVIEW}). Then ask the '
            "bmad skill to run bmad setup skf from the project root, then retry.")


def _json_default(value):
    """Print a date or time as ISO 8601.

    YAML reads an unquoted timestamp as a date or datetime object. SKF 1.x
    wrote ``tier_detected_at`` and ``ccc_index.last_indexed`` in
    forge-tier.yaml unquoted, so a sidecar from before 2.0.0 holds them; any
    other value json cannot print is still an error.
    """
    if isinstance(value, (datetime.date, datetime.time)):
        return value.isoformat()
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def load_yaml_file(path):
    """Load a YAML mapping, returning (data, None) or (None, error_string).

    An empty file reads as an empty mapping. A file that is not there raises
    FileNotFoundError, which load_sidecar_file reads as empty defaults. Every
    file this script loads is a mapping of keys, so a file that is there but
    cannot be read, or whose top level is a list or a scalar, is an error
    instead of a crash.
    """
    try:
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except FileNotFoundError:
        raise
    except yaml.YAMLError as e:
        return None, f"YAML parse error in {path}: {e}"
    except (OSError, ValueError) as e:
        # A folder named like the file, a parent folder that cannot be
        # searched, no read permission, or bytes that are not UTF-8.
        return None, f"Cannot read {path}: {e}"
    if data is None:
        return {}, None
    if not isinstance(data, dict):
        return None, f"Not a YAML mapping: {path} holds a {type(data).__name__}"
    return data, None


def load_sidecar_file(path):
    """Load a sidecar file. One that is not there yet reads as {}."""
    try:
        return load_yaml_file(path)
    except FileNotFoundError:
        return {}, None


def resolve_folder(value, project_root):
    """Return (absolute path, placeholder) for a folder value from the config.

    A leading `{project-root}` segment becomes the project root, and a
    relative path is joined to it. `placeholder` is the first `{...}` token
    left after that, or None. An empty value gives ("", None).
    """
    if not value:
        return "", None
    value = str(value)
    anchored = PROJECT_ROOT_RE.match(value)
    rest = value[anchored.end():] if anchored else value
    placeholder = PLACEHOLDER_RE.search(rest)
    path = Path(rest)
    if not path.is_absolute():
        path = project_root / path
    return str(path), placeholder.group(0) if placeholder else None


def folder_missing(path):
    """True when no folder is at `path`.

    A folder that cannot be checked, such as one under a parent folder that
    cannot be searched, counts as there, so the reads that follow report why
    its files did not load. Path.is_dir() raises for that on Python 3.12 and
    returns False on 3.14.
    """
    try:
        return not stat.S_ISDIR(path.stat().st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return True
    except (OSError, ValueError):
        return False


def file_present(path):
    """True when a file is at `path`. One that cannot be checked cannot run."""
    try:
        return stat.S_ISREG(Path(path).stat().st_mode)
    except (OSError, ValueError):
        return False


def path_absent(path):
    """True when nothing is at `path`.

    Anything else there, a folder or a path that cannot be checked, counts as
    present, so the resolver run that follows reports why it cannot be read.
    """
    try:
        Path(path).stat()
    except (FileNotFoundError, NotADirectoryError):
        return True
    except (OSError, ValueError):
        return False
    return False


def helper_paths(skill_root):
    """Return ({stem: path}, None) for a skill, or (None, error).

    Reads every `<stem>Helper` path in the YAML frontmatter of the `.md`
    files under `<skill_root>/references/`, after the built-in ones. A stem
    two files declare must name the same path in both.
    """
    skill_root = Path(skill_root)
    if folder_missing(skill_root):
        return None, f"skill root {skill_root} is not a folder"
    paths = dict(BUILT_IN_HELPERS)
    declared = {stem: "skf-preflight.py" for stem in paths}
    references = skill_root / "references"
    try:
        files = sorted(references.rglob("*.md")) if not folder_missing(references) else []
    except OSError as e:
        return None, f"Cannot read {references}: {e}"
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, ValueError) as e:
            return None, f"Cannot read {path}: {e}"
        m = FRONTMATTER_RE.match(text)
        if not m:
            continue
        try:
            data = yaml.safe_load(m.group(1))
        except yaml.YAMLError as e:
            return None, f"YAML parse error in the frontmatter of {path}: {e}"
        if data is None:
            continue
        if not isinstance(data, dict):
            return None, f"Not a YAML mapping: the frontmatter of {path} holds a {type(data).__name__}"
        for key, entry in data.items():
            stem = HELPER_KEY_RE.match(key) if isinstance(key, str) else None
            if not stem:
                continue
            stem = stem.group(1)
            if not (isinstance(entry, str) and entry.strip()):
                return None, f"{key} in {path} is not a path"
            if stem in paths and paths[stem] != entry:
                return None, f"{key} differs between {declared[stem]} and {path}"
            paths.setdefault(stem, entry)
            declared.setdefault(stem, str(path))
    return paths, None


def resolve_helpers(project_root, skill_root):
    """Return (helpers, missing, error) for the skill at `skill_root`.

    `helpers` maps each stem to its helper's absolute path when that names an
    existing file, or to None; `missing` lists the file names of the stems
    left at None. A `{project-root}` path resolves from the project root, a
    relative one from the skill root. On an error, `helpers` and `missing`
    are None.
    """
    project_root = Path(project_root).resolve()
    paths, err = helper_paths(skill_root)
    if err:
        return None, None, " ".join(err.split())
    skill_root = Path(skill_root).resolve()
    helpers, missing = {}, set()
    for stem in sorted(paths):
        entry = paths[stem]
        base = project_root if PROJECT_ROOT_RE.match(entry) else skill_root
        path, placeholder = resolve_folder(entry, base)
        found = path if path and not placeholder and file_present(path) else None
        helpers[stem] = found
        if found is None:
            missing.add(entry.replace("\\", "/").rsplit("/", 1)[-1])
    return helpers, sorted(missing), None


def run_preflight(project_root, allow_missing_sidecar=False, helpers_root=None):
    """Run preflight checks and return a result dict.

    `allow_missing_sidecar` turns a missing sidecar folder into empty
    defaults instead of the SIDECAR_MISSING halt. `helpers_root`, a skill
    root, adds its `helpers` map: a missing helper is the HELPERS_MISSING
    halt and a helper path that cannot be read the HELPERS_MALFORMED one,
    unless the config halted first.
    """
    result = load_config_and_sidecar(project_root, allow_missing_sidecar)
    if helpers_root is None:
        return result
    helpers, missing, err = resolve_helpers(project_root, helpers_root)
    extra = {"helpers": helpers}
    if missing:
        extra["helpers_missing"] = missing
    if result["status"] != "ok":
        return {**result, **extra}
    if err:
        halt = {"error": f"Cannot initialize. {err.rstrip('.')}. {malformed_remedy(helpers_root)}",
                "code": "HELPERS_MALFORMED"}
    elif missing:
        halt = {
            "error": f"Cannot initialize. SKF helpers not found: {', '.join(missing)}. {HELPERS_REMEDY}",
            "code": "HELPERS_MISSING",
        }
    else:
        return {**result, **extra}
    rest = {key: value for key, value in result.items() if key != "status"}
    return {"status": "hard-halt", **halt, **rest, **extra}


def _halt(code, error, **extra):
    return {"status": "hard-halt", "error": error, "code": code, **extra}


def _not_set_up(project_root, detail):
    """CONFIG_LEGACY when an SKF 12 config file is there, else CONFIG_MISSING."""
    legacy = project_root / LEGACY_CONFIG
    if file_present(legacy):
        return _halt(
            "CONFIG_LEGACY",
            f"Cannot initialize. This project holds an SKF 12 install ({legacy}) but SKF 13 is not set up: "
            f"{detail}. {LEGACY_REMEDY}",
        )
    return _halt("CONFIG_MISSING", f"Cannot initialize. SKF is not set up in this project: {detail}. {SETUP_REMEDY}")


def resolve_config_tables(project_root):
    """Return ({"core": {...}, "modules.skf": {...}}, None) or (None, halt).

    Runs BMAD v7's resolver with this interpreter. No resolver, no
    `_bmad/config.toml` or no `[modules.skf]` set up is CONFIG_MISSING, or
    CONFIG_LEGACY when an SKF 12 config file is there; a resolver that fails
    or prints no JSON object is CONFIG_MALFORMED. `core` is {} when absent.
    """
    resolver = project_root / RESOLVER
    if path_absent(resolver):
        return None, _not_set_up(project_root, f"BMAD v7's config resolver {resolver} was not found")
    if path_absent(project_root / CENTRAL_CONFIG):
        return None, _not_set_up(project_root, f"{project_root / CENTRAL_CONFIG} was not found")
    argv = [sys.executable, str(resolver), "--project-root", str(project_root), "--key", "core", "--key", SKF_TABLE]
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=RESOLVER_TIMEOUT, cwd=str(project_root))
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, _halt("CONFIG_MALFORMED", f"Cannot initialize. BMAD's config resolver {resolver} did not run: {e}.")
    tables = None
    if proc.returncode == 0:
        try:
            tables = json.loads(proc.stdout)
        except ValueError:
            tables = None
    if not isinstance(tables, dict):
        lines = [line.strip() for line in proc.stderr.splitlines() if line.strip()]
        cause = next((line for line in lines if line.startswith("error:")), lines[0] if lines else "")
        cause = cause.removeprefix("error:").strip() or f"exit {proc.returncode}, no JSON object printed"
        return None, _halt(
            "CONFIG_MALFORMED",
            f"Cannot initialize. BMAD's config resolver failed: {' '.join(cause.split()).rstrip('.')}. "
            "Repair the BMAD config file it names, or restore it from version control, and retry.",
        )
    skf = tables.get(SKF_TABLE)
    if not isinstance(skf, dict):
        return None, _not_set_up(project_root, "BMAD's config has no [modules.skf] table")
    if not any(key in skf for key in SETUP_KEYS):
        return None, _not_set_up(project_root, "[modules.skf] holds only the defaults the SKF record ships")
    core = tables.get("core")
    return {"core": core if isinstance(core, dict) else {}, SKF_TABLE: skf}, None


def author_name(project_root):
    """`git config user.name` in the project, "" when it is unset or git cannot run."""
    try:
        proc = subprocess.run(["git", "-C", str(project_root), "config", "user.name"], capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return proc.stdout.strip() if proc.returncode == 0 else ""


def _text(value):
    """A scalar config value as text: "" for an absent value, a table or a list."""
    if value is None or isinstance(value, (dict, list)):
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _ides(value):
    """The `ides` list: a list of names, or one comma-separated string; [] when unset."""
    items = value.split(",") if isinstance(value, str) else value if isinstance(value, list) else []
    return [str(item).strip() for item in items if isinstance(item, str) and item.strip()]


def load_config(project_root):
    """Read the config and validate sidecar_path: `--config-only`.

    Returns {"status": "ok", "config", "warnings"} or a hard halt
    (CONFIG_MISSING, CONFIG_LEGACY, CONFIG_MALFORMED or SIDECAR_UNDEFINED, the
    last one with `config`).
    """
    project_root = Path(project_root).resolve()
    tables, halt = resolve_config_tables(project_root)
    if halt:
        return halt
    core, skf = tables["core"], tables[SKF_TABLE]
    repo = skf.get("health_check_repo")
    resolved = {
        "project_root": str(project_root),
        "project_name": _text(core.get("project_name")),
        "output_folder": _text(core.get("output_folder")),
        "author_name": author_name(project_root),
        "sidecar_path": _text(skf.get("sidecar_path")),
        "skills_output_folder": _text(skf.get("skills_output_folder")),
        "forge_data_folder": _text(skf.get("forge_data_folder")),
        # null when no layer sets it: the health check then uses its default repository. A table or an array is
        # written as JSON, never "" (which turns the check off), so the health check reads it as invalid.
        "health_check_repo": (repo if repo is None or isinstance(repo, str)
                              else json.dumps(repo, ensure_ascii=False, default=str) if isinstance(repo, (dict, list))
                              else _text(repo)),
        "health_check_autosubmit": skf.get("health_check_autosubmit") is True,
        "ides": _ides(skf.get("ides")),
        "snippet_skill_root_override": _text(skf.get("snippet_skill_root_override")),
    }
    for key in FOLDER_KEYS:
        resolved[f"{key}_resolved"] = resolve_folder(resolved[key], project_root)[0]
    warnings = []
    legacy = project_root / LEGACY_CONFIG
    if file_present(legacy):
        warnings.append(
            f"SKF 12 files remain in this project ({legacy}); SKF 13 does not read them. Ask the bmad skill to "
            "run bmad migrate skf to move them into a backup."
        )

    # Validate sidecar_path before any folder check, so that
    # --allow-missing-sidecar never reads an unresolved path as a first run.
    sidecar_path, placeholder = resolve_folder(resolved["sidecar_path"], project_root)
    if placeholder or not sidecar_path:
        # A placeholder is an unfilled template, such as the "{project-root}/{value}" BMAD v6's installer writes.
        found = (f"holds the placeholder {placeholder} in [modules.skf], which bmad setup skf keeps" if placeholder
                 else "is not defined in [modules.skf]")
        return _halt("SIDECAR_UNDEFINED", f"Cannot initialize. sidecar_path {found}. {SIDECAR_REMEDY}",
                     config=resolved, warnings=warnings)
    resolved["sidecar_path_resolved"] = sidecar_path
    return {"status": "ok", "config": resolved, "warnings": warnings}


def load_config_and_sidecar(project_root, allow_missing_sidecar=False):
    """Load the config and the sidecar files: run_preflight without --helpers."""
    loaded = load_config(project_root)
    if loaded["status"] != "ok":
        return loaded
    resolved, warnings = loaded["config"], loaded["warnings"]

    sidecar_dir = Path(resolved["sidecar_path_resolved"])
    sidecar_missing = folder_missing(sidecar_dir)
    if sidecar_missing and not allow_missing_sidecar:
        return _halt("SIDECAR_MISSING", f"Sidecar directory not found: {sidecar_dir}. Run skf-init-forge to initialize.",
                     config=resolved, warnings=warnings)

    # Load the sidecar files. A missing folder (allowed above) or a file not
    # written yet reads as empty defaults with no error: skf-init-forge creates
    # the folder and forge-tier.yaml on its first run. An `*_error` field is
    # left for a file that is there but did not load.
    sidecar = {"missing": sidecar_missing}

    prefs_path = sidecar_dir / "preferences.yaml"
    prefs, prefs_err = ({}, None) if sidecar_missing else load_sidecar_file(prefs_path)
    if prefs_err:
        sidecar["preferences"] = None
        sidecar["preferences_error"] = prefs_err
    else:
        sidecar["preferences"] = prefs

    tier_path = sidecar_dir / "forge-tier.yaml"
    tier, tier_err = ({}, None) if sidecar_missing else load_sidecar_file(tier_path)
    if tier_err:
        sidecar["forge_tier"] = None
        sidecar["forge_tier_error"] = tier_err
    else:
        sidecar["forge_tier"] = tier

    # Derive convenience fields
    tier_value = None
    if tier:
        tier_value = tier.get("tier")

    headless_mode = False
    offer_fresh_session = False
    if prefs:
        headless_mode = prefs.get("headless_mode", False) is True
        offer_fresh_session = prefs.get("offer_fresh_session", False) is True

    tier_override = None
    if prefs:
        tier_override = prefs.get("tier_override")

    return {
        "status": "ok",
        "config": resolved,
        "sidecar": sidecar,
        "derived": {
            "tier": tier_override or tier_value,
            "tier_source": "override" if tier_override else ("detected" if tier_value else None),
            "headless_mode": headless_mode,
            "offer_fresh_session": offer_fresh_session,
            "is_first_run": tier_value is None,
        },
        "warnings": warnings,
    }


class UsageExit1Parser(argparse.ArgumentParser):
    """argparse with this script's documented usage exit: a usage error prints the usage and exits 1, not 2."""

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: error: {message}\n")


def parse_args(argv=None):
    parser = UsageExit1Parser(
        prog="skf-preflight.py",
        description="Load SKF's config through BMAD v7's resolver, then the forger sidecar, as one JSON object.",
    )
    parser.add_argument("project_root_arg", nargs="?", metavar="project-root",
                        help="the project root (or pass --project-root)")
    parser.add_argument("--project-root", dest="project_root", help="the project root, the folder holding _bmad/")
    parser.add_argument("--config-only", action="store_true",
                        help="validate and print the config alone: no sidecar files, derived fields or helpers")
    parser.add_argument("--allow-missing-sidecar", action="store_true",
                        help="a sidecar folder that is not there yet reads as empty defaults")
    parser.add_argument("--helpers", metavar="<skill-root>", help="also resolve the *Helper paths of this skill")
    args = parser.parse_args(argv)
    if args.project_root and args.project_root_arg and args.project_root != args.project_root_arg:
        parser.error("give the project root once: positionally or with --project-root")
    args.project_root = args.project_root or args.project_root_arg
    if not args.project_root:
        parser.error("the project root is required (--project-root <path>)")
    if args.config_only and (args.helpers or args.allow_missing_sidecar):
        parser.error("--config-only reads no sidecar and no helpers: drop --helpers and --allow-missing-sidecar")
    return args


def main(argv=None):
    args = parse_args(argv)
    if args.config_only:
        result = load_config(args.project_root)
    elif yaml is None:
        result = MISSING_DEPENDENCY
    else:
        result = run_preflight(args.project_root, allow_missing_sidecar=args.allow_missing_sidecar,
                               helpers_root=args.helpers)
    print(json.dumps(result, indent=2, default=_json_default))
    return 1 if result["status"] == "hard-halt" else 0


if __name__ == "__main__":
    sys.exit(main())
