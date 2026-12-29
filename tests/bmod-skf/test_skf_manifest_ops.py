#!/usr/bin/env python3
"""Tests for skf-manifest-ops.py."""

from __future__ import annotations

import importlib.util
import json
import os
import stat
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "skf_manifest_ops",
    Path(__file__).parents[2] / "skills" / "bmod-skf" / "scripts" / "skf-manifest-ops.py",
)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
HELD_CLOCK = Path(__file__).parents[2] / "test" / "held_clock.py"
_CLOCK_SPEC = importlib.util.spec_from_file_location("held_clock_for_manifest_ops", HELD_CLOCK)
held_clock = importlib.util.module_from_spec(_CLOCK_SPEC)
_CLOCK_SPEC.loader.exec_module(held_clock)
clock_at = held_clock.clock_at

# One day in UTC. Its last second falls in the next day where the time is ahead of UTC, its first in the day before
# where it is behind.
FIRST, LAST = (datetime(2026, 12, 21, *at, tzinfo=timezone.utc) for at in ((0, 0, 0), (23, 59, 59)))


@pytest.fixture
def manifest_path(tmp_path):
    """Provide a manifest path inside a temporary directory."""
    return tmp_path / ".export-manifest.json"


class TestManifestOps:
    """Manifest operations tests (sequential within each test method)."""

    def test_read_empty_manifest(self, manifest_path):
        """S1: Read empty (no file)."""
        r = mod.cmd_read(manifest_path)
        assert r["status"] == "ok"
        assert r["manifest"]["exports"] == {}

    def test_set_and_get_skill(self, manifest_path):
        """S2: Set a skill and verify v2 persistence."""
        r = mod.cmd_set(manifest_path, "cocoindex", "2.0.0")
        assert r["status"] == "ok"
        assert r["version"] == "2.0.0"
        # Verify written in v2 format
        r = mod.cmd_get(manifest_path, "cocoindex")
        assert r["entry"]["active_version"] == "2.0.0"
        assert isinstance(r["entry"]["versions"], dict)
        assert "2.0.0" in r["entry"]["versions"]
        assert r["entry"]["versions"]["2.0.0"]["status"] == "active"

    def test_update_version(self, manifest_path):
        """S3: Update version archives old, activates new."""
        mod.cmd_set(manifest_path, "cocoindex", "2.0.0")
        mod.cmd_set(manifest_path, "cocoindex", "2.1.0")
        r = mod.cmd_get(manifest_path, "cocoindex")
        assert r["entry"]["active_version"] == "2.1.0"
        assert "2.0.0" in r["entry"]["versions"]
        assert "2.1.0" in r["entry"]["versions"]
        assert r["entry"]["versions"]["2.0.0"]["status"] == "archived"
        assert r["entry"]["versions"]["2.1.0"]["status"] == "active"

    def test_get_nonexistent(self, manifest_path):
        """S4: Get nonexistent."""
        mod.cmd_set(manifest_path, "cocoindex", "2.0.0")
        r = mod.cmd_get(manifest_path, "react")
        assert r["status"] == "not_found"
        assert "cocoindex" in r["available"]

    def test_deprecate_skill(self, manifest_path):
        """S5: Deprecate all versions via v2 status field."""
        mod.cmd_set(manifest_path, "cocoindex", "2.0.0")
        r = mod.cmd_deprecate(manifest_path, "cocoindex")
        assert r["status"] == "ok"
        r = mod.cmd_get(manifest_path, "cocoindex")
        assert r["entry"]["versions"]["2.0.0"]["status"] == "deprecated"

    def test_deprecate_specific_version(self, manifest_path):
        """S6: Deprecate specific version via v2 status field."""
        mod.cmd_set(manifest_path, "react", "18.0.0")
        r = mod.cmd_deprecate(manifest_path, "react", "18.0.0")
        assert r["status"] == "ok"
        r = mod.cmd_get(manifest_path, "react")
        assert r["entry"]["versions"]["18.0.0"]["status"] == "deprecated"

    def test_rename_skill(self, manifest_path):
        """S7: Rename."""
        mod.cmd_set(manifest_path, "react", "18.0.0")
        r = mod.cmd_rename(manifest_path, "react", "react-dom")
        assert r["status"] == "ok"
        r = mod.cmd_get(manifest_path, "react-dom")
        assert r["status"] == "ok"
        r = mod.cmd_get(manifest_path, "react")
        assert r["status"] == "not_found"

    def test_rename_collision(self, manifest_path):
        """S8: Rename collision."""
        mod.cmd_set(manifest_path, "cocoindex", "2.0.0")
        mod.cmd_set(manifest_path, "react-dom", "18.0.0")
        r = mod.cmd_rename(manifest_path, "cocoindex", "react-dom")
        assert r["status"] == "error"
        assert "already exists" in r["error"]

    def test_remove_skill(self, manifest_path):
        """S9: Remove."""
        mod.cmd_set(manifest_path, "cocoindex", "2.0.0")
        r = mod.cmd_remove(manifest_path, "cocoindex")
        assert r["status"] == "ok"
        r = mod.cmd_get(manifest_path, "cocoindex")
        assert r["status"] == "not_found"

    def test_schema_version_written(self, manifest_path):
        """S10: Manifest includes schema_version 2."""
        mod.cmd_set(manifest_path, "cocoindex", "2.0.0")
        r = mod.cmd_read(manifest_path)
        assert r["manifest"]["schema_version"] == "2"

    def test_v1_migration(self, manifest_path):
        """S11: V1 manifest is migrated to v2 on read."""
        v1_data = {
            "exports": {
                "cocoindex": {
                    "active_version": "1.0.0",
                    "versions": ["1.0.0"],
                    "deprecated": False,
                }
            },
            "updated_at": "2026-04-01T00:00:00+00:00",
        }
        manifest_path.write_text(json.dumps(v1_data), encoding="utf-8")
        r = mod.cmd_get(manifest_path, "cocoindex")
        assert r["status"] == "ok"
        assert isinstance(r["entry"]["versions"], dict)
        assert "1.0.0" in r["entry"]["versions"]
        assert r["entry"]["versions"]["1.0.0"]["status"] == "active"
        assert "ides" in r["entry"]["versions"]["1.0.0"]
        assert "platforms" not in r["entry"]["versions"]["1.0.0"]

    def test_platforms_to_ides_normalization(self, manifest_path):
        """S12: Legacy `platforms` field is renamed to `ides` on read (issue #148)."""
        legacy_v2 = {
            "schema_version": "2",
            "exports": {
                "cocoindex": {
                    "active_version": "2.0.0",
                    "versions": {
                        "2.0.0": {
                            "platforms": ["claude-code", "cursor"],
                            "last_exported": "2026-04-01",
                            "status": "active",
                        }
                    },
                }
            },
        }
        manifest_path.write_text(json.dumps(legacy_v2), encoding="utf-8")
        r = mod.cmd_get(manifest_path, "cocoindex")
        assert r["status"] == "ok"
        entry = r["entry"]["versions"]["2.0.0"]
        assert entry["ides"] == ["claude-code", "cursor"]
        assert "platforms" not in entry

    def test_platforms_to_ides_preserved_on_set(self, manifest_path):
        """S13: cmd_set preserves legacy `platforms` as `ides` when touching a version."""
        legacy_v2 = {
            "schema_version": "2",
            "exports": {
                "cocoindex": {
                    "active_version": "2.0.0",
                    "versions": {
                        "2.0.0": {
                            "platforms": ["claude-code"],
                            "last_exported": "2026-04-01",
                            "status": "active",
                        }
                    },
                }
            },
        }
        manifest_path.write_text(json.dumps(legacy_v2), encoding="utf-8")
        # Re-set the same version — should keep the IDE list, rewritten under `ides`
        mod.cmd_set(manifest_path, "cocoindex", "2.0.0")
        r = mod.cmd_get(manifest_path, "cocoindex")
        entry = r["entry"]["versions"]["2.0.0"]
        assert entry["ides"] == ["claude-code"]
        assert "platforms" not in entry

    def test_ides_and_platforms_both_present_prefers_ides(self, manifest_path):
        """S14: When both keys exist (shouldn't happen, but be safe), `ides` wins."""
        data = {
            "schema_version": "2",
            "exports": {
                "cocoindex": {
                    "active_version": "2.0.0",
                    "versions": {
                        "2.0.0": {
                            "ides": ["cursor"],
                            "platforms": ["claude-code"],
                            "last_exported": "2026-04-01",
                            "status": "active",
                        }
                    },
                }
            },
        }
        manifest_path.write_text(json.dumps(data), encoding="utf-8")
        r = mod.cmd_get(manifest_path, "cocoindex")
        entry = r["entry"]["versions"]["2.0.0"]
        assert entry["ides"] == ["cursor"]
        assert "platforms" not in entry

    def test_set_with_ides_writes_sorted_deduped(self, manifest_path):
        """S15: cmd_set(ides=...) on a new version records the deduped, sorted list."""
        mod.cmd_set(manifest_path, "cocoindex", "2.0.0", ides=["cursor", "claude-code", "cursor"])
        r = mod.cmd_get(manifest_path, "cocoindex")
        entry = r["entry"]["versions"]["2.0.0"]
        assert entry["ides"] == ["claude-code", "cursor"]

    def test_set_with_ides_unions_existing(self, manifest_path):
        """S16: cmd_set(ides=...) unions into the version's existing ides; absence preserves."""
        mod.cmd_set(manifest_path, "cocoindex", "2.0.0", ides=["claude-code"])
        # Re-set same version with a new IDE → union, deduped + sorted
        mod.cmd_set(manifest_path, "cocoindex", "2.0.0", ides=["cursor", "claude-code"])
        entry = mod.cmd_get(manifest_path, "cocoindex")["entry"]["versions"]["2.0.0"]
        assert entry["ides"] == ["claude-code", "cursor"]
        # Re-set with no --ides → existing list preserved verbatim (backward-compatible)
        mod.cmd_set(manifest_path, "cocoindex", "2.0.0")
        entry = mod.cmd_get(manifest_path, "cocoindex")["entry"]["versions"]["2.0.0"]
        assert entry["ides"] == ["claude-code", "cursor"]

    def test_set_archives_stranded_active_when_active_version_pre_advanced(self, manifest_path):
        """S18: set archives any *other* still-active version, even when active_version
        was advanced to the new version before set ran. Guards the single-active invariant
        against a pre-advanced active_version (the genuine prior version must not stay active)."""
        data = {
            "schema_version": "2",
            "exports": {
                "cocoindex": {
                    "active_version": "2.1.0",  # advanced to the new version before set ran
                    "versions": {
                        "2.0.0": {
                            "ides": ["claude-code"],
                            "last_exported": "2026-05-01",
                            "status": "active",
                        }
                    },
                }
            },
        }
        manifest_path.write_text(json.dumps(data), encoding="utf-8")
        mod.cmd_set(manifest_path, "cocoindex", "2.1.0")
        entry = mod.cmd_get(manifest_path, "cocoindex")["entry"]
        versions = entry["versions"]
        assert entry["active_version"] == "2.1.0"
        assert versions["2.1.0"]["status"] == "active"
        assert versions["2.0.0"]["status"] == "archived"
        # Exactly one active version remains.
        assert [v for v, e in versions.items() if e["status"] == "active"] == ["2.1.0"]

    def test_set_does_not_touch_deprecated_versions(self, manifest_path):
        """S19: archiving other actives leaves deprecated versions untouched."""
        data = {
            "schema_version": "2",
            "exports": {
                "cocoindex": {
                    "active_version": "2.0.0",
                    "versions": {
                        "1.0.0": {"ides": [], "last_exported": "2026-01-01", "status": "deprecated"},
                        "2.0.0": {"ides": [], "last_exported": "2026-04-01", "status": "active"},
                    },
                }
            },
        }
        manifest_path.write_text(json.dumps(data), encoding="utf-8")
        mod.cmd_set(manifest_path, "cocoindex", "2.1.0")
        versions = mod.cmd_get(manifest_path, "cocoindex")["entry"]["versions"]
        assert versions["1.0.0"]["status"] == "deprecated"
        assert versions["2.0.0"]["status"] == "archived"
        assert versions["2.1.0"]["status"] == "active"

    def test_cli_set_parses_ides_flag(self, manifest_path):
        """S17: the `set ... --ides a,b` CLI dispatch path parses and unions the list."""
        script = Path(__file__).parents[2] / "skills" / "bmod-skf" / "scripts" / "skf-manifest-ops.py"
        proc = subprocess.run(
            [sys.executable, str(script), str(manifest_path.parent),
             "set", "cocoindex", "2.0.0", "--ides", "cursor,claude-code"],
            capture_output=True, text=True, timeout=30,
        )
        assert proc.returncode == 0, proc.stderr
        entry = mod.cmd_get(manifest_path, "cocoindex")["entry"]["versions"]["2.0.0"]
        assert entry["ides"] == ["claude-code", "cursor"]

    def test_set_archives_double_stranded_active_versions(self, manifest_path):
        """S20: two stranded active versions exist; setting a new version archives both."""
        data = {
            "schema_version": "2",
            "exports": {
                "cocoindex": {
                    "active_version": "3.0.0",
                    "versions": {
                        "1.0.0": {"ides": ["cursor"], "last_exported": "2026-01-01", "status": "active"},
                        "2.0.0": {"ides": ["claude-code"], "last_exported": "2026-03-01", "status": "active"},
                        "3.0.0": {"ides": [], "last_exported": "2026-05-01", "status": "archived"},
                    },
                }
            },
        }
        manifest_path.write_text(json.dumps(data), encoding="utf-8")
        mod.cmd_set(manifest_path, "cocoindex", "4.0.0")
        entry = mod.cmd_get(manifest_path, "cocoindex")["entry"]
        versions = entry["versions"]
        assert entry["active_version"] == "4.0.0"
        assert versions["1.0.0"]["status"] == "archived"
        assert versions["2.0.0"]["status"] == "archived"
        assert versions["3.0.0"]["status"] == "archived"
        assert versions["4.0.0"]["status"] == "active"
        active = [v for v, e in versions.items() if e["status"] == "active"]
        assert active == ["4.0.0"]

    def test_set_same_version_idempotent(self, manifest_path):
        """S21: setting the same version twice is idempotent — single active, no state change."""
        mod.cmd_set(manifest_path, "cocoindex", "2.0.0")
        mod.cmd_set(manifest_path, "cocoindex", "2.0.0")
        entry = mod.cmd_get(manifest_path, "cocoindex")["entry"]
        versions = entry["versions"]
        assert entry["active_version"] == "2.0.0"
        assert versions["2.0.0"]["status"] == "active"
        active = [v for v, e in versions.items() if e["status"] == "active"]
        assert active == ["2.0.0"]

    def test_set_first_version_on_empty_skill(self, manifest_path):
        """S22: set on a skill with zero prior versions creates the first version correctly."""
        manifest_path.write_text(json.dumps({"schema_version": "2", "exports": {}}), encoding="utf-8")
        mod.cmd_set(manifest_path, "newskill", "1.0.0")
        entry = mod.cmd_get(manifest_path, "newskill")["entry"]
        versions = entry["versions"]
        assert entry["active_version"] == "1.0.0"
        assert len(versions) == 1
        assert versions["1.0.0"]["status"] == "active"

    def test_cli_set_stranded_active_version(self, manifest_path):
        """S23: CLI E2E — subprocess set on pre-advanced manifest archives the stranded version."""
        data = {
            "schema_version": "2",
            "exports": {
                "cocoindex": {
                    "active_version": "2.1.0",
                    "versions": {
                        "2.0.0": {"ides": ["claude-code"], "last_exported": "2026-05-01", "status": "active"},
                    },
                }
            },
        }
        manifest_path.write_text(json.dumps(data), encoding="utf-8")
        script = Path(__file__).parents[2] / "skills" / "bmod-skf" / "scripts" / "skf-manifest-ops.py"
        proc = subprocess.run(
            [sys.executable, str(script), str(manifest_path.parent), "set", "cocoindex", "2.1.0"],
            capture_output=True, text=True, timeout=30,
        )
        assert proc.returncode == 0, proc.stderr
        result = json.loads(proc.stdout)
        assert result["status"] == "ok"
        entry = mod.cmd_get(manifest_path, "cocoindex")["entry"]
        assert entry["active_version"] == "2.1.0"
        assert entry["versions"]["2.0.0"]["status"] == "archived"
        assert entry["versions"]["2.1.0"]["status"] == "active"
        active = [v for v, e in entry["versions"].items() if e["status"] == "active"]
        assert active == ["2.1.0"]

    def test_set_multi_skill_isolation(self, manifest_path):
        """S24: archiving actives in one skill does not affect another skill's versions."""
        mod.cmd_set(manifest_path, "alpha", "1.0.0")
        mod.cmd_set(manifest_path, "beta", "1.0.0")
        mod.cmd_set(manifest_path, "alpha", "2.0.0")
        alpha = mod.cmd_get(manifest_path, "alpha")["entry"]
        beta = mod.cmd_get(manifest_path, "beta")["entry"]
        assert alpha["active_version"] == "2.0.0"
        assert alpha["versions"]["1.0.0"]["status"] == "archived"
        assert alpha["versions"]["2.0.0"]["status"] == "active"
        assert beta["active_version"] == "1.0.0"
        assert beta["versions"]["1.0.0"]["status"] == "active"

    def test_set_after_deprecate_all(self, manifest_path):
        """S25: setting a new version after deprecating all versions activates it correctly."""
        mod.cmd_set(manifest_path, "cocoindex", "1.0.0")
        mod.cmd_deprecate(manifest_path, "cocoindex")
        mod.cmd_set(manifest_path, "cocoindex", "2.0.0")
        entry = mod.cmd_get(manifest_path, "cocoindex")["entry"]
        assert entry["active_version"] == "2.0.0"
        assert entry["versions"]["1.0.0"]["status"] == "deprecated"
        assert entry["versions"]["2.0.0"]["status"] == "active"

    def test_set_on_v1_migrated_manifest(self, manifest_path):
        """S26: set on a freshly-migrated v1 manifest archives the old active correctly."""
        v1_data = {
            "exports": {
                "cocoindex": {
                    "active_version": "1.0.0",
                    "versions": ["1.0.0", "0.9.0"],
                    "deprecated": False,
                }
            },
            "updated_at": "2026-01-01T00:00:00+00:00",
        }
        manifest_path.write_text(json.dumps(v1_data), encoding="utf-8")
        mod.cmd_set(manifest_path, "cocoindex", "2.0.0")
        entry = mod.cmd_get(manifest_path, "cocoindex")["entry"]
        assert entry["active_version"] == "2.0.0"
        assert entry["versions"]["1.0.0"]["status"] == "archived"
        assert entry["versions"]["0.9.0"]["status"] == "archived"
        assert entry["versions"]["2.0.0"]["status"] == "active"
        active = [v for v, e in entry["versions"].items() if e["status"] == "active"]
        assert active == ["2.0.0"]

    def test_read_manifest_single_active_invariant(self, manifest_path):
        """S27: full manifest read after multiple operations shows single-active per skill."""
        mod.cmd_set(manifest_path, "alpha", "1.0.0")
        mod.cmd_set(manifest_path, "alpha", "2.0.0")
        mod.cmd_set(manifest_path, "beta", "1.0.0")
        mod.cmd_deprecate(manifest_path, "beta", "1.0.0")
        mod.cmd_set(manifest_path, "beta", "2.0.0")
        result = mod.cmd_read(manifest_path)
        assert result["status"] == "ok"
        for skill_name, entry in result["manifest"]["exports"].items():
            active = [v for v, e in entry["versions"].items() if e["status"] == "active"]
            assert len(active) == 1, f"{skill_name} has {len(active)} active versions: {active}"


