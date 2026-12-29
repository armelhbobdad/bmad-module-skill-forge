# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""SKF Manifest Ops: CRUD operations on the export manifest.

Reads, adds, updates, removes entries in .export-manifest.json.
Used by export-skill, drop-skill, and rename-skill.

CLI: uv run skf-manifest-ops.py <skills-folder> <command> [args]

Commands:
  read:                           Read entire manifest
  get <skill-name>:               Get a single skill entry
  set <skill-name> <version> [--ides a,b] [--keep-last-exported]
  set <skill-name> --version-of <metadata.json> [--ides a,b]
                                  Add/update skill with active version;
                                  --version-of reads it from the `version` of
                                  a metadata.json, as it stands there, and
                                  takes no typed <version> beside it;
                                  --ides unions a comma-separated IDE list
                                  into the version entry (deduped, sorted);
                                  --keep-last-exported keeps the version's
                                  last_exported date (today only when it has
                                  none), for a version made active again
                                  without an export
  remove <skill-name>:            Remove skill from manifest
  deprecate <skill-name> [ver...]
                                  Mark every version, or each version given,
                                  as deprecated: an unknown version fails the
                                  call before any is marked, and the manifest
                                  is written once
  rename <old-name> <new-name>:   Rename a skill entry
  affected-versions <name>:       List every version of <name> that a rename must
                                  touch: the union of manifest
                                  exports.<name>.versions keys and on-disk
                                  version dirs under <skills-folder>/<name>/
                                  (excluding the `active` symlink), deduped and
                                  sorted semver-descending (newest first)