SCRIPT = Path(__file__).parents[2] / "skills" / "bmod-skf" / "scripts" / "skf-manifest-ops.py"


def _cli(folder: Path, *args: str) -> tuple[int, dict]:
    proc = subprocess.run([sys.executable, str(SCRIPT), str(folder), *args], capture_output=True, timeout=60)
    return proc.returncode, json.loads(proc.stdout.decode("utf-8"))


def _today() -> set[str]:
    """Today's UTC date, and yesterday's: midnight can pass between the write and this call, which comes after it.
    For a write by a process of its own, on the real clock."""
    now = datetime.now(timezone.utc)
    return {now.strftime("%Y-%m-%d"), (now - timedelta(days=1)).strftime("%Y-%m-%d")}


def test_a_date_written_just_before_midnight_is_one_of_today_s(manifest_path, monkeypatch):
    monkeypatch.setattr(mod, "datetime", clock_at(LAST))
    mod.cmd_set(manifest_path, "cocoindex", "1.0.0")
    monkeypatch.setitem(globals(), "datetime", clock_at(LAST + timedelta(seconds=1)))
    written = mod.cmd_get(manifest_path, "cocoindex")["entry"]["versions"]["1.0.0"]["last_exported"]
    assert (written, _today()) == ("2026-12-21", {"2026-12-21", "2026-12-22"})


@pytest.mark.parametrize("zone, moment, here", [("SKF-14", LAST, "2026-12-22"), ("SKF+12", FIRST, "2026-12-20")],
                         ids=["ahead", "behind"])
def test_the_date_written_is_the_one_in_utc_not_the_one_here(manifest_path, zone, moment, here):
    """In a zone of the test's own: where the machine is in UTC, as in CI, the two dates are always the same. The script
    runs as a process of its own, since on Windows a process that runs cannot change its time zone."""
    def run(script: Path, *args: str) -> str:
        return subprocess.run([sys.executable, str(HELD_CLOCK), moment.isoformat(), str(script), *args], check=True,
                              capture_output=True, timeout=60, env={**os.environ, "TZ": zone}).stdout.decode().strip()

    date_here = manifest_path.with_name("date_here.py")
    date_here.write_text("import datetime\nprint(datetime.datetime.now().date())\n", encoding="utf-8")
    assert run(date_here) == here, ("the process's date at the held moment is not the one in this zone (TZ not read, "
                                    "or the clock not held)")
    run(SCRIPT, str(manifest_path.parent), "set", "cocoindex", "1.0.0")
    written = mod.cmd_get(manifest_path, "cocoindex")["entry"]["versions"]["1.0.0"]["last_exported"]
    assert written == "2026-12-21"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