"""

from __future__ import annotations

import argparse
import json
import os
import stat
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path


def read_manifest(manifest_path):
    """Read manifest file, returning (data, None) or (None, error).

    Handles both v1 (flat list) and v2 (dict) manifest formats.
    V1 manifests are migrated in-place to v2 on next write.
    Legacy `platforms` field at the version level is renamed to `ides`.
    """
    try:
        with open(manifest_path, encoding="utf-8") as f:
            data = json.load(f)
        if data.get("schema_version") != "2":
            data = _migrate_v1_to_v2(data)
        data = _normalize_platforms_to_ides(data)
        return data, None
    except FileNotFoundError:
        return {"schema_version": "2", "exports": {}, "updated_at": None}, None
    except json.JSONDecodeError as e:
        return None, f"Manifest JSON parse error: {e}"


def _migrate_v1_to_v2(data):
    """Migrate a v1 manifest to v2 format in memory."""
    data["schema_version"] = "2"
    for skill_name, entry in data.get("exports", {}).items():
        versions = entry.get("versions", [])
        if isinstance(versions, list):
            active = entry.get("active_version", "")
            deprecated = entry.get("deprecated", False)
            new_versions = {}
            for v in versions:
                status = "active" if v == active and not deprecated else "archived"
                new_versions[v] = {
                    "ides": [],
                    "last_exported": data.get("updated_at", ""),
                    "status": "deprecated" if deprecated and v == active else status,
                }
            entry["versions"] = new_versions
        entry.pop("deprecated", None)
        entry.pop("deprecated_versions", None)
    return data


def _normalize_platforms_to_ides(data):
    """Rename legacy `platforms` key → `ides` on each version entry.

    Pre-rename v2 manifests used `platforms` for the list of IDE identifiers
    the version was exported to. The field was ambiguous (IDE name vs context
    file vs skill root), so it was renamed to `ides` to match
    `config.yaml.ides`. Existing manifests are upgraded on next read.
    """
    for entry in data.get("exports", {}).values():
        versions = entry.get("versions", {})
        if not isinstance(versions, dict):
            continue
        for v_data in versions.values():
            if not isinstance(v_data, dict):
                continue
            if "platforms" in v_data:
                legacy = v_data.pop("platforms")
                if "ides" not in v_data:
                    v_data["ides"] = legacy
    return data


def _keep_mode(tmp, path):
    """Give the temporary file the mode of the file it replaces, or the umask's
    when there is none: mkstemp makes a file only its owner can read. A file
    system that refuses the change does not stop the write."""
    try:
        mode = stat.S_IMODE(os.stat(path).st_mode)
    except FileNotFoundError:
        umask = os.umask(0)
        os.umask(umask)
        mode = 0o666 & ~umask
    try:
        os.chmod(tmp, mode)
    except OSError:
        pass


def write_manifest(manifest_path, data):
    """Write manifest file atomically via write-to-temp-then-rename. The file
    keeps the mode it had (`_keep_mode`)."""
    data["updated_at"] = datetime.now(timezone.utc).isoformat()
    manifest_path = Path(manifest_path)
    tmp_fd, tmp_path = tempfile.mkstemp(dir=manifest_path.parent, suffix=".tmp")
    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
        _keep_mode(tmp_path, manifest_path)
        os.replace(tmp_path, manifest_path)
    except Exception:
        os.unlink(tmp_path)
        raise


def cmd_read(manifest_path):
    data, err = read_manifest(manifest_path)
    if err:
        return {"status": "error", "error": err}
    return {"status": "ok", "manifest": data}


def cmd_get(manifest_path, skill_name):
    data, err = read_manifest(manifest_path)
    if err:
        return {"status": "error", "error": err}
    exports = data.get("exports", {})
    if skill_name not in exports:
        return {"status": "not_found", "skill": skill_name, "available": sorted(exports.keys())}
    return {"status": "ok", "skill": skill_name, "entry": exports[skill_name]}


def stated_version(metadata_path):
    """(the `version` the metadata.json at `metadata_path` states, unchanged, None), or (None, error) when the file
    cannot be read or states none: the test the export gate puts that field to (skf-validate-output.py)."""
    try:
        data = json.loads(Path(metadata_path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return None, f"cannot read the version of {metadata_path}: {e}"
    version = data.get("version") if isinstance(data, dict) else None
    if not isinstance(version, str) or not version:
        return None, f"{metadata_path} names no `version`"
    return version, None


def cmd_set(manifest_path, skill_name, version, ides=None, keep_last_exported=False):
    data, err = read_manifest(manifest_path)
    if err:
        return {"status": "error", "error": err}
    exports = data.setdefault("exports", {})
    existing = exports.get(skill_name, {})
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    # Preserve existing versions dict, archive every *other* still-active version.
    # Archiving by status (rather than only the entry matching the prior
    # active_version) keeps a single active version even when active_version was
    # advanced to this version before set() ran; otherwise the genuine prior
    # version would stay active, breaking the single-active invariant. Idempotent.
    versions = existing.get("versions", {})
    if isinstance(versions, list):
        versions = {}  # Safety: handle any residual v1 data
    for other_version, other_entry in versions.items():
        if other_version != version and other_entry.get("status") == "active":
            other_entry["status"] = "archived"

    # Add or update the new active version. Absent --ides preserves the
    # existing ides/platforms list verbatim (backward-compatible). When
    # --ides is supplied, union it in (dedupe, keep sorted).
    existing_version = versions.get(version, {})
    merged_ides = list(existing_version.get("ides", existing_version.get("platforms", [])))
    if ides:
        for ide in ides:
            if ide not in merged_ides:
                merged_ides.append(ide)
        merged_ides = sorted(merged_ides)
    # A version made active again without an export (Drop Skill's keep) keeps its date.
    kept = existing_version.get("last_exported") if keep_last_exported else None
    versions[version] = {
        "ides": merged_ides,
        "last_exported": kept if isinstance(kept, str) and kept else today,
        "status": "active",
    }

    exports[skill_name] = {
        "active_version": version,
        "versions": versions,
    }
    write_manifest(manifest_path, data)
    return {"status": "ok", "action": "set", "skill": skill_name, "version": version}


def cmd_remove(manifest_path, skill_name):
    data, err = read_manifest(manifest_path)
    if err:
        return {"status": "error", "error": err}
    exports = data.get("exports", {})
    if skill_name not in exports:
        return {"status": "not_found", "skill": skill_name}
    removed = exports.pop(skill_name)
    write_manifest(manifest_path, data)
    return {"status": "ok", "action": "removed", "skill": skill_name, "removed_entry": removed}


def cmd_deprecate(manifest_path, skill_name, version=None):
    """Mark `version` deprecated: one version, a list of them, or every version when it is None or empty.

    Every version named is checked before any is marked, so a call that names
    an unknown one fails and leaves the manifest as it was; the rest are
    written in one atomic write.
    """
    data, err = read_manifest(manifest_path)
    if err:
        return {"status": "error", "error": err}
    exports = data.get("exports", {})
    if skill_name not in exports:
        return {"status": "not_found", "skill": skill_name}
    versions = exports[skill_name].get("versions", {})
    named = list(dict.fromkeys([version] if isinstance(version, str) else (version or [])))
    missing = [v for v in named if v not in versions]
    if missing:
        listed = ", ".join(f"'{v}'" for v in missing)
        return {"status": "error",
                "error": f"Version{'s' if len(missing) > 1 else ''} {listed} not found for '{skill_name}'"}
    for v in named or list(versions):
        versions[v]["status"] = "deprecated"
    write_manifest(manifest_path, data)
    return {"status": "ok", "action": "deprecated", "skill": skill_name, "version": version,
            "versions": named or list(versions)}


def cmd_rename(manifest_path, old_name, new_name):
    data, err = read_manifest(manifest_path)
    if err:
        return {"status": "error", "error": err}
    exports = data.get("exports", {})
    if old_name not in exports:
        return {"status": "not_found", "skill": old_name}
    if new_name in exports:
        return {"status": "error", "error": f"Target name '{new_name}' already exists in manifest"}
    exports[new_name] = exports.pop(old_name)
    write_manifest(manifest_path, data)
    return {"status": "ok", "action": "renamed", "from": old_name, "to": new_name}


def _version_sort_key(version):
    """Semver-descending sort key (used with reverse=True → newest first).

    Splits `X.Y.Z[-prerelease][+build]` into numeric release components so
    0.10.0 sorts above 0.9.0 (a known LLM-unreliable numeric-vs-lexical case).
    A non-numeric component sorts below any numeric one at the same position;
    per semver, a version WITHOUT a prerelease outranks the same version WITH
    one (1.0.0 > 1.0.0-rc1).
    """
    core = str(version).split("+", 1)[0]
    main_part, _, pre = core.partition("-")
    release = []
    for part in main_part.split("."):
        if part.isdigit():
            release.append((1, int(part), ""))
        else:
            release.append((0, 0, part))
    # pre == "" (no prerelease) must sort ABOVE a prerelease, i.e. compare higher.
    return (release, pre == "", pre)


def cmd_affected_versions(manifest_path, skills_folder, skill_name):
    data, err = read_manifest(manifest_path)
    if err:
        return {"status": "error", "error": err}

    manifest_versions = []
    entry = data.get("exports", {}).get(skill_name)
    if entry:
        versions = entry.get("versions", {})
        if isinstance(versions, dict):
            manifest_versions = list(versions.keys())
        elif isinstance(versions, list):  # residual v1 safety
            manifest_versions = list(versions)

    on_disk_versions = []
    skill_dir = Path(skills_folder) / skill_name
    if skill_dir.is_dir():
        for child in skill_dir.iterdir():
            if child.name == "active":
                continue  # the active symlink is not a version
            if child.is_dir():
                on_disk_versions.append(child.name)

    union = sorted(set(manifest_versions) | set(on_disk_versions), key=_version_sort_key, reverse=True)

    return {
        "status": "ok",
        "skill": skill_name,
        "affected_versions": union,
        "count": len(union),
        "sources": {
            "manifest": sorted(set(manifest_versions), key=_version_sort_key, reverse=True),
            "on_disk": sorted(set(on_disk_versions), key=_version_sort_key, reverse=True),
        },
    }


USAGE = ("Usage: uv run skf-manifest-ops.py <skills-folder> <command> [args]\n"
         "Commands: read, get <name>, set <name> <version> [--ides a,b] [--keep-last-exported], "
         "set <name> --version-of <metadata.json> [--ides a,b], remove <name>, "
         "deprecate <name> [version...], rename <old> <new>, affected-versions <name>")


class ArgumentsError(Exception):
    """A command line argparse refused: main() answers it the way this script always has."""


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ArgumentsError(message)


def _names_version_file(argv) -> bool:
    """True when an option of this command line is --version-of. What follows `--` is no option."""
    options = argv[:argv.index("--")] if "--" in argv else argv
    return any(arg == "--version-of" or arg.startswith("--version-of=") for arg in options)


def _build_parser(version_of: bool = False) -> argparse.ArgumentParser:
    # `set` takes a typed version or --version-of, never both. The caller says which of the two this call is: argparse
    # gives an optional positional its default as soon as an option follows the name, and drops the version after it.
    # A flag is spelled in full: an abbreviation (`--ide`, `--keep`) is an extra argument, ignored. argparse gives a
    # command's parser no allow_abbrev of the parent's, so each one is told.
    parser = _Parser(prog="skf-manifest-ops.py", allow_abbrev=False,
                     description="Read and change the export manifest, .export-manifest.json.")
    parser.add_argument("skills_folder", metavar="skills-folder", help="the folder that holds .export-manifest.json")
    sub = parser.add_subparsers(dest="command", required=True)

    def command(name: str, help_text: str) -> argparse.ArgumentParser:
        return sub.add_parser(name, help=help_text, allow_abbrev=False)

    command("read", "read the whole manifest")
    command("get", "one skill's entry").add_argument("name")
    p_set = command("set", "add or update a skill with its active version")
    p_set.add_argument("name")
    if version_of:
        p_set.add_argument("--version-of", required=True, metavar="METADATA_JSON",
                           help="read the version from the `version` of this metadata.json")
    else:
        p_set.add_argument("version")
    p_set.add_argument("--ides", help="a comma-separated IDE list to union into the version entry")
    p_set.add_argument("--keep-last-exported", action="store_true",
                       help="keep the version's last_exported date (today only when it has none)")
    command("remove", "remove a skill from the manifest").add_argument("name")
    p_deprecate = command("deprecate", "mark every version, or each version given, as deprecated")
    p_deprecate.add_argument("name")
    p_deprecate.add_argument("versions", nargs="*")
    p_rename = command("rename", "rename a skill entry")
    p_rename.add_argument("old_name")
    p_rename.add_argument("new_name")
    command("affected-versions", "every version of a skill a rename must move").add_argument("name")
    return parser


def main(argv=None):
    """Exit 1 with the usage on stderr when the skills folder or the command is missing, and exit 1 with a JSON
    error for an unknown command or missing arguments, as before; extra arguments, an abbreviated flag among them,
    are ignored, except beside `set --version-of`, where one could be a version."""
    argv = sys.argv[1:] if argv is None else list(argv)
    if len(argv) < 2:
        print(USAGE, file=sys.stderr)
        sys.exit(1)
    version_of = _names_version_file(argv)
    try:
        args, extra = _build_parser(version_of).parse_known_args(argv)
    except ArgumentsError:
        print(json.dumps({"status": "error", "error": f"Unknown command or missing args: {argv[1]}"}, indent=2))
        sys.exit(1)
    skills_folder = Path(args.skills_folder)
    manifest_path = skills_folder / ".export-manifest.json"
    command = args.command

    if command == "read":
        result = cmd_read(manifest_path)
    elif command == "get":
        result = cmd_get(manifest_path, args.name)
    elif command == "set":
        ides_arg = [s for s in args.ides.split(",") if s] if args.ides is not None else None
        version, error = (args.version, None) if not version_of else (
            (None, f"set --version-of takes no other argument, and got {extra}") if extra else
            stated_version(args.version_of))
        result = {"status": "error", "error": error} if error else cmd_set(
            manifest_path, args.name, version, ides_arg, keep_last_exported=args.keep_last_exported)
    elif command == "remove":
        result = cmd_remove(manifest_path, args.name)
    elif command == "deprecate":
        named = args.versions
        result = cmd_deprecate(manifest_path, args.name, named[0] if len(named) == 1 else named or None)
    elif command == "rename":
        result = cmd_rename(manifest_path, args.old_name, args.new_name)
    else:
        result = cmd_affected_versions(manifest_path, skills_folder, args.name)

    print(json.dumps(result, indent=2))
    sys.exit(0 if result["status"] == "ok" else 1)


if __name__ == "__main__":
    main()