class TestManifestMode:
    """The manifest is committed and shared: a write must not leave it readable by its owner alone."""

    @pytest.mark.parametrize("mode", [0o644, 0o664, 0o640, 0o600], ids=oct)
    def test_every_write_keeps_the_mode(self, manifest_path, mode):
        mod.cmd_set(manifest_path, "cocoindex", "1.0.0")
        for write in (
            lambda: mod.cmd_set(manifest_path, "cocoindex", "2.0.0"),
            lambda: mod.cmd_deprecate(manifest_path, "cocoindex", ["1.0.0"]),
            lambda: mod.cmd_rename(manifest_path, "cocoindex", "coco"),
            lambda: mod.cmd_remove(manifest_path, "coco"),
        ):
            manifest_path.chmod(mode)
            assert write()["status"] == "ok"
            assert stat.S_IMODE(manifest_path.stat().st_mode) == mode

    @pytest.mark.parametrize("umask", [0o022, 0o002, 0o077], ids=oct)
    def test_a_new_manifest_gets_the_umask_s_mode(self, manifest_path, umask):
        before = os.umask(umask)
        try:
            mod.cmd_set(manifest_path, "cocoindex", "1.0.0")
            assert os.umask(umask) == umask  # the write put the umask back
        finally:
            os.umask(before)
        assert stat.S_IMODE(manifest_path.stat().st_mode) == 0o666 & ~umask

    def test_a_file_system_without_modes_still_gets_the_manifest(self, manifest_path, monkeypatch):
        def refuse(*args, **kwargs):
            raise PermissionError("no modes here")

        monkeypatch.setattr(mod.os, "chmod", refuse)
        assert mod.cmd_set(manifest_path, "cocoindex", "1.0.0")["status"] == "ok"
        assert [p.name for p in manifest_path.parent.iterdir()] == [manifest_path.name]


class TestFlagsAreSpelledInFull:
    """The parsers take no abbreviation: `--ide` and `--keep` are extra arguments, which main() ignores, not
    `--ides` and `--keep-last-exported` (argparse's prefix matching is off in each command's parser too)."""

    def test_an_abbreviated_ides_flag_is_ignored(self, manifest_path):
        code, out = _cli(manifest_path.parent, "set", "cocoindex", "2.0.0", "--ide", "cursor")
        assert (code, out["status"]) == (0, "ok")
        assert mod.cmd_get(manifest_path, "cocoindex")["entry"]["versions"]["2.0.0"]["ides"] == []

    def test_an_abbreviated_keep_flag_is_ignored(self, manifest_path):
        manifest_path.write_bytes(json.dumps({"schema_version": "2", "exports": {"cognee": {
            "active_version": "0.6.0", "versions": {
                "0.6.0": {"ides": [], "last_exported": "2026-02-01", "status": "active"},
                "0.5.0": {"ides": [], "last_exported": "2025-03-04", "status": "archived"}}}}}).encode("utf-8"))
        code, _ = _cli(manifest_path.parent, "set", "cognee", "0.5.0", "--keep")
        assert code == 0
        assert mod.cmd_get(manifest_path, "cognee")["entry"]["versions"]["0.5.0"]["last_exported"] in _today()

    def test_every_parser_refuses_abbreviations(self):
        parser = mod._build_parser()
        [sub] = [a for a in parser._actions if a.__class__.__name__ == "_SubParsersAction"]
        assert parser.allow_abbrev is False
        assert {name: command.allow_abbrev for name, command in sub.choices.items()} == {
            name: False for name in sub.choices}


class TestVersionOf:
    """`set --version-of <metadata.json>`: Export Skill's call, so that no command holds the version that file states."""

    @pytest.fixture
    def metadata(self, tmp_path):
        """A package folder whose name is another version than the one its metadata.json states."""
        path = tmp_path / "it's a skill" / "1.2.3" / "demo" / "metadata.json"
        path.parent.mkdir(parents=True)
        return path

    @pytest.mark.parametrize("stated", ["1.2.3", "1.2.3+build.5", "1.2.4", "v1.2.3", " 1.2.3 ", "it's 1.2.3", "-1.2.3", "1.2.3 \u00e9",
                                        "--ides=cursor", "--version-of=x"])
    def test_it_records_what_the_typed_version_records(self, manifest_path, metadata, stated):
        """The same entry as `set <name> <version>` with that text, whatever it holds."""
        before = {"schema_version": "2", "exports": {"demo": {"active_version": "1.0.0", "versions": {
            "1.0.0": {"ides": ["claude-code"], "last_exported": "2026-02-01", "status": "active"}}}}}
        metadata.write_bytes(json.dumps({"name": "demo", "version": stated, "spec_version": "1.3"}).encode("utf-8"))
        entries = []
        for version in (["--version-of", str(metadata), "--", "demo"], [f"--version-of={metadata}", "--", "demo"], ["--", "demo", stated]):
            manifest_path.write_bytes(json.dumps(before).encode("utf-8"))
            code, out = _cli(manifest_path.parent, "set", "--ides=cursor", *version)
            assert (code, out["status"], out["version"]) == (0, "ok", stated)
            entry = mod.cmd_get(manifest_path, "demo")["entry"]
            assert entry["versions"][stated].pop("last_exported") in _today()
            entries.append(entry)
        assert entries[0] == entries[1] == entries[2] == {"active_version": stated, "versions": {
            "1.0.0": {"ides": ["claude-code"], "last_exported": "2026-02-01", "status": "archived"},
            stated: {"ides": ["cursor"], "status": "active"}}}

    @pytest.mark.parametrize(("held", "error"), [
        (None, "cannot read the version of"), (b"{", "cannot read the version of"), (b"\xff", "cannot read the version of"),
        (b'\xef\xbb\xbf{"version": "1.2.3"}', "cannot read the version of"),  # a byte order mark, as the gate reads it
        (b"[]", "names no `version`"), (b"{}", "names no `version`"), (b'{"version": ""}', "names no `version`"),
        (b'{"version": null}', "names no `version`"), (b'{"version": 1.4}', "names no `version`")])
    def test_a_file_that_states_none_leaves_the_manifest_as_it_was(self, manifest_path, metadata, held, error):
        """The export gate refuses each of these before the export starts, so only a file changed since then ends here."""
        manifest_path.write_bytes(b'{"schema_version": "2", "exports": {}}')
        if held is not None:
            metadata.write_bytes(held)
        code, out = _cli(manifest_path.parent, "set", "--version-of", str(metadata), "--", "demo")
        assert (code, out["status"]) == (1, "error") and error in out["error"] and str(metadata) in out["error"]
        assert manifest_path.read_bytes() == b'{"schema_version": "2", "exports": {}}'

    @pytest.mark.parametrize("typed", [["demo", "2.0.0"], ["demo", "--ide", "cursor"], ["--", "demo", "--keep"], ["--", "demo", "-1.2.3"], []])
    def test_it_takes_no_version_beside_it(self, manifest_path, metadata, typed):
        metadata.write_bytes(b'{"version": "1.2.3"}')
        code, out = _cli(manifest_path.parent, "set", "--version-of", str(metadata), *typed)
        assert (code, out["status"]) == (1, "error") and not manifest_path.exists()

    def test_a_typed_version_after_an_option_is_still_read(self, manifest_path):
        code, out = _cli(manifest_path.parent, "set", "demo", "--ides", "cursor", "2.0.0", "--keep-last-exported")
        assert (code, out["version"]) == (0, "2.0.0")


class TestDropKeepAndOlderVersions:
    """#1160: Drop Skill's keep (`set --keep-last-exported`) and its one deprecate call over several versions."""

    @pytest.fixture
    def seeded(self, manifest_path):
        manifest_path.write_bytes(json.dumps({"schema_version": "2", "exports": {"cognee": {
            "active_version": "0.6.0", "versions": {
                "0.6.0": {"ides": ["claude-code"], "last_exported": "2026-02-01", "status": "active"},
                "0.5.0": {"ides": ["cursor"], "last_exported": "2025-03-04", "status": "archived"},
                "0.4.0": {"ides": [], "status": "archived"},
                "0.1.0": {"ides": [], "last_exported": "2024-01-01", "status": "deprecated"}}}}}).encode("utf-8"))
        return manifest_path

    def _versions(self, manifest_path) -> dict:
        return mod.cmd_get(manifest_path, "cognee")["entry"]["versions"]

    def test_set_keep_last_exported_keeps_the_date(self, seeded):
        r = mod.cmd_set(seeded, "cognee", "0.5.0", keep_last_exported=True)
        assert r["status"] == "ok"
        assert mod.cmd_get(seeded, "cognee")["entry"]["active_version"] == "0.5.0"
        versions = self._versions(seeded)
        assert versions["0.5.0"] == {"ides": ["cursor"], "last_exported": "2025-03-04", "status": "active"}
        assert (versions["0.6.0"]["status"], versions["0.6.0"]["last_exported"]) == ("archived", "2026-02-01")
        assert versions["0.1.0"]["status"] == "deprecated"

    def test_set_keep_last_exported_stamps_today_on_a_version_with_no_date(self, seeded, monkeypatch):
        monkeypatch.setattr(mod, "datetime", clock_at(FIRST))
        mod.cmd_set(seeded, "cognee", "0.4.0", keep_last_exported=True)
        assert self._versions(seeded)["0.4.0"]["last_exported"] == "2026-12-21"

    def test_set_without_the_flag_still_stamps_today(self, seeded, monkeypatch):
        monkeypatch.setattr(mod, "datetime", clock_at(LAST))
        mod.cmd_set(seeded, "cognee", "0.5.0")
        assert self._versions(seeded)["0.5.0"]["last_exported"] == "2026-12-21"

    def test_cli_set_keep_last_exported(self, seeded):
        code, out = _cli(seeded.parent, "set", "cognee", "0.5.0", "--keep-last-exported")
        assert (code, out["status"]) == (0, "ok")
        assert self._versions(seeded)["0.5.0"]["last_exported"] == "2025-03-04"
        code, _ = _cli(seeded.parent, "set", "cognee", "0.5.0", "--ides", "claude-code", "--keep-last-exported")
        assert code == 0
        assert self._versions(seeded)["0.5.0"] == {"ides": ["claude-code", "cursor"], "last_exported": "2025-03-04",
                                                   "status": "active"}

    def test_deprecate_several_versions_in_one_call(self, seeded):
        r = mod.cmd_deprecate(seeded, "cognee", ["0.5.0", "0.4.0"])
        assert (r["status"], r["versions"]) == ("ok", ["0.5.0", "0.4.0"])
        assert {v: e["status"] for v, e in self._versions(seeded).items()} == {
            "0.6.0": "active", "0.5.0": "deprecated", "0.4.0": "deprecated", "0.1.0": "deprecated"}
        assert mod.cmd_get(seeded, "cognee")["entry"]["active_version"] == "0.6.0"

    def test_cli_deprecate_several_versions(self, seeded):
        code, out = _cli(seeded.parent, "deprecate", "cognee", "0.5.0", "0.4.0")
        assert (code, out["versions"]) == (0, ["0.5.0", "0.4.0"])
        assert {v: e["status"] for v, e in self._versions(seeded).items()} == {
            "0.6.0": "active", "0.5.0": "deprecated", "0.4.0": "deprecated", "0.1.0": "deprecated"}
        code, out = _cli(seeded.parent, "deprecate", "cognee", "0.6.0")
        assert (code, out["version"], out["versions"]) == (0, "0.6.0", ["0.6.0"]), "one version reads as before"

    def test_an_unknown_version_fails_before_any_is_marked(self, seeded):
        before = seeded.read_bytes()
        r = mod.cmd_deprecate(seeded, "cognee", ["0.5.0", "9.9.9", "8.8.8"])
        assert r == {"status": "error", "error": "Versions '9.9.9', '8.8.8' not found for 'cognee'"}
        assert seeded.read_bytes() == before, "nothing is written"
        code, out = _cli(seeded.parent, "deprecate", "cognee", "0.4.0", "9.9.9")
        assert (code, out["error"]) == (1, "Version '9.9.9' not found for 'cognee'")
        assert seeded.read_bytes() == before


class TestVersionSortKey:
    """Semver-descending ordering used by affected-versions."""

    def test_numeric_not_lexical(self):
        vs = ["0.9.0", "0.10.0", "0.1.0"]
        ordered = sorted(vs, key=mod._version_sort_key, reverse=True)
        assert ordered == ["0.10.0", "0.9.0", "0.1.0"]

    def test_release_outranks_prerelease(self):
        vs = ["1.0.0-rc1", "1.0.0"]
        ordered = sorted(vs, key=mod._version_sort_key, reverse=True)
        assert ordered == ["1.0.0", "1.0.0-rc1"]


class TestAffectedVersions:
    """Union of manifest version keys + on-disk version dirs, deduped + sorted."""

    def test_union_manifest_and_on_disk(self, tmp_path):
        manifest_path = tmp_path / ".export-manifest.json"
        # Manifest knows 2.0.0 and 2.1.0 for cocoindex.
        mod.cmd_set(manifest_path, "cocoindex", "2.0.0")
        mod.cmd_set(manifest_path, "cocoindex", "2.1.0")
        # On disk there is an extra orphaned version dir + the active symlink.
        skill_dir = tmp_path / "cocoindex"
        (skill_dir / "2.1.0").mkdir(parents=True)
        (skill_dir / "0.10.0").mkdir(parents=True)  # orphan, not in manifest
        (skill_dir / "0.9.0").mkdir(parents=True)
        try:
            (skill_dir / "active").symlink_to("2.1.0")
        except OSError:
            pass  # symlink unsupported; test still valid without it

        r = mod.cmd_affected_versions(manifest_path, tmp_path, "cocoindex")
        assert r["status"] == "ok"
        # Deduped union, semver-descending, `active` excluded.
        assert r["affected_versions"] == ["2.1.0", "2.0.0", "0.10.0", "0.9.0"]
        assert r["count"] == 4
        assert "active" not in r["affected_versions"]
        assert set(r["sources"]["manifest"]) == {"2.0.0", "2.1.0"}
        assert set(r["sources"]["on_disk"]) == {"2.1.0", "0.10.0", "0.9.0"}

    def test_on_disk_only_no_manifest_entry(self, tmp_path):
        manifest_path = tmp_path / ".export-manifest.json"
        skill_dir = tmp_path / "legacy-helper"
        (skill_dir / "1.0.0").mkdir(parents=True)
        r = mod.cmd_affected_versions(manifest_path, tmp_path, "legacy-helper")
        assert r["status"] == "ok"
        assert r["affected_versions"] == ["1.0.0"]

    def test_empty_when_nothing_found(self, tmp_path):
        manifest_path = tmp_path / ".export-manifest.json"
        r = mod.cmd_affected_versions(manifest_path, tmp_path, "ghost")
        assert r["status"] == "ok"
        assert r["affected_versions"] == []
        assert r["count"] == 0

    def test_cli_affected_versions(self, tmp_path):
        skill_dir = tmp_path / "cocoindex"
        (skill_dir / "2.0.0").mkdir(parents=True)
        (skill_dir / "2.1.0").mkdir(parents=True)
        script = Path(__file__).parents[2] / "skills" / "bmod-skf" / "scripts" / "skf-manifest-ops.py"
        proc = subprocess.run(
            [sys.executable, str(script), str(tmp_path), "affected-versions", "cocoindex"],
            capture_output=True, text=True,
        )
        assert proc.returncode == 0, proc.stderr
        out = json.loads(proc.stdout)
        assert out["affected_versions"] == ["2.1.0", "2.0.0"]
