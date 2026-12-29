"""Tests for campaign-state.py: every write to the campaign state, and the resume point.

The step files no longer re-type _campaign-state.yaml. These tests pin what
the helper promises them: each write validates the state before and after,
rotates .bak only from a primary that validates, stamps times from the clock
and writes atomically; each operation writes what its step used to write by
hand; and the resume point is computed, with the cases that once shipped
wrong (commit 50d0e3bf: an active Tier A skill resumes stage 4 with no +1),
the terminal cap at stage 10 and --from with [N]ext. A fixture interrupted
during the Tier B batch resumes at the batch stage, whose batch script picks
the interrupted skills up again, and completes them. archive moves a campaign
aside for an overwrite, and halt-payload hands the emitter a HARD HALT's
counts; a refused plan, pin or provenance write exits with its stage's code.
"""

from __future__ import annotations

import importlib.util
import io
import json
import pathlib
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import pytest
import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / "skills" / "skf-campaign" / "scripts"


def _load(name: str):
    path = SCRIPTS / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name.replace("-", "_") + "_helper_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mod = _load("campaign-state")
batch = _load("campaign-render-batch")

STAMP = "2026-10-01T12:00:00+00:00"
LATER = "2026-10-01T13:30:00+00:00"


def _skill(name: str, tier: str = "A", status: str = "pending", **fields) -> dict:
    skill = {
        "name": name, "status": status, "depends_on": [], "tier": tier, "pin": None,
        "brief_path": None, "skill_path": None, "quality_score": None, "workarounds_applied": [],
        "started_at": None, "completed_at": None, "commit_sha": None,
    }
    skill.update(fields)
    return skill


def _state(stage: int = 0, skills: list | None = None, order: list | None = None) -> dict:
    skills = skills if skills is not None else [_skill("core"), _skill("web", depends_on=["core"]),
                                                 _skill("util", tier="B")]
    return {
        "campaign": {
            "name": "demo",
            "started_at": "2026-10-01T10:00:00Z",
            "last_updated": "2026-10-01T10:00:00Z",
            "current_stage": stage,
            "quality_gate": {"hard": "zero-critical-high", "soft_target": 90, "soft_fallback": 80},
        },
        "skills": skills,
        "dependency_graph": {
            "execution_order": order if order is not None else [s["name"] for s in skills],
            "circular_deps_detected": False,
        },
    }


def _write(tmp_path: pathlib.Path, state: dict) -> pathlib.Path:
    path = tmp_path / "_campaign-state.yaml"
    path.write_bytes(yaml.safe_dump(state, sort_keys=False).encode("utf-8"))
    return path


def _read(path: pathlib.Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _bak(path: pathlib.Path) -> pathlib.Path:
    return path.with_name(path.name + ".bak")


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    """The clock the helper reads: STAMP, then LATER for every later call."""
    stamps = iter([STAMP])
    monkeypatch.setattr(mod, "now", lambda: next(stamps, LATER))


def _run(capsys, *argv: str) -> tuple[int, dict]:
    rc = mod.main(list(argv))
    captured = capsys.readouterr()
    text = captured.out if rc == 0 else captured.err
    return rc, json.loads(text) if text.strip() else {}


def _stdin(monkeypatch, text: str) -> None:
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(text.encode("utf-8")), encoding="utf-8"))


# --------------------------------------------------------------------------
# The write cycle: validate, stamp, validate, rotate, write
# --------------------------------------------------------------------------


class TestWriteCycle:
    def test_write_rotates_the_primary_it_read_into_bak(self, tmp_path, capsys):
        path = _write(tmp_path, _state())
        before = path.read_bytes()
        rc, out = _run(capsys, "set-stage", "--state-file", str(path), "--stage", "1")
        assert rc == 0
        assert _bak(path).read_bytes() == before
        assert out["backup_rotated"] is True
        assert _read(path)["campaign"]["current_stage"] == 1

    def test_last_updated_comes_from_the_clock(self, tmp_path, capsys):
        path = _write(tmp_path, _state())
        rc, out = _run(capsys, "set-stage", "--state-file", str(path), "--stage", "2")
        assert rc == 0
        assert out["last_updated"] == STAMP
        assert _read(path)["campaign"]["last_updated"] == STAMP

    def test_the_real_clock_is_utc_with_its_offset(self):
        real = _load("campaign-state").now()  # a fresh copy: the fixture patched this one
        parsed = datetime.fromisoformat(real)
        assert parsed.utcoffset() == timedelta(0)
        assert abs(datetime.now(timezone.utc) - parsed) < timedelta(minutes=5)

    def test_an_invalid_primary_is_never_rotated_into_bak(self, tmp_path, capsys):
        path = _write(tmp_path, _state())
        assert _run(capsys, "set-stage", "--state-file", str(path), "--stage", "1")[0] == 0
        good_bak = _bak(path).read_bytes()
        broken = _read(path)
        broken["campaign"]["current_stage"] = "one"
        path.write_bytes(yaml.safe_dump(broken).encode("utf-8"))
        corrupt = path.read_bytes()
        rc, err = _run(capsys, "set-stage", "--state-file", str(path), "--stage", "2")
        assert rc == 3
        assert err["code"] == "state-invalid"
        assert _bak(path).read_bytes() == good_bak
        assert path.read_bytes() == corrupt

    def test_a_change_that_breaks_the_schema_writes_nothing(self, tmp_path, capsys, monkeypatch):
        path = _write(tmp_path, _state(stage=6))
        before = path.read_bytes()
        _stdin(monkeypatch, 'SKF_VERIFY_STACK_RESULT_JSON: {"status":"success","exit_code":0,'
                            '"overall_verdict":"Verified","report_path":"r.md"}\n')
        rc, err = _run(capsys, "set-campaign", "--state-file", str(path), "--verification", "-", "--stage", "7")
        assert rc == 3
        assert err["code"] == "state-change-invalid"
        assert [e["field"] for e in err["errors"]] == ["campaign.verification.overall_verdict"]
        assert path.read_bytes() == before
        assert not _bak(path).exists()

    def test_missing_state_is_exit_3(self, tmp_path, capsys):
        rc, err = _run(capsys, "set-stage", "--state-file", str(tmp_path / "none.yaml"), "--stage", "1")
        assert rc == 3
        assert err["code"] == "state-missing"

    def test_malformed_yaml_is_exit_3(self, tmp_path, capsys):
        path = tmp_path / "_campaign-state.yaml"
        path.write_bytes(b"campaign: [unclosed\n")
        rc, err = _run(capsys, "set-stage", "--state-file", str(path), "--stage", "1")
        assert rc == 3
        assert err["code"] == "state-malformed"

    def test_no_temporary_file_is_left_behind(self, tmp_path, capsys):
        path = _write(tmp_path, _state())
        assert _run(capsys, "set-stage", "--state-file", str(path), "--stage", "1")[0] == 0
        assert sorted(p.name for p in tmp_path.iterdir()) == ["_campaign-state.yaml", "_campaign-state.yaml.bak"]

    def test_written_timestamps_stay_strings(self, tmp_path, capsys):
        path = _write(tmp_path, _state())
        assert _run(capsys, "set-skill", "--state-file", str(path), "--skill", "core", "--status", "active")[0] == 0
        text = path.read_text(encoding="utf-8")
        assert f"started_at: '{STAMP}'" in text
        assert isinstance(_read(path)["skills"][0]["started_at"], str)

    def test_set_stage_needs_a_stage(self, tmp_path, capsys):
        path = _write(tmp_path, _state())
        with pytest.raises(SystemExit) as exc:
            mod.main(["set-stage", "--state-file", str(path)])
        assert exc.value.code == 2

    @pytest.mark.parametrize("stage", ["-1", "11", "x"])
    def test_stage_out_of_range_is_a_usage_error(self, tmp_path, stage):
        path = _write(tmp_path, _state())
        with pytest.raises(SystemExit) as exc:
            mod.main(["set-stage", "--state-file", str(path), "--stage", stage])
        assert exc.value.code == 2


# --------------------------------------------------------------------------
# init (step-01)
# --------------------------------------------------------------------------


TARGETS = {
    "targets": [
        {"name": "core", "repo_url": "https://github.com/acme/core", "tier": "A", "pin": "1.0.0", "depends_on": []},
        {"name": "util", "repo_url": "https://github.com/acme/util", "tier": "B", "pin": None,
         "depends_on": ["core"], "language_hint": "python"},
    ],
    "errors": [],
    "filled_names": [],
    "dangling_depends_on": [],
    "tier_inversions": [],
}


def _init(capsys, path, targets_file, *extra):
    return _run(capsys, "init", "--state-file", str(path), "--targets-file", str(targets_file),
                "--name", "demo", "--hard", "zero-critical-high", "--soft-target", "90",
                "--soft-fallback", "80", *extra)


class TestInit:
    def test_creates_a_valid_state_from_the_parsed_targets(self, tmp_path, capsys):
        targets = tmp_path / "targets.json"
        targets.write_text(json.dumps(TARGETS), encoding="utf-8")
        path = tmp_path / "ws" / "_campaign-state.yaml"
        rc, out = _init(capsys, path, targets, "--architecture-doc-path", "docs/architecture.md")
        assert rc == 0
        state = _read(path)
        assert state["campaign"]["started_at"] == state["campaign"]["last_updated"] == STAMP
        assert state["campaign"]["current_stage"] == 0
        assert state["campaign"]["architecture_doc_path"] == "docs/architecture.md"
        assert "directive_path" not in state["campaign"]
        assert state["campaign"]["quality_gate"] == {"hard": "zero-critical-high", "soft_target": 90,
                                                     "soft_fallback": 80}
        assert [s["name"] for s in state["skills"]] == ["core", "util"]
        assert state["skills"][1] == _skill("util", tier="B", depends_on=["core"])
        assert "repo_url" not in json.dumps(state)
        assert mod.validation_errors(state) == []
        assert out["backup_rotated"] is False
        assert not _bak(path).exists()

    def test_reads_the_targets_on_stdin(self, tmp_path, capsys, monkeypatch):
        _stdin(monkeypatch, json.dumps(TARGETS))
        path = tmp_path / "_campaign-state.yaml"
        assert _init(capsys, path, "-")[0] == 0
        assert len(_read(path)["skills"]) == 2

    def test_a_brief_gate_wins_field_by_field(self, tmp_path, capsys):
        targets = tmp_path / "targets.json"
        targets.write_text(json.dumps(TARGETS), encoding="utf-8")
        brief = tmp_path / "campaign-brief.yaml"
        brief.write_text("quality_gate:\n  soft_target: 85\n", encoding="utf-8")
        path = tmp_path / "_campaign-state.yaml"
        rc, out = _init(capsys, path, targets, "--brief-file", str(brief))
        assert rc == 0
        assert out["quality_gate"] == {"hard": "zero-critical-high", "soft_target": 85, "soft_fallback": 80}

    def test_the_hard_gate_defaults_to_the_only_one(self, tmp_path, capsys):
        # #1142: customize.toml no longer ships quality_gate_hard, so step-01 passes no --hard.
        targets = tmp_path / "targets.json"
        targets.write_text(json.dumps(TARGETS), encoding="utf-8")
        path = tmp_path / "_campaign-state.yaml"
        rc, out = _run(capsys, "init", "--state-file", str(path), "--targets-file", str(targets), "--name", "demo",
                       "--soft-target", "90", "--soft-fallback", "80")
        assert rc == 0
        assert _read(path)["campaign"]["quality_gate"] == {"hard": "zero-critical-high", "soft_target": 90,
                                                           "soft_fallback": 80}
        assert out["gate_from_brief"] == {}

    def test_a_gate_the_gate_script_rejects_writes_nothing(self, tmp_path, capsys):
        targets = tmp_path / "targets.json"
        targets.write_text(json.dumps(TARGETS), encoding="utf-8")
        path = tmp_path / "_campaign-state.yaml"
        rc, err = _run(capsys, "init", "--state-file", str(path), "--targets-file", str(targets), "--name", "d",
                       "--hard", "zero-critical", "--soft-target", "90", "--soft-fallback", "95")
        assert rc == 2
        assert err["code"] == "INVALID_GATE"
        assert not path.exists()

    def test_targets_with_errors_write_nothing(self, tmp_path, capsys):
        targets = tmp_path / "targets.json"
        targets.write_text(json.dumps({**TARGETS, "errors": [{"line": 2, "message": "bad tier"}]}), encoding="utf-8")
        path = tmp_path / "_campaign-state.yaml"
        rc, err = _init(capsys, path, targets)
        assert rc == 2
        assert err["code"] == "targets-invalid"
        assert err["errors"] == [{"line": 2, "message": "bad tier"}]
        assert not path.exists()

    def test_no_targets_is_refused(self, tmp_path, capsys):
        targets = tmp_path / "targets.json"
        targets.write_text(json.dumps({"targets": [], "errors": []}), encoding="utf-8")
        rc, err = _init(capsys, tmp_path / "_campaign-state.yaml", targets)
        assert (rc, err["code"]) == (2, "no-targets")

    @pytest.mark.parametrize("existing", ["_campaign-state.yaml", "_campaign-state.yaml.bak"])
    def test_never_overwrites_a_state_or_backup(self, tmp_path, capsys, existing):
        targets = tmp_path / "targets.json"
        targets.write_text(json.dumps(TARGETS), encoding="utf-8")
        (tmp_path / existing).write_bytes(b"old: campaign\n")
        rc, err = _init(capsys, tmp_path / "_campaign-state.yaml", targets)
        assert (rc, err["code"]) == (2, "state-exists")
        assert (tmp_path / existing).read_bytes() == b"old: campaign\n"

    def test_unreadable_targets_file_is_exit_2(self, tmp_path, capsys):
        rc, err = _init(capsys, tmp_path / "_campaign-state.yaml", tmp_path / "missing.json")
        assert (rc, err["code"]) == (2, "input-unreadable")

    def test_reads_a_utf16_redirect(self, tmp_path, capsys):
        # Windows PowerShell's `>` writes UTF-16 with a byte-order mark.
        targets = tmp_path / "targets.json"
        targets.write_bytes(json.dumps(TARGETS).encode("utf-16"))
        assert _init(capsys, tmp_path / "_campaign-state.yaml", targets)[0] == 0

    def test_takes_the_manifest_scripts_real_output(self, tmp_path, capsys, monkeypatch):
        manifest = _load("campaign-parse-manifest")
        lines = "core,https://github.com/acme/core,A,1.0.0\nweb,acme/web,A,;core\nutil,acme/util,B,\n"
        _stdin(monkeypatch, lines)
        assert manifest.main(["-"]) == 0
        parsed = capsys.readouterr().out
        targets = tmp_path / "targets.json"
        targets.write_text(parsed, encoding="utf-8")
        assert _init(capsys, tmp_path / "_campaign-state.yaml", targets)[0] == 0
        skills = _read(tmp_path / "_campaign-state.yaml")["skills"]
        assert [(s["name"], s["tier"], s["pin"], s["depends_on"]) for s in skills] == [
            ("core", "A", "1.0.0", []), ("web", "A", None, ["core"]), ("util", "B", None, [])]


BRIEF_TEMPLATE = REPO_ROOT / "skills" / "skf-campaign" / "assets" / "campaign-brief-template.yaml"


class TestInitBrief:
    """init writes campaign-brief.yaml from the targets it puts in state, so Setup types no YAML."""

    def _manifest_targets(self, capsys, monkeypatch, tmp_path, lines: str) -> pathlib.Path:
        manifest = _load("campaign-parse-manifest")
        _stdin(monkeypatch, lines)
        assert manifest.main(["-"]) == 0
        targets = tmp_path / "targets.json"
        targets.write_text(capsys.readouterr().out, encoding="utf-8")
        return targets

    def test_written_brief_parses_back_to_the_same_targets(self, tmp_path, capsys, monkeypatch):
        # A Tier B pin "1.10" stays a string: YAML would read it back as the number 1.1.
        targets = self._manifest_targets(
            capsys, monkeypatch, tmp_path,
            "core,https://github.com/acme/core,A,1.2.0\nutil,git@github.com:acme/util.git,B,1.10;core\n")
        parsed = json.loads(targets.read_text(encoding="utf-8"))
        path = tmp_path / "ws" / "_campaign-state.yaml"
        brief = tmp_path / "ws" / "campaign-brief.yaml"
        rc, out = _init(capsys, path, targets, "--brief-out", str(brief), "--brief-template", str(BRIEF_TEMPLATE))
        assert rc == 0
        assert out["brief_file"] == brief.as_posix()
        assert "brief" in out["changed"]
        manifest = _load("campaign-parse-manifest")
        assert manifest.main(["--brief", str(brief)]) == 0
        reparsed = json.loads(capsys.readouterr().out)
        assert reparsed["targets"] == parsed["targets"]
        assert reparsed["errors"] == []
        assert reparsed["targets"][1]["pin"] == "1.10"
        assert "pin: '1.10'" in brief.read_text(encoding="utf-8")

    def test_brief_fields_follow_the_template(self, tmp_path, capsys):
        targets = tmp_path / "targets.json"
        targets.write_text(json.dumps(TARGETS), encoding="utf-8")
        brief = tmp_path / "campaign-brief.yaml"
        rc, out = _init(capsys, tmp_path / "_campaign-state.yaml", targets, "--brief-out", str(brief),
                        "--brief-template", str(BRIEF_TEMPLATE), "--architecture-doc-path", "docs/arch.md",
                        "--notes", "ship it, don't wait")
        assert rc == 0
        written = brief.read_text(encoding="utf-8")
        template = BRIEF_TEMPLATE.read_text(encoding="utf-8")
        header = [line for line in template.splitlines()[:2] if line.startswith("#")]
        assert header and written.splitlines()[:len(header) + 1] == [*header, ""]
        data = yaml.safe_load(written)
        assert list(data) == list(yaml.safe_load(template))
        assert data["campaign_name"] == "demo"
        assert data["created_at"] == STAMP == _read(tmp_path / "_campaign-state.yaml")["campaign"]["started_at"]
        # Every field a target's source gave it is kept, hints and repo_url included.
        assert data["targets"] == TARGETS["targets"]
        # #1142: no seeding brief set a gate value, so the brief holds none; the state keeps the whole gate.
        assert data["quality_gate"] == {}
        assert out["gate_from_brief"] == {}
        assert out["quality_gate"] == {"hard": "zero-critical-high", "soft_target": 90, "soft_fallback": 80}
        assert (data["architecture_doc_path"], data["notes"]) == ("docs/arch.md", "ship it, don't wait")

    def test_brief_takes_the_settled_gate_and_the_seed_briefs_notes(self, tmp_path, capsys):
        targets = tmp_path / "targets.json"
        targets.write_text(json.dumps(TARGETS), encoding="utf-8")
        seed = tmp_path / "seed-brief.yaml"
        seed.write_text("quality_gate:\n  soft_target: 85\nnotes: from the seed\n", encoding="utf-8")
        brief = tmp_path / "ws" / "campaign-brief.yaml"
        rc, out = _init(capsys, tmp_path / "ws" / "_campaign-state.yaml", targets, "--brief-file", str(seed),
                        "--brief-out", str(brief))
        assert rc == 0
        data = yaml.safe_load(brief.read_text(encoding="utf-8"))
        # #1142: the brief keeps the one value the seed set; the state holds the whole settled gate.
        assert data["quality_gate"] == {"soft_target": 85}
        assert out["gate_from_brief"] == {"soft_target": 85}
        assert _read(tmp_path / "ws" / "_campaign-state.yaml")["campaign"]["quality_gate"] == {
            "hard": "zero-critical-high", "soft_target": 85, "soft_fallback": 80}
        assert (data["notes"], data["architecture_doc_path"]) == ("from the seed", "")

    def test_a_brief_seeded_again_takes_the_new_customize_values(self, tmp_path, capsys):
        # #1142: a brief init wrote from the customize.toml values (90/80) used to freeze them, so a later
        # quality_gate_soft_target override did nothing when that brief seeded a campaign again.
        targets = tmp_path / "targets.json"
        targets.write_text(json.dumps(TARGETS), encoding="utf-8")
        first = tmp_path / "one" / "campaign-brief.yaml"
        assert _init(capsys, tmp_path / "one" / "_campaign-state.yaml", targets, "--brief-out", str(first))[0] == 0
        state = tmp_path / "two" / "_campaign-state.yaml"
        second = tmp_path / "two" / "campaign-brief.yaml"
        rc, out = _run(capsys, "init", "--state-file", str(state), "--targets-file", str(targets), "--name", "demo",
                       "--soft-target", "95", "--soft-fallback", "80", "--brief-file", str(first),
                       "--brief-out", str(second))
        assert rc == 0
        assert _read(state)["campaign"]["quality_gate"]["soft_target"] == 95
        assert yaml.safe_load(second.read_text(encoding="utf-8"))["quality_gate"] == {}
        assert out["gate_from_brief"] == {}

    def test_a_brief_that_sets_every_gate_value_keeps_them_all(self, tmp_path, capsys):
        # A brief an earlier version wrote holds all three values: each still comes from the brief.
        targets = tmp_path / "targets.json"
        targets.write_text(json.dumps(TARGETS), encoding="utf-8")
        seed = tmp_path / "seed-brief.yaml"
        seed.write_text("quality_gate:\n  hard: zero-critical-high\n  soft_target: 92\n  soft_fallback: 85\n",
                        encoding="utf-8")
        brief = tmp_path / "ws" / "campaign-brief.yaml"
        rc, out = _init(capsys, tmp_path / "ws" / "_campaign-state.yaml", targets, "--brief-file", str(seed),
                        "--brief-out", str(brief))
        assert rc == 0
        gate = {"hard": "zero-critical-high", "soft_target": 92, "soft_fallback": 85}
        assert yaml.safe_load(brief.read_text(encoding="utf-8"))["quality_gate"] == gate
        assert out["gate_from_brief"] == gate
        assert list(out["gate_from_brief"]) == ["hard", "soft_target", "soft_fallback"]
        assert out["quality_gate"] == gate

    def test_a_brief_hard_gate_other_than_the_only_one_writes_nothing(self, tmp_path, capsys):
        targets = tmp_path / "targets.json"
        targets.write_text(json.dumps(TARGETS), encoding="utf-8")
        seed = tmp_path / "seed-brief.yaml"
        seed.write_text("quality_gate:\n  hard: lenient\n", encoding="utf-8")
        ws = tmp_path / "ws"
        rc, err = _init(capsys, ws / "_campaign-state.yaml", targets, "--brief-file", str(seed),
                        "--brief-out", str(ws / "campaign-brief.yaml"))
        assert (rc, err["code"]) == (2, "INVALID_GATE")
        assert not ws.exists()

    def test_without_brief_out_no_brief_is_written(self, tmp_path, capsys):
        targets = tmp_path / "targets.json"
        targets.write_text(json.dumps(TARGETS), encoding="utf-8")
        rc, out = _init(capsys, tmp_path / "_campaign-state.yaml", targets)
        assert rc == 0
        assert out["brief_file"] is None
        assert sorted(p.name for p in tmp_path.iterdir()) == ["_campaign-state.yaml", "targets.json"]

    @pytest.mark.parametrize("extra", [["--notes", "x"], ["--brief-template", "t.yaml"]], ids=["notes", "template"])
    def test_brief_options_need_brief_out(self, tmp_path, capsys, extra):
        targets = tmp_path / "targets.json"
        targets.write_text(json.dumps(TARGETS), encoding="utf-8")
        rc, err = _init(capsys, tmp_path / "_campaign-state.yaml", targets, *extra)
        assert (rc, err["code"]) == (2, "input-invalid")
        assert not (tmp_path / "_campaign-state.yaml").exists()

    @pytest.mark.parametrize("content", [b"- a list\n", b"key: [unclosed\n"], ids=["not-a-mapping", "bad-yaml"])
    def test_a_template_it_cannot_use_writes_nothing(self, tmp_path, capsys, content):
        targets = tmp_path / "targets.json"
        targets.write_text(json.dumps(TARGETS), encoding="utf-8")
        template = tmp_path / "template.yaml"
        template.write_bytes(content)
        path = tmp_path / "ws" / "_campaign-state.yaml"
        rc, err = _init(capsys, path, targets, "--brief-out", str(tmp_path / "ws" / "campaign-brief.yaml"),
                        "--brief-template", str(template))
        assert (rc, err["code"]) == (2, "brief-template-invalid")
        assert not (tmp_path / "ws").exists()

    def test_a_missing_template_writes_nothing(self, tmp_path, capsys):
        targets = tmp_path / "targets.json"
        targets.write_text(json.dumps(TARGETS), encoding="utf-8")
        path = tmp_path / "_campaign-state.yaml"
        rc, err = _init(capsys, path, targets, "--brief-out", str(tmp_path / "campaign-brief.yaml"),
                        "--brief-template", str(tmp_path / "missing.yaml"))
        assert (rc, err["code"]) == (2, "input-unreadable")
        assert not path.exists()

    def test_a_custom_template_keeps_its_keys_and_header(self, tmp_path, capsys):
        targets = tmp_path / "targets.json"
        targets.write_text(json.dumps(TARGETS), encoding="utf-8")
        template = tmp_path / "template.yaml"
        template.write_bytes(b"# Team brief\n# keep me\nowner: platform\ntargets: []\n")
        brief = tmp_path / "campaign-brief.yaml"
        assert _init(capsys, tmp_path / "_campaign-state.yaml", targets, "--brief-out", str(brief),
                     "--brief-template", str(template))[0] == 0
        written = brief.read_text(encoding="utf-8")
        assert written.startswith("# Team brief\n# keep me\n\nowner: platform\ntargets:\n")
        assert list(yaml.safe_load(written)) == ["owner", "targets", "campaign_name", "created_at", "quality_gate",
                                                 "architecture_doc_path", "notes"]


# --------------------------------------------------------------------------
# Operations
# --------------------------------------------------------------------------


class TestSetSkill:
    def test_active_stamps_started_at_once(self, tmp_path, capsys):
        path = _write(tmp_path, _state())
        assert _run(capsys, "set-skill", "--state-file", str(path), "--skill", "core", "--status", "active")[0] == 0
        assert _read(path)["skills"][0]["started_at"] == STAMP
        # An interrupted skill activated again keeps the start of its run.
        assert _run(capsys, "set-skill", "--state-file", str(path), "--skill", "core", "--status", "active")[0] == 0
        assert _read(path)["skills"][0]["started_at"] == STAMP

    def test_completed_stamps_completed_at_and_records_the_result(self, tmp_path, capsys):
        path = _write(tmp_path, _state(skills=[_skill("core", status="active", started_at=STAMP)]))
        rc, _ = _run(capsys, "set-skill", "--state-file", str(path), "--skill", "core", "--status", "completed",
                     "--quality-score", "91.5", "--skill-path", "skills/core/1.0.0/core")
        assert rc == 0
        core = _read(path)["skills"][0]
        assert (core["status"], core["completed_at"], core["quality_score"], core["skill_path"]) == (
            "completed", STAMP, 91.5, "skills/core/1.0.0/core")
        assert core["started_at"] == STAMP

    def test_a_whole_score_is_written_as_an_integer(self, tmp_path, capsys):
        path = _write(tmp_path, _state())
        assert _run(capsys, "set-skill", "--state-file", str(path), "--skill", "core", "--status", "failed",
                    "--quality-score", "72")[0] == 0
        core = _read(path)["skills"][0]
        assert core["quality_score"] == 72 and isinstance(core["quality_score"], int)
        assert core["completed_at"] is None

    def test_pending_resets_a_skill_for_a_rerun(self, tmp_path, capsys):
        done = _skill("core", status="completed", started_at=STAMP, completed_at=STAMP, quality_score=95)
        path = _write(tmp_path, _state(skills=[done]))
        assert _run(capsys, "set-skill", "--state-file", str(path), "--skill", "core", "--status", "pending")[0] == 0
        core = _read(path)["skills"][0]
        assert (core["status"], core["started_at"], core["completed_at"]) == ("pending", None, None)

    def test_several_skills_at_once(self, tmp_path, capsys):
        path = _write(tmp_path, _state())
        assert _run(capsys, "set-skill", "--state-file", str(path), "--skill", "core", "--skill", "web",
                    "--status", "skipped")[0] == 0
        assert [s["status"] for s in _read(path)["skills"]] == ["skipped", "skipped", "pending"]

    def test_brief_path_alone(self, tmp_path, capsys):
        path = _write(tmp_path, _state())
        assert _run(capsys, "set-skill", "--state-file", str(path), "--skill", "core",
                    "--brief-path", "forge-data/core/skill-brief.yaml")[0] == 0
        core = _read(path)["skills"][0]
        assert (core["status"], core["brief_path"]) == ("pending", "forge-data/core/skill-brief.yaml")

    def test_unknown_skill_writes_nothing(self, tmp_path, capsys):
        path = _write(tmp_path, _state())
        before = path.read_bytes()
        rc, err = _run(capsys, "set-skill", "--state-file", str(path), "--skill", "ghost", "--status", "active")
        assert (rc, err["code"]) == (2, "unknown-skill")
        assert path.read_bytes() == before and not _bak(path).exists()


class TestSetSkillExport:
    """step-10 records each skf-export-skill outcome, so the report and the envelope read it from state."""

    def _done(self, tmp_path):
        skills = [_skill("core", status="completed", started_at=STAMP, completed_at=STAMP, quality_score=95),
                  _skill("util", tier="B", status="completed", started_at=STAMP, completed_at=STAMP)]
        return _write(tmp_path, _state(stage=8, skills=skills))

    def test_exported(self, tmp_path, capsys):
        path = self._done(tmp_path)
        rc, out = _run(capsys, "set-skill", "--state-file", str(path), "--skill", "core", "--export", "exported")
        assert rc == 0
        assert out["changed"] == ["core.export=exported"]
        state = _read(path)
        assert state["skills"][0]["export"] == {"status": "exported", "halt_reason": None, "exit_code": 0}
        assert state["skills"][0]["status"] == "completed"
        assert "export" not in state["skills"][1]
        assert mod.validation_errors(state) == []

    def test_failed_keeps_the_halt_reason_and_exit_code(self, tmp_path, capsys):
        path = self._done(tmp_path)
        assert _run(capsys, "set-skill", "--state-file", str(path), "--skill", "util", "--export", "failed",
                    "--export-halt-reason", "resolution-failure", "--export-exit-code", "3")[0] == 0
        assert _read(path)["skills"][1]["export"] == {
            "status": "failed", "halt_reason": "resolution-failure", "exit_code": 3}

    def test_failed_without_an_envelope_keeps_the_exit_code(self, tmp_path, capsys):
        path = self._done(tmp_path)
        assert _run(capsys, "set-skill", "--state-file", str(path), "--skill", "util", "--export", "failed",
                    "--export-exit-code", "1")[0] == 0
        assert _read(path)["skills"][1]["export"] == {"status": "failed", "halt_reason": None, "exit_code": 1}

    def test_failed_with_no_result_line_records_no_code(self, tmp_path, capsys):
        """step-10: an export that printed no SKF_EXPORT_RESULT_JSON line has no result to read, so it is
        recorded failed with the halt reason `no-result` and no exit code."""
        path = self._done(tmp_path)
        rc, out = _run(capsys, "set-skill", "--state-file", str(path), "--skill", "core", "--export", "failed",
                       "--export-halt-reason", "no-result")
        assert rc == 0 and out["changed"] == ["core.export=failed"]
        state = _read(path)
        assert state["skills"][0]["export"] == {"status": "failed", "halt_reason": "no-result", "exit_code": None}
        assert state["skills"][0]["status"] == "completed"
        assert mod.validation_errors(state) == []
        step = (REPO_ROOT / "skills" / "skf-campaign" / "references" / "step-10-export.md").read_text(encoding="utf-8")
        assert "--skill '{name}' --export failed --export-halt-reason <reason>` (no exit code), `no-result` for no line" in step
        assert "`result-unreadable` for a line that does not parse or has no `exit_code`" in step

    @pytest.mark.parametrize(
        "extra",
        [
            ["--export-halt-reason", "write-failed"],
            ["--export-exit-code", "4"],
            ["--export", "exported", "--export-exit-code", "0"],
            ["--export", "exported", "--export-halt-reason", "write-failed"],
        ],
        ids=["reason-alone", "code-alone", "exported-with-code", "exported-with-reason"],
    )
    def test_export_details_go_with_a_failed_export(self, tmp_path, capsys, extra):
        path = self._done(tmp_path)
        before = path.read_bytes()
        rc, err = _run(capsys, "set-skill", "--state-file", str(path), "--skill", "core", *extra)
        assert (rc, err["code"]) == (2, "input-invalid")
        assert path.read_bytes() == before and not _bak(path).exists()

    def test_export_status_is_closed(self, tmp_path):
        path = self._done(tmp_path)
        with pytest.raises(SystemExit) as exc:
            mod.main(["set-skill", "--state-file", str(path), "--skill", "core", "--export", "skipped"])
        assert exc.value.code == 2

    def test_a_reset_for_a_rerun_clears_the_export(self, tmp_path, capsys):
        path = self._done(tmp_path)
        assert _run(capsys, "set-skill", "--state-file", str(path), "--skill", "core", "--export", "exported")[0] == 0
        assert _run(capsys, "set-skill", "--state-file", str(path), "--skill", "core", "--status", "pending")[0] == 0
        assert "export" not in _read(path)["skills"][0]

    def test_schema_refuses_a_malformed_record(self):
        state = _state(skills=[_skill("core", status="completed", export={"status": "done"})])
        assert [e["field"] for e in mod.validation_errors(state)] == ["skills[0].export.status"]
        state["skills"][0]["export"] = {"status": "failed", "halt_reason": None, "exit_code": 3, "extra": 1}
        assert mod.validation_errors(state)
        state["skills"][0]["export"] = None
        assert mod.validation_errors(state) == []


class TestApplyPlan:
    def test_writes_the_order_campaign_deps_computes(self, tmp_path, capsys):
        skills = [_skill("web", depends_on=["core"]), _skill("util", tier="B"), _skill("core")]
        path = _write(tmp_path, _state(skills=skills, order=[]))
        rc, out = _run(capsys, "apply-plan", "--state-file", str(path), "--stage", "1")
        assert rc == 0
        state = _read(path)
        assert state["dependency_graph"] == {"execution_order": ["core", "web", "util"],
                                             "circular_deps_detected": False}
        assert state["campaign"]["current_stage"] == 1
        assert out["execution_order"] == ["core", "web", "util"]

    @pytest.mark.parametrize(
        "skills",
        [
            [_skill("a", depends_on=["b"]), _skill("b", depends_on=["a"])],
            [_skill("a", depends_on=["nope"])],
            [_skill("a", depends_on=["b"]), _skill("b", tier="B")],
        ],
        ids=["cycle", "dangling", "tier-inversion"],
    )
    def test_a_plan_the_stages_cannot_follow_writes_nothing(self, tmp_path, capsys, skills):
        path = _write(tmp_path, _state(skills=skills, order=[]))
        before = path.read_bytes()
        rc, err = _run(capsys, "apply-plan", "--state-file", str(path), "--stage", "1")
        assert (rc, err["code"]) == (4, "plan-unorderable")
        assert err["errors"]
        assert path.read_bytes() == before


class TestApplyPinsAndProvenance:
    def test_resolved_and_retagged_pins_are_written(self, tmp_path, capsys):
        """A Tier B pin becomes the tag it resolved to (Quick Skill reads `<repo_url>@<tag>`); a Tier A pin stays
        an X.Y.Z version, brief-skill's target_version, and its tag goes to resolved_ref for provenance."""
        skills = [_skill("core", pin="2.0.0"), _skill("web"), _skill("util", tier="B", pin="main"),
                  _skill("lib", tier="B")]
        path = _write(tmp_path, _state(skills=skills))
        results = tmp_path / "_pin-results.json"
        results.write_text(json.dumps({"results": [
            {"name": "core", "status": "valid", "pin": "2.0.0", "resolved_ref": "v2.0.0", "version": "2.0.0"},
            {"name": "web", "status": "resolved", "pin": None, "resolved_ref": "v3.1.0", "version": "3.1.0"},
            {"name": "util", "status": "valid", "pin": "main", "resolved_ref": "main", "version": None},
            {"name": "lib", "status": "resolved", "pin": None, "resolved_ref": "v5.0.0", "version": "5.0.0"},
        ]}), encoding="utf-8")
        rc, out = _run(capsys, "apply-pins", "--state-file", str(path), "--results-file", str(results), "--stage", "2")
        assert rc == 0
        state = _read(path)
        assert [s["pin"] for s in state["skills"]] == ["2.0.0", "3.1.0", "main", "v5.0.0"]
        assert [s.get("resolved_ref") for s in state["skills"]] == ["v2.0.0", "v3.1.0", None, None]
        assert "resolved_ref" not in state["skills"][2] and "resolved_ref" not in state["skills"][3]
        assert out["changed"] == ["core.resolved_ref=v2.0.0", "web.pin=3.1.0", "web.resolved_ref=v3.1.0",
                                  "lib.pin=v5.0.0", "campaign.current_stage=2"]
        assert state["campaign"]["current_stage"] == 2
        assert mod.validation_errors(state) == []

    def test_a_tier_a_pin_never_becomes_a_tag_that_names_no_version(self, tmp_path, capsys):
        """Review finding S6: a changesets repo tags `<name>@X.Y.Z`. The operator's pin stays and the tag goes to
        resolved_ref. Round 1 K3 of #1346: with no pin, the version campaign-validate-pins.py reads from a tag named
        after the repository (`ai@4.0.0`, `crate-v0.5.1`) fills it, as `v2.0.3` does; a tag it reads none from
        (`V2.0.3`) leaves the pin empty, and the output names that tag for step-03 to log."""
        skills = [_skill("mitt", pin="3.0.1"), _skill("ai"), _skill("crate"), _skill("upper")]
        path = _write(tmp_path, _state(skills=skills))
        results = tmp_path / "_pin-results.json"
        results.write_text(json.dumps({"results": [
            {"name": "mitt", "status": "valid", "pin": "3.0.1", "resolved_ref": "mitt@3.0.1", "ref_type": "tag",
             "version": "3.0.1"},
            {"name": "ai", "status": "resolved", "pin": None, "resolved_ref": "ai@4.0.0", "ref_type": "tag",
             "version": "4.0.0"},
            {"name": "crate", "status": "resolved", "pin": None, "resolved_ref": "crate-v0.5.1", "ref_type": "tag",
             "version": "0.5.1"},
            {"name": "upper", "status": "resolved", "pin": None, "resolved_ref": "V2.0.3", "ref_type": "tag",
             "version": None},
        ]}), encoding="utf-8")
        rc, out = _run(capsys, "apply-pins", "--state-file", str(path), "--results-file", str(results), "--stage", "2")
        assert rc == 0
        state = _read(path)
        assert [(s["pin"], s.get("resolved_ref")) for s in state["skills"]] == [
            ("3.0.1", "mitt@3.0.1"), ("4.0.0", "ai@4.0.0"), ("0.5.1", "crate-v0.5.1"), (None, None)]
        assert out["changed"] == ["mitt.resolved_ref=mitt@3.0.1", "ai.pin=4.0.0", "ai.resolved_ref=ai@4.0.0",
                                  "crate.pin=0.5.1", "crate.resolved_ref=crate-v0.5.1", "campaign.current_stage=2"]
        assert out["unversioned"] == [{"name": "upper", "tag": "V2.0.3"}]

    def test_running_the_pin_stage_again_changes_nothing(self, tmp_path, capsys):
        """A resume runs stage 2 again: the pin it wrote validates to the same tag, and a stale resolved_ref of a
        Tier A skill left with no pin is removed."""
        skills = [_skill("core", pin="2.0.0", resolved_ref="v2.0.0"), _skill("ai", resolved_ref="ai@4.0.0")]
        path = _write(tmp_path, _state(skills=skills))
        results = tmp_path / "_pin-results.json"
        results.write_text(json.dumps({"results": [
            {"name": "core", "status": "valid", "pin": "2.0.0", "resolved_ref": "v2.0.0", "version": "2.0.0"},
            {"name": "ai", "status": "resolved", "pin": None, "resolved_ref": "ai@4.0.0", "version": None},
        ]}), encoding="utf-8")
        rc, out = _run(capsys, "apply-pins", "--state-file", str(path), "--results-file", str(results))
        assert rc == 0
        assert out["changed"] == ["ai.resolved_ref=removed"]
        assert [(s["pin"], s.get("resolved_ref")) for s in _read(path)["skills"]] == [("2.0.0", "v2.0.0"),
                                                                                    (None, None)]

    def test_a_corrected_pin_drops_the_tag_the_old_one_resolved_to(self, tmp_path, capsys):
        path = _write(tmp_path, _state(skills=[_skill("core", pin="2.0.0", resolved_ref="v2.0.0")]))
        rc, out = _run(capsys, "set-skill", "--state-file", str(path), "--skill", "core", "--pin", "2.1.0")
        assert rc == 0
        assert out["changed"] == ["core.pin=2.1.0", "core.resolved_ref=removed"]
        skill = _read(path)["skills"][0]
        assert (skill["pin"], "resolved_ref" in skill) == ("2.1.0", False)

    def test_an_invalid_pin_writes_nothing(self, tmp_path, capsys):
        path = _write(tmp_path, _state())
        results = tmp_path / "_pin-results.json"
        results.write_text(json.dumps({"results": [{"name": "core", "status": "invalid", "suggestions": []}]}),
                           encoding="utf-8")
        before = path.read_bytes()
        rc, err = _run(capsys, "apply-pins", "--state-file", str(path), "--results-file", str(results))
        assert (rc, err["code"]) == (5, "invalid-pin")
        assert path.read_bytes() == before

    def test_commit_shas_are_written(self, tmp_path, capsys):
        path = _write(tmp_path, _state(stage=2))
        results = tmp_path / "_provenance-results.json"
        results.write_text(json.dumps({"results": [
            {"name": n, "status": "accessible", "commit_sha": f"{n}-sha"} for n in ("core", "web", "util")
        ], "all_accessible": True}), encoding="utf-8")
        rc, _ = _run(capsys, "apply-provenance", "--state-file", str(path), "--results-file", str(results),
                     "--stage", "3")
        assert rc == 0
        state = _read(path)
        assert [s["commit_sha"] for s in state["skills"]] == ["core-sha", "web-sha", "util-sha"]
        assert state["campaign"]["current_stage"] == 3

    def test_an_inaccessible_repo_writes_nothing(self, tmp_path, capsys):
        path = _write(tmp_path, _state(stage=2))
        results = tmp_path / "_provenance-results.json"
        results.write_text(json.dumps({"results": [
            {"name": "core", "status": "inaccessible", "commit_sha": None, "error": "gh: Not Found (HTTP 404)"}]}),
            encoding="utf-8")
        rc, err = _run(capsys, "apply-provenance", "--state-file", str(path), "--results-file", str(results))
        assert (rc, err["code"]) == (6, "inaccessible-repo")
        assert _read(path)["skills"][0]["commit_sha"] is None

    def test_results_without_a_list_are_exit_2(self, tmp_path, capsys):
        path = _write(tmp_path, _state())
        results = tmp_path / "r.json"
        results.write_text('{"error": "gh missing"}', encoding="utf-8")
        rc, err = _run(capsys, "apply-pins", "--state-file", str(path), "--results-file", str(results))
        assert (rc, err["code"]) == (2, "input-unreadable")


class TestAppendWorkarounds:
    def test_appends_each_entry_once(self, tmp_path, capsys):
        path = _write(tmp_path, _state(skills=[_skill("core", workarounds_applied=["[doc-rot] a: rename"])]))
        rc, out = _run(capsys, "append-workarounds", "--state-file", str(path), "--skill", "core",
                       "--entry", "[doc-rot] a: rename", "--entry", "[doc-rot] b: removal")
        assert rc == 0
        assert out["added"] == ["[doc-rot] b: removal"]
        assert _read(path)["skills"][0]["workarounds_applied"] == ["[doc-rot] a: rename", "[doc-rot] b: removal"]


def _correction(affected: str, category: str, **fields) -> dict:
    """A record as create-skill's doc-rot step writes it to doc-rot-corrections.json."""
    return {"source": "changelog.md", "pattern": category, "candidate_category": category,
            "context_line": f"- {category}: {affected}", "affected": affected, **fields}


class TestAppendDocRotFile:
    """#1141: campaign records the corrections create-skill kept from the file it wrote, not from context."""

    def _append(self, capsys, path, source):
        return _run(capsys, "append-workarounds", "--state-file", str(path), "--skill", "core",
                    "--doc-rot-file", str(source))

    def test_one_entry_per_kept_correction_each_once(self, tmp_path, capsys):
        path = _write(tmp_path, _state(skills=[_skill("core", workarounds_applied=["[doc-rot] a: Rename"])]))
        source = tmp_path / "doc-rot-corrections.json"
        source.write_text(json.dumps([_correction("a", "Rename"), _correction("b", "Removal"),
                                      _correction("b", "Removal", source="releases.md")]), encoding="utf-8")
        rc, out = self._append(capsys, path, source)
        assert rc == 0
        assert out["added"] == ["[doc-rot] b: Removal"]
        assert _read(path)["skills"][0]["workarounds_applied"] == ["[doc-rot] a: Rename", "[doc-rot] b: Removal"]

    def test_a_resumed_skill_records_nothing_twice(self, tmp_path, capsys):
        path = _write(tmp_path, _state(skills=[_skill("core")]))
        source = tmp_path / "doc-rot-corrections.json"
        source.write_text(json.dumps([_correction("Client.close_all", "Removal")]), encoding="utf-8")
        assert self._append(capsys, path, source)[1]["added"] == ["[doc-rot] Client.close_all: Removal"]
        assert self._append(capsys, path, source)[1]["added"] == []
        assert _read(path)["skills"][0]["workarounds_applied"] == ["[doc-rot] Client.close_all: Removal"]

    @pytest.mark.parametrize("content", [None, "[]"], ids=["no-file", "empty-array"])
    def test_nothing_kept_records_nothing(self, tmp_path, capsys, content):
        path = _write(tmp_path, _state(skills=[_skill("core")]))
        source = tmp_path / "doc-rot-corrections.json"
        if content is not None:
            source.write_text(content, encoding="utf-8")
        rc, out = self._append(capsys, path, source)
        assert (rc, out["added"]) == (0, [])
        assert _read(path)["skills"][0]["workarounds_applied"] == []

    def test_a_control_character_in_a_value_reads_as_itself(self, tmp_path, capsys):
        """The record is written through a heredoc that escapes only `"` and `\\`: a tab a context_line keeps from
        the upstream line, which strict JSON refuses, still records the correction (#1141)."""
        path = _write(tmp_path, _state(skills=[_skill("core")]))
        source = tmp_path / "doc-rot-corrections.json"
        source.write_text('[{"source": "s", "pattern": "p", "candidate_category": "Removal", '
                          '"context_line": "foo()\t// deprecated", "affected": "foo"}]', encoding="utf-8")
        rc, out = self._append(capsys, path, source)
        assert (rc, out["added"]) == (0, ["[doc-rot] foo: Removal"])

    @pytest.mark.parametrize(
        "content, code",
        [("{}", "input-unreadable"),
         ("not json", "input-unreadable"),
         ("", "input-unreadable"),
         ('[{"candidate_category": "Removal"}]', "input-invalid"),
         ('[{"affected": "a", "candidate_category": "  "}]', "input-invalid"),
         ('[{"affected": 3, "candidate_category": "Removal"}]', "input-invalid"),
         ('[{"affected": "a", "candidate_category": "Rename"}, "b"]', "input-invalid")],
        ids=["object", "not-json", "empty", "no-affected", "blank-category", "number", "not-an-object"],
    )
    def test_a_file_it_cannot_read_writes_nothing(self, tmp_path, capsys, content, code):
        path = _write(tmp_path, _state(skills=[_skill("core")]))
        before = path.read_bytes()
        source = tmp_path / "doc-rot-corrections.json"
        source.write_text(content, encoding="utf-8")
        rc, err = self._append(capsys, path, source)
        assert (rc, err["code"]) == (2, code)
        assert path.read_bytes() == before
        assert not _bak(path).exists()

    def test_entries_and_a_file_do_not_combine(self, capsys):
        with pytest.raises(SystemExit) as exc:
            mod.main(["append-workarounds", "--state-file", "s", "--skill", "core", "--entry", "x",
                      "--doc-rot-file", "f.json"])
        assert exc.value.code == 2
        assert "argument --doc-rot-file: not allowed with argument --entry" in capsys.readouterr().err

    def test_one_source_is_required(self, capsys):
        with pytest.raises(SystemExit) as exc:
            mod.main(["append-workarounds", "--state-file", "s", "--skill", "core"])
        assert exc.value.code == 2
        assert "one of the arguments --entry --doc-rot-file is required" in capsys.readouterr().err


class TestSetCampaign:
    def test_records_the_capstone_from_its_envelope(self, tmp_path, capsys, monkeypatch):
        path = _write(tmp_path, _state(stage=5))
        _stdin(monkeypatch, 'SKF_STACK_RESULT_JSON: {"status":"success","skill_package":"skills/demo-stack",'
                            '"quality_score":88,"exit_code":0,"halt_reason":null}\n')
        rc, out = _run(capsys, "set-campaign", "--state-file", str(path), "--capstone", "-", "--stage", "6")
        assert rc == 0
        state = _read(path)
        assert state["campaign"]["capstone"] == {"skill_path": "skills/demo-stack", "quality_score": 88,
                                                 "verified": None, "completed_at": STAMP}
        assert state["campaign"]["current_stage"] == 6
        assert out["recorded"] == ["capstone"]

    def test_an_error_envelope_records_null(self, tmp_path, capsys, monkeypatch):
        path = _write(tmp_path, _state(stage=5))
        _stdin(monkeypatch, 'SKF_STACK_RESULT_JSON: {"status":"error","halt_reason":"no-skills","exit_code":5}\n')
        rc, out = _run(capsys, "set-campaign", "--state-file", str(path), "--capstone", "-", "--stage", "6")
        assert rc == 0
        assert _read(path)["campaign"]["capstone"] is None
        assert out["not_recorded"] == [{"field": "capstone", "status": "error", "halt_reason": "no-skills",
                                        "exit_code": 5}]

    @pytest.mark.parametrize("verdict, verified", [("FEASIBLE", True), ("NOT_FEASIBLE", False)])
    def test_verification_sets_the_capstone_verified(self, tmp_path, capsys, verdict, verified):
        state = _state(stage=6)
        state["campaign"]["capstone"] = {"skill_path": "s", "quality_score": 80, "verified": None,
                                         "completed_at": STAMP}
        path = _write(tmp_path, state)
        envelope = tmp_path / "vs.txt"
        envelope.write_text("SKF_VERIFY_STACK_RESULT_JSON: " + json.dumps({
            "status": "success", "report_path": "fr-demo-20261001-120000.md", "report_latest_path": "fr-latest.md",
            "overall_verdict": verdict, "coverage_percentage": 87.5, "recommendation_count": 2,
            "exit_code": 0, "halt_reason": None, "run_id": "20261001-120000", "result_path": None,
        }) + "\n", encoding="utf-8")
        rc, _ = _run(capsys, "set-campaign", "--state-file", str(path), "--verification", str(envelope),
                     "--stage", "7")
        assert rc == 0
        campaign = _read(path)["campaign"]
        assert campaign["verification"] == {"report_path": "fr-demo-20261001-120000.md",
                                            "overall_verdict": verdict, "coverage_percentage": 87.5,
                                            "recommendation_count": 2}
        assert campaign["capstone"]["verified"] is verified

    def test_refinement_and_architecture_doc(self, tmp_path, capsys, monkeypatch):
        path = _write(tmp_path, _state(stage=7))
        _stdin(monkeypatch, json.dumps({"status": "success", "refined_path": "docs/refined.md", "gap_count": 1,
                                        "issue_count": 0, "improvement_count": 3, "exit_code": 0}))
        rc, _ = _run(capsys, "set-campaign", "--state-file", str(path), "--architecture-doc-path",
                     "docs/architecture.md", "--refinement", "-", "--stage", "8")
        assert rc == 0
        campaign = _read(path)["campaign"]
        assert campaign["architecture_doc_path"] == "docs/architecture.md"
        assert campaign["refinement"] == {"refined_path": "docs/refined.md", "gap_count": 1, "issue_count": 0,
                                          "improvement_count": 3}

    def test_no_capstone_records_null(self, tmp_path, capsys):
        state = _state(stage=5)
        state["campaign"]["capstone"] = {"skill_path": "old"}
        path = _write(tmp_path, state)
        assert _run(capsys, "set-campaign", "--state-file", str(path), "--no-capstone", "--stage", "6")[0] == 0
        assert _read(path)["campaign"]["capstone"] is None

    def test_a_line_with_no_envelope_is_exit_2(self, tmp_path, capsys, monkeypatch):
        path = _write(tmp_path, _state(stage=5))
        _stdin(monkeypatch, "\n")
        rc, err = _run(capsys, "set-campaign", "--state-file", str(path), "--capstone", "-")
        assert (rc, err["code"]) == (2, "input-unreadable")

    # #890: a sub-skill that printed no result line has no result to read, so steps 07 to 09 record the
    # stage failed with the halt reason `no-result`, apart from a stage skipped on purpose (--no-<field>).
    RECORDED_SUMMARIES = {
        "capstone": {"skill_path": "skills/demo-stack", "quality_score": 88, "verified": True,
                     "completed_at": STAMP},
        "verification": {"report_path": "fr-demo.md", "overall_verdict": "FEASIBLE", "coverage_percentage": 90.0,
                         "recommendation_count": 1},
        "refinement": {"refined_path": "docs/refined.md", "gap_count": 1, "issue_count": 0, "improvement_count": 2},
    }

    def _summarised(self, tmp_path: pathlib.Path, stage: int) -> pathlib.Path:
        state = _state(stage=stage)
        state["campaign"].update(json.loads(json.dumps(self.RECORDED_SUMMARIES)))
        return _write(tmp_path, state)

    @pytest.mark.parametrize("field, stage", [("capstone", 6), ("verification", 7), ("refinement", 8)])
    def test_no_result_records_null_with_its_reason(self, tmp_path, capsys, field, stage):
        path = self._summarised(tmp_path, stage - 1)
        rc, out = _run(capsys, "set-campaign", "--state-file", str(path), "--no-result", field, "--stage", str(stage))
        assert rc == 0
        assert out["recorded"] == []
        assert out["not_recorded"] == [{"field": field, "status": None, "halt_reason": "no-result", "exit_code": None}]
        state = _read(path)
        expected = {**self.RECORDED_SUMMARIES, field: None}
        if field == "verification":
            expected["capstone"] = {**self.RECORDED_SUMMARIES["capstone"], "verified": None}
        assert {key: state["campaign"][key] for key in self.RECORDED_SUMMARIES} == expected
        assert state["campaign"]["current_stage"] == stage
        assert mod.validation_errors(state) == []

    def test_no_result_verification_resets_the_capstone_verified(self, tmp_path, capsys):
        path = self._summarised(tmp_path, 6)
        rc, out = _run(capsys, "set-campaign", "--state-file", str(path), "--no-result", "verification",
                       "--stage", "7")
        assert rc == 0
        assert out["changed"] == ["campaign.verification", "campaign.capstone.verified", "campaign.current_stage=7"]
        capstone = _read(path)["campaign"]["capstone"]
        assert capstone == {**self.RECORDED_SUMMARIES["capstone"], "verified": None}

    SS_LINE = ('SKF_STACK_RESULT_JSON: {"status":"success","skill_package":"skills/demo-stack","quality_score":88,'
               '"exit_code":0}\n')
    VS_LINE = 'SKF_VERIFY_STACK_RESULT_JSON: {"status":"success","overall_verdict":"FEASIBLE","exit_code":0}\n'
    RA_LINE = 'SKF_REFINE_ARCHITECTURE_RESULT_JSON: {"status":"success","refined_path":"docs/refined.md","exit_code":0}\n'

    @pytest.mark.parametrize(
        "field, flag, line",
        [("capstone", ["--no-capstone"], SS_LINE), ("capstone", ["--capstone", "-"], SS_LINE),
         ("verification", ["--no-verification"], VS_LINE), ("verification", ["--verification", "-"], VS_LINE),
         ("refinement", ["--no-refinement"], RA_LINE), ("refinement", ["--refinement", "-"], RA_LINE)],
        ids=["no-capstone", "capstone-envelope", "no-verification", "verification-envelope", "no-refinement",
             "refinement-envelope"],
    )
    def test_no_result_and_the_field_flag_do_not_combine(self, tmp_path, capsys, monkeypatch, field, flag, line):
        path = _write(tmp_path, _state(stage=5))
        before = path.read_bytes()
        _stdin(monkeypatch, line)
        rc, err = _run(capsys, "set-campaign", "--state-file", str(path), *flag, "--no-result", field,
                       "--stage", "6")
        assert (rc, err["code"]) == (2, "input-invalid")
        assert path.read_bytes() == before and not _bak(path).exists()
        assert sys.stdin.read() == line

    def test_an_envelope_and_another_fields_no_result_go_together(self, tmp_path, capsys, monkeypatch):
        path = self._summarised(tmp_path, 5)
        _stdin(monkeypatch, self.SS_LINE)
        rc, out = _run(capsys, "set-campaign", "--state-file", str(path), "--capstone", "-",
                       "--no-result", "verification", "--stage", "6")
        assert rc == 0
        assert out["recorded"] == ["capstone"]
        assert out["not_recorded"] == [
            {"field": "verification", "status": None, "halt_reason": "no-result", "exit_code": None}]
        campaign = _read(path)["campaign"]
        assert campaign["capstone"] == {"skill_path": "skills/demo-stack", "quality_score": 88, "verified": None,
                                        "completed_at": STAMP}
        assert campaign["verification"] is None
        assert campaign["refinement"] == self.RECORDED_SUMMARIES["refinement"]

    def test_no_result_field_is_closed(self, tmp_path):
        path = _write(tmp_path, _state(stage=5))
        with pytest.raises(SystemExit) as exc:
            mod.main(["set-campaign", "--state-file", str(path), "--no-result", "skills"])
        assert exc.value.code == 2

    def test_a_skip_and_a_no_result_keep_their_rows(self, tmp_path, capsys):
        path = self._summarised(tmp_path, 7)
        rc, out = _run(capsys, "set-campaign", "--state-file", str(path), "--no-verification",
                       "--no-result", "refinement", "--stage", "8")
        assert rc == 0
        assert out["not_recorded"] == [
            {"field": "verification", "status": None, "halt_reason": None, "exit_code": None},
            {"field": "refinement", "status": None, "halt_reason": "no-result", "exit_code": None},
        ]
        campaign = _read(path)["campaign"]
        assert campaign["verification"] is None and campaign["refinement"] is None

    # #905: a line set-campaign cannot read (it does not parse, is not a JSON object, or has no `status` or
    # `exit_code`) is recorded failed with `result-unreadable`, so the stage goes on instead of exiting 2.
    PREFIXES = {"capstone": "SKF_STACK_RESULT_JSON: ", "verification": "SKF_VERIFY_STACK_RESULT_JSON: ",
                "refinement": "SKF_REFINE_ARCHITECTURE_RESULT_JSON: "}
    UNREADABLE = {
        "truncated": '{"status":"success","exit_code":0,"report_pa',
        "array": '["status","success"]',
        "no-status": '{"exit_code":0,"halt_reason":null}',
        "no-exit-code": '{"status":"success","halt_reason":null}',
        "bool-exit-code": '{"status":"success","exit_code":true}',
        "string-exit-code": '{"status":"success","exit_code":"0"}',
        # json.loads raises ValueError past 4,300 digits and RecursionError on deep nesting: neither is a
        # JSONDecodeError, and both exited 1 with a traceback before.
        "huge-int": '{"status":"success","exit_code":' + "1" * 4301 + "}",
        "deep-nesting": "[" * 100_000 + "]" * 100_000,
    }

    @pytest.mark.parametrize("line", list(UNREADABLE))
    @pytest.mark.parametrize("field, stage", [("capstone", 6), ("verification", 7), ("refinement", 8)])
    def test_an_unparseable_line_records_null_with_result_unreadable(self, tmp_path, capsys, monkeypatch,
                                                                      field, stage, line):
        path = self._summarised(tmp_path, stage - 1)
        _stdin(monkeypatch, self.PREFIXES[field] + self.UNREADABLE[line] + "\n")
        rc, out = _run(capsys, "set-campaign", "--state-file", str(path), f"--{field}", "-", "--stage", str(stage))
        assert rc == 0
        assert out["recorded"] == []
        assert out["not_recorded"] == [
            {"field": field, "status": None, "halt_reason": "result-unreadable", "exit_code": None}]
        state = _read(path)
        expected = {**self.RECORDED_SUMMARIES, field: None}
        if field == "verification":
            expected["capstone"] = {**self.RECORDED_SUMMARIES["capstone"], "verified": None}
        assert {key: state["campaign"][key] for key in self.RECORDED_SUMMARIES} == expected
        assert state["campaign"]["stage_outcomes"] == {
            field: {"outcome": "failed", "halt_reason": "result-unreadable", "exit_code": None}}
        assert state["campaign"]["current_stage"] == stage
        assert mod.validation_errors(state) == []

    @pytest.mark.parametrize("case", ["empty", "missing-file", "not-utf-8"])
    def test_input_it_cannot_read_is_still_exit_2(self, tmp_path, capsys, monkeypatch, case):
        path = _write(tmp_path, _state(stage=6))
        before = path.read_bytes()
        source = tmp_path / "vs.txt"
        if case == "empty":
            source.write_bytes(b"SKF_VERIFY_STACK_RESULT_JSON: \n")
        elif case == "not-utf-8":
            source.write_bytes(b'SKF_VERIFY_STACK_RESULT_JSON: {"status":"\x80"}\n')
        rc, err = _run(capsys, "set-campaign", "--state-file", str(path), "--verification", str(source),
                       "--stage", "7")
        assert (rc, err["code"]) == (2, "input-unreadable")
        assert path.read_bytes() == before and not _bak(path).exists()

    # #906: every branch saves the stage outcome beside the summary, so a skipped, a failed and a missing
    # stage no longer all read as null.
    SUCCESS_LINES = {
        "capstone": {"status": "success", "skill_package": "skills/demo-stack", "quality_score": 88,
                     "exit_code": 0, "halt_reason": None},
        "verification": {"status": "success", "report_path": "fr-demo.md", "overall_verdict": "FEASIBLE",
                         "coverage_percentage": 90.0, "recommendation_count": 1, "exit_code": 0, "halt_reason": None},
        "refinement": {"status": "success", "refined_path": "docs/refined.md", "gap_count": 1, "issue_count": 0,
                       "improvement_count": 2, "exit_code": 0, "halt_reason": None},
    }
    EXPECTED_SUMMARIES = {
        "capstone": {"skill_path": "skills/demo-stack", "quality_score": 88, "verified": None,
                     "completed_at": STAMP},
        "verification": RECORDED_SUMMARIES["verification"],
        "refinement": RECORDED_SUMMARIES["refinement"],
    }

    @pytest.mark.parametrize("case, outcome, value", [
        ("success", {"outcome": "completed", "halt_reason": None, "exit_code": 0}, "summary"),
        ("error", {"outcome": "failed", "halt_reason": "resolution-failure", "exit_code": 3}, None),
        ("skip", {"outcome": "skipped", "halt_reason": None, "exit_code": None}, None),
        ("no-result", {"outcome": "failed", "halt_reason": "no-result", "exit_code": None}, None),
    ])
    @pytest.mark.parametrize("field, stage", [("capstone", 6), ("verification", 7), ("refinement", 8)])
    def test_set_campaign_saves_each_stage_outcome(self, tmp_path, capsys, monkeypatch, field, stage, case,
                                                   outcome, value):
        path = _write(tmp_path, _state(stage=stage - 1))
        if case == "success":
            _stdin(monkeypatch, self.PREFIXES[field] + json.dumps(self.SUCCESS_LINES[field]) + "\n")
            flags = [f"--{field}", "-"]
        elif case == "error":
            _stdin(monkeypatch, self.PREFIXES[field] + json.dumps(
                {"status": "error", "exit_code": 3, "halt_reason": "resolution-failure"}) + "\n")
            flags = [f"--{field}", "-"]
        elif case == "skip":
            flags = [f"--no-{field}"]
        else:
            flags = ["--no-result", field]
        rc, out = _run(capsys, "set-campaign", "--state-file", str(path), *flags, "--stage", str(stage))
        assert rc == 0
        campaign = _read(path)["campaign"]
        assert campaign[field] == (self.EXPECTED_SUMMARIES[field] if value == "summary" else None)
        assert campaign["stage_outcomes"] == {field: outcome}
        assert out["recorded"] == ([field] if value == "summary" else [])
        assert "campaign.stage_outcomes" not in out["changed"]
        assert mod.validation_errors(_read(path)) == []

    @pytest.mark.parametrize("field, stage", [("capstone", 6), ("verification", 7), ("refinement", 8)])
    def test_a_halt_reason_that_is_not_a_string_is_saved_as_null(self, tmp_path, capsys, monkeypatch, field,
                                                                 stage):
        path = _write(tmp_path, _state(stage=stage - 1))
        _stdin(monkeypatch, self.PREFIXES[field] + '{"status":"error","exit_code":3,"halt_reason":5}' + "\n")
        rc, _out = _run(capsys, "set-campaign", "--state-file", str(path), f"--{field}", "-", "--stage", str(stage))
        assert rc == 0
        assert _read(path)["campaign"]["stage_outcomes"][field] == {
            "outcome": "failed", "halt_reason": None, "exit_code": 3}
        assert mod.validation_errors(_read(path)) == []

    def test_another_stages_outcome_is_kept(self, tmp_path, capsys, monkeypatch):
        path = _write(tmp_path, _state(stage=5))
        _stdin(monkeypatch, self.SS_LINE)
        assert _run(capsys, "set-campaign", "--state-file", str(path), "--capstone", "-", "--stage", "6")[0] == 0
        assert _run(capsys, "set-campaign", "--state-file", str(path), "--no-verification", "--stage", "7")[0] == 0
        assert _read(path)["campaign"]["stage_outcomes"] == {
            "capstone": {"outcome": "completed", "halt_reason": None, "exit_code": 0},
            "verification": {"outcome": "skipped", "halt_reason": None, "exit_code": None},
        }


class TestRecoverAndLog:
    def test_recover_copies_a_valid_backup_over_a_corrupt_primary(self, tmp_path, capsys):
        path = _write(tmp_path, _state())
        assert _run(capsys, "set-stage", "--state-file", str(path), "--stage", "1")[0] == 0
        good = _bak(path).read_bytes()
        path.write_bytes(b"campaign: [half a wri")
        rc, out = _run(capsys, "recover", "--state-file", str(path))
        assert rc == 0
        assert out["recovered"] is True and out["current_stage"] == 0
        assert path.read_bytes() == good

    def test_recover_restores_a_missing_primary(self, tmp_path, capsys):
        path = _write(tmp_path, _state())
        assert _run(capsys, "set-stage", "--state-file", str(path), "--stage", "1")[0] == 0
        path.unlink()
        assert _run(capsys, "recover", "--state-file", str(path))[0] == 0
        assert mod.validation_errors(_read(path)) == []

    @pytest.mark.parametrize("backup", [None, b"campaign: {}\n"], ids=["missing", "invalid"])
    def test_recover_without_a_valid_backup_is_exit_9(self, tmp_path, capsys, backup):
        path = tmp_path / "_campaign-state.yaml"
        path.write_bytes(b"broken: [")
        if backup is not None:
            _bak(path).write_bytes(backup)
        rc, err = _run(capsys, "recover", "--state-file", str(path))
        assert (rc, err["code"]) == (9, "corrupt-state")
        assert path.read_bytes() == b"broken: ["

    def test_log_appends_one_typed_timestamped_line(self, tmp_path, capsys):
        log = tmp_path / "_campaign-decision-log.md"
        assert _run(capsys, "log", "--log-file", str(log), "--type", "auto", "--text",
                    "headless: auto-proceed past plan-confirmation gate")[0] == 0
        assert _run(capsys, "log", "--log-file", str(log), "--type", "event", "--text", "core failed:\n  FAIL")[0] == 0
        assert log.read_text(encoding="utf-8").splitlines() == [
            f"- {STAMP} (auto) headless: auto-proceed past plan-confirmation gate",
            f"- {LATER} (event) core failed: FAIL",
        ]

    def test_log_once_skips_an_entry_the_log_holds(self, tmp_path, capsys):
        log = tmp_path / "_campaign-decision-log.md"
        notice = "Directive: Skip List names `ghost`, which is no skill in this campaign"
        rc, first = _run(capsys, "log", "--log-file", str(log), "--type", "event", "--once", "--text", notice)
        assert (rc, first["skipped"]) == (0, False)
        before = log.read_bytes()
        for text in (notice, notice.replace(" names ", "   names\n  ")):
            rc, again = _run(capsys, "log", "--log-file", str(log), "--type", "event", "--once", "--text", text)
            assert (rc, again["skipped"], again["entry"]) == (0, True, first["entry"])
            assert log.read_bytes() == before

    def test_log_once_appends_another_text_or_type(self, tmp_path, capsys):
        log = tmp_path / "_campaign-decision-log.md"
        assert _run(capsys, "log", "--log-file", str(log), "--type", "event", "--once", "--text", "Directive: a")[0] == 0
        for kind, text in (("event", "Directive: b"), ("auto", "Directive: a")):
            rc, out = _run(capsys, "log", "--log-file", str(log), "--type", kind, "--once", "--text", text)
            assert (rc, out["skipped"]) == (0, False)
        assert log.read_text(encoding="utf-8").splitlines() == [
            f"- {STAMP} (event) Directive: a", f"- {LATER} (event) Directive: b", f"- {LATER} (auto) Directive: a"]

    def test_log_once_reads_the_whole_log(self, tmp_path, capsys):
        log = tmp_path / "_campaign-decision-log.md"
        log.write_bytes(b"- 2026-09-01T00:00:00+00:00 (event) Directive: a\r\n- 2026-09-01T00:00:01+00:00 (auto) b\r\n")
        rc, out = _run(capsys, "log", "--log-file", str(log), "--type", "event", "--once", "--text", "Directive:  a")
        assert (rc, out["skipped"], out["entry"]) == (0, True, "- 2026-09-01T00:00:00+00:00 (event) Directive: a")

    def test_log_once_counts_only_this_campaigns_lines(self, tmp_path, capsys):
        """#1141: an overwrite archives the state but leaves the log, so an earlier campaign's line never counts."""
        _write(tmp_path, _state())  # started_at 2026-10-01T10:00:00Z
        log = tmp_path / "_campaign-decision-log.md"
        log.write_bytes(b"- 2026-09-30T23:59:59+00:00 (event) Directive: a\n")
        rc, out = _run(capsys, "log", "--log-file", str(log), "--type", "event", "--once", "--text", "Directive: a")
        assert (rc, out["skipped"]) == (0, False)
        rc, again = _run(capsys, "log", "--log-file", str(log), "--type", "event", "--once", "--text", "Directive: a")
        assert (rc, again["skipped"], again["entry"]) == (0, True, out["entry"])
        assert log.read_text(encoding="utf-8").splitlines() == [
            "- 2026-09-30T23:59:59+00:00 (event) Directive: a", f"- {STAMP} (event) Directive: a"]

    def test_a_campaign_seeded_again_logs_its_notice(self, tmp_path, capsys, monkeypatch):
        """step-01 §0 archives, §2 inits a new campaign beside the same log: its first notice is logged again."""
        stamps = iter(["2026-10-01T10:00:00+00:00", "2026-10-01T10:05:00+00:00", "2026-10-02T09:00:00+00:00",
                       "2026-10-02T09:00:01+00:00"])
        monkeypatch.setattr(mod, "now", lambda: next(stamps, "2026-10-02T09:30:00+00:00"))
        state, brief = tmp_path / "_campaign-state.yaml", tmp_path / "campaign-brief.yaml"
        log, targets = tmp_path / "_campaign-decision-log.md", tmp_path / "targets.json"
        targets.write_text(json.dumps(TARGETS), encoding="utf-8")
        init = ("init", "--state-file", str(state), "--targets-file", str(targets), "--name", "demo",
                "--soft-target", "90", "--soft-fallback", "80", "--brief-out", str(brief))
        notice = ("log", "--log-file", str(log), "--type", "event", "--once", "--text", "Directive: a")
        assert _run(capsys, *init)[0] == 0
        assert _run(capsys, *notice)[1]["skipped"] is False
        assert _run(capsys, "archive", "--state-file", str(state), "--brief-file", str(brief))[0] == 0
        assert _run(capsys, *init)[0] == 0
        assert _run(capsys, *notice)[1]["skipped"] is False
        assert _run(capsys, *notice)[1]["skipped"] is True
        assert log.read_text(encoding="utf-8").splitlines() == [
            "- 2026-10-01T10:05:00+00:00 (event) Directive: a", "- 2026-10-02T09:30:00+00:00 (event) Directive: a"]

    def test_log_once_on_a_missing_log_appends(self, tmp_path, capsys):
        log = tmp_path / "campaign" / "_campaign-decision-log.md"
        rc, out = _run(capsys, "log", "--log-file", str(log), "--type", "event", "--once", "--text", "Directive: a")
        assert (rc, out["skipped"]) == (0, False)
        assert log.read_text(encoding="utf-8").splitlines() == [f"- {STAMP} (event) Directive: a"]

    def test_log_without_once_always_appends(self, tmp_path, capsys):
        log = tmp_path / "_campaign-decision-log.md"
        for _ in range(2):
            rc, out = _run(capsys, "log", "--log-file", str(log), "--type", "event", "--text", "core failed")
            assert (rc, out["skipped"]) == (0, False)
        assert len(log.read_text(encoding="utf-8").splitlines()) == 2

    def test_log_type_is_closed(self, tmp_path):
        with pytest.raises(SystemExit) as exc:
            mod.main(["log", "--log-file", str(tmp_path / "l.md"), "--type", "note", "--text", "x"])
        assert exc.value.code == 2


# --------------------------------------------------------------------------
# Archive (overwrite) and the HARD HALT payload
# --------------------------------------------------------------------------


def _brief(tmp_path: pathlib.Path) -> pathlib.Path:
    brief = tmp_path / "campaign-brief.yaml"
    brief.write_bytes(b"campaign_name: demo\ntargets: []\n")
    return brief


class TestArchive:
    def test_moves_the_state_its_backup_and_the_brief(self, tmp_path, capsys):
        path = _write(tmp_path, _state())
        assert _run(capsys, "set-stage", "--state-file", str(path), "--stage", "1")[0] == 0
        brief = _brief(tmp_path)
        rc, out = _run(capsys, "archive", "--state-file", str(path), "--brief-file", str(brief))
        assert rc == 0
        # The set-stage write took STAMP; the archive takes LATER, with no colon.
        folder = tmp_path / "archive" / "demo-2026-10-01T133000Z"
        assert pathlib.Path(out["archive_dir"]).as_posix() == folder.as_posix()
        assert sorted(p.name for p in folder.iterdir()) == [
            "_campaign-state.yaml", "_campaign-state.yaml.bak", "campaign-brief.yaml"]
        assert len(out["moved"]) == 3
        assert not path.exists() and not _bak(path).exists() and not brief.exists()

    def test_init_can_start_again_after_an_archive(self, tmp_path, capsys):
        path = _write(tmp_path, _state())
        assert _run(capsys, "set-stage", "--state-file", str(path), "--stage", "1")[0] == 0
        assert _run(capsys, "archive", "--state-file", str(path), "--brief-file", str(_brief(tmp_path)))[0] == 0
        targets = tmp_path / "targets.json"
        targets.write_text(json.dumps(TARGETS), encoding="utf-8")
        assert _init(capsys, path, targets)[0] == 0

    def test_a_corrupt_primary_takes_its_name_from_the_backup(self, tmp_path, capsys):
        path = tmp_path / "_campaign-state.yaml"
        path.write_bytes(b"campaign: [half a wri")
        state = _state()
        state["campaign"]["name"] = "Web Stack: 2026"
        _bak(path).write_bytes(yaml.safe_dump(state).encode("utf-8"))
        rc, out = _run(capsys, "archive", "--state-file", str(path), "--brief-file", str(tmp_path / "none.yaml"))
        assert rc == 0
        assert pathlib.Path(out["archive_dir"]).name == "Web-Stack-2026-2026-10-01T120000Z"
        assert len(out["moved"]) == 2

    def test_an_existing_folder_is_refused(self, tmp_path, capsys):
        path = _write(tmp_path, _state())
        (tmp_path / "archive" / "demo-2026-10-01T120000Z").mkdir(parents=True)
        rc, err = _run(capsys, "archive", "--state-file", str(path), "--brief-file", str(_brief(tmp_path)))
        assert (rc, err["code"]) == (2, "archive-exists")
        assert path.is_file()

    def test_nothing_to_archive_is_exit_2(self, tmp_path, capsys):
        rc, err = _run(capsys, "archive", "--state-file", str(tmp_path / "_campaign-state.yaml"),
                       "--brief-file", str(tmp_path / "campaign-brief.yaml"))
        assert (rc, err["code"]) == (2, "nothing-to-archive")


EMITTER = REPO_ROOT / "skills" / "bmod-skf" / "scripts" / "skf-emit-result-envelope.py"
ENVELOPE_SCHEMA = REPO_ROOT / "skills" / "bmod-skf" / "scripts" / "schemas" / "skf-campaign-result-envelope.v1.json"


class TestHaltPayload:
    def test_counts_the_state_and_reads_the_message_on_stdin(self, tmp_path, capsys, monkeypatch):
        skills = [_skill("core", status="completed"), _skill("web", status="failed"),
                  _skill("util", tier="B", status="completed")]
        path = _write(tmp_path, _state(stage=4, skills=skills))
        _stdin(monkeypatch, "Skill 'web' has no brief target:\n  `$HOME` stays literal\n")
        rc, out = _run(capsys, "halt-payload", "--state-file", str(path), "--phase", "skill-loop",
                       "--halt-reason", "missing-brief")
        assert rc == 0
        assert out == {
            "phase": "skill-loop",
            "reason": "Skill 'web' has no brief target: `$HOME` stays literal",
            "halt_reason": "missing-brief",
            "skills_completed": 2,
            "skills_failed": 1,
            "decision_log": (tmp_path / "_campaign-decision-log.md").as_posix(),
        }

    def test_before_setup_counts_zero_and_has_no_decision_log(self, tmp_path, capsys, monkeypatch):
        _stdin(monkeypatch, "A campaign needs at least one target.")
        rc, out = _run(capsys, "halt-payload", "--state-file", str(tmp_path / "ws" / "_campaign-state.yaml"),
                       "--phase", "setup", "--halt-reason", "invalid-input")
        assert rc == 0
        assert (out["skills_completed"], out["skills_failed"], out["decision_log"]) == (0, 0, None)

    def test_an_empty_message_is_refused(self, tmp_path, capsys, monkeypatch):
        _stdin(monkeypatch, "  \n")
        rc, err = _run(capsys, "halt-payload", "--state-file", str(tmp_path / "s.yaml"), "--phase", "setup",
                       "--halt-reason", "invalid-input")
        assert (rc, err["code"]) == (2, "input-unreadable")

    def test_the_emitter_builds_the_error_line_from_it(self, tmp_path, capsys, monkeypatch):
        path = _write(tmp_path, _state(stage=1, skills=[_skill("core", status="completed")]))
        _stdin(monkeypatch, "Invalid pin for core: 9.9.9")
        rc, payload = _run(capsys, "halt-payload", "--state-file", str(path), "--phase", "pins",
                           "--halt-reason", "invalid-pin")
        assert rc == 0
        proc = subprocess.run(
            [sys.executable, str(EMITTER), "emit-halt", "--workflow", "skf-campaign", "--target", "stdout"],
            input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8", timeout=60)
        assert proc.returncode == 0, proc.stderr
        line = proc.stdout.strip().splitlines()[-1]
        assert line.startswith("SKF_CAMPAIGN_RESULT_JSON: ")
        envelope = json.loads(line.split(": ", 1)[1])
        assert (envelope["status"], envelope["exit_code"], envelope["phase"]) == ("error", 5, "pins")
        assert envelope["error"] == {"code": "invalid-pin", "message": "Invalid pin for core: 9.9.9"}
        assert envelope["skills_completed"] == 1


def test_refusal_exit_codes_are_the_campaigns():
    codes = json.loads(ENVELOPE_SCHEMA.read_text(encoding="utf-8"))["$defs"]["skf-envelope"]["const"]["exit_codes"]
    assert (mod.EXIT_INPUT, mod.EXIT_STATE, mod.EXIT_NO_BACKUP) == (
        codes["invalid-input"], codes["invalid-state"], codes["corrupt-state"])
    assert (mod.EXIT_CIRCULAR, mod.EXIT_PIN, mod.EXIT_REPO) == (
        codes["circular-deps"], codes["invalid-pin"], codes["inaccessible-repo"])


# --------------------------------------------------------------------------
# The resume point
# --------------------------------------------------------------------------


def _resume(state: dict, **kwargs) -> dict:
    return mod.resume_point(state, **kwargs)


class TestResumePoint:
    def test_active_tier_a_skill_resumes_the_skill_loop_with_no_plus_one(self):
        # 50d0e3bf: current_stage 3 + 1 would also be 4, so put the loop's last
        # write at 4 as well; an active Tier A skill still goes back to stage 4.
        for stage in (3, 4):
            state = _state(stage=stage, skills=[_skill("core", status="completed"), _skill("web", status="active"),
                                                _skill("util", tier="B")])
            point = _resume(state)
            assert (point["stage"], point["step_file"], point["reason"], point["skill"]) == (
                4, "step-05-skill-loop.md", "active-skill", "web")

    def test_active_tier_b_skill_resumes_the_batch(self):
        state = _state(stage=4, skills=[_skill("core", status="completed"), _skill("util", tier="B", status="active")])
        point = _resume(state)
        assert (point["stage"], point["step_file"], point["reason"]) == (5, "step-06-batch.md", "active-skill")

    def test_an_active_tier_a_skill_comes_before_an_active_tier_b_one(self):
        state = _state(stage=4, skills=[_skill("util", tier="B", status="active"), _skill("core", status="active")])
        assert _resume(state)["stage"] == 4

    @pytest.mark.parametrize("stage", range(0, 10))
    def test_no_active_skill_resumes_the_next_stage(self, stage):
        point = _resume(_state(stage=stage))
        assert (point["stage"], point["step_file"], point["reason"]) == (
            stage + 1, mod.STEP_FILES[stage + 1], "next-stage")

    def test_terminal_cap_reruns_stage_10_never_11(self):
        state = _state(stage=10, skills=[_skill("core", status="completed"), _skill("web", status="pending")])
        point = _resume(state)
        assert (point["stage"], point["step_file"], point["reason"], point["complete"]) == (
            10, "step-11-maintenance.md", "terminal-cap", False)

    def test_finished_campaign_is_complete(self):
        state = _state(stage=10, skills=[_skill("core", status="completed"), _skill("web", status="failed"),
                                         _skill("util", tier="B", status="skipped")])
        point = _resume(state)
        assert point["complete"] is True and point["stage"] is None and point["reason"] == "complete"

    def test_from_an_open_skill_resumes_its_tier_stage(self):
        state = _state(stage=6, skills=[_skill("core", status="completed"), _skill("util", tier="B")])
        point = _resume(state, from_skill="util")
        assert (point["stage"], point["reason"], point["skill"], point["needs_choice"]) == (
            5, "from-skill", "util", False)

    def test_from_a_finished_skill_needs_the_operators_choice(self):
        state = _state(stage=10, skills=[_skill("core", status="completed"), _skill("web")])
        point = _resume(state, from_skill="core")
        assert point["needs_choice"] is True and point["stage"] is None
        assert point["from_status"] == "completed"

    def test_from_next_takes_the_next_open_skill_in_execution_order(self):
        skills = [_skill("core", status="completed"), _skill("web", status="completed"),
                  _skill("util", tier="B", status="pending")]
        state = _state(stage=4, skills=skills, order=["core", "web", "util"])
        point = _resume(state, from_skill="core", take_next=True)
        assert (point["stage"], point["step_file"], point["reason"], point["skill"]) == (
            5, "step-06-batch.md", "from-next", "util")

    def test_from_next_with_nothing_after_is_complete(self):
        skills = [_skill("core", status="completed"), _skill("web", status="failed")]
        point = _resume(_state(stage=10, skills=skills), from_skill="core", take_next=True)
        assert point["complete"] is True and point["reason"] == "nothing-after-from"

    def test_from_warns_about_another_active_skill(self):
        state = _state(stage=4, skills=[_skill("core", status="active"), _skill("web")])
        assert _resume(state, from_skill="web")["active_other"] == "core"

    def test_cli_unknown_from_skill_is_exit_2(self, tmp_path, capsys):
        path = _write(tmp_path, _state())
        rc, err = _run(capsys, "resume", "--state-file", str(path), "--from", "ghost")
        assert (rc, err["code"]) == (2, "unknown-skill")
        assert "core, web, util" in err["error"]

    def test_cli_next_needs_from(self, tmp_path, capsys):
        path = _write(tmp_path, _state())
        rc, err = _run(capsys, "resume", "--state-file", str(path), "--next")
        assert (rc, err["code"]) == (2, "input-invalid")

    def test_cli_resume_is_read_only(self, tmp_path, capsys):
        path = _write(tmp_path, _state(stage=3))
        before = path.read_bytes()
        rc, out = _run(capsys, "resume", "--state-file", str(path))
        assert rc == 0 and out["step_file"] == "step-05-skill-loop.md"
        assert path.read_bytes() == before and not _bak(path).exists()

    def test_step_files_match_the_stages_table(self):
        skill_md = (REPO_ROOT / "skills" / "skf-campaign" / "SKILL.md").read_text(encoding="utf-8")
        for stage, name in mod.STEP_FILES.items():
            assert f"| {stage} |" in skill_md and f"references/{name}" in skill_md
            assert (REPO_ROOT / "skills" / "skf-campaign" / "references" / name).is_file()


# --------------------------------------------------------------------------
# A campaign interrupted during the Tier B batch resumes and completes it
# --------------------------------------------------------------------------


BRIEF = {"targets": [
    {"name": "core", "repo_url": "https://github.com/acme/core"},
    {"name": "util", "repo_url": "https://github.com/acme/util"},
    {"name": "cli", "repo_url": "https://github.com/acme/cli"},
]}


def test_interrupted_tier_b_batch_resumes_and_completes(tmp_path, capsys):
    skills = [_skill("core", status="completed", quality_score=93),
              _skill("util", tier="B", pin="v1.4.0"), _skill("cli", tier="B", pin="main")]
    path = _write(tmp_path, _state(stage=4, skills=skills, order=["core", "util", "cli"]))
    (tmp_path / "campaign-brief.yaml").write_text(yaml.safe_dump(BRIEF), encoding="utf-8")

    # step-06 renders the batch and marks its start; then the session dies
    # while quick-skill runs, before any result is recorded.
    lines, summary = batch.build_batch(_read(path), BRIEF)
    batch_map = tmp_path / "_batch-map.json"
    batch_map.write_text(json.dumps(batch.build_map(lines, summary, "_batch-input.txt")), encoding="utf-8")
    assert _run(capsys, "apply-batch", "--state-file", str(path), "--map-file", str(batch_map), "--start")[0] == 0
    interrupted = _read(path)
    assert [s["status"] for s in interrupted["skills"]] == ["completed", "active", "active"]
    assert interrupted["campaign"]["current_stage"] == 4

    # Resume goes back to the batch stage, with no +1 and no status reset.
    point = _resume(interrupted)
    assert (point["stage"], point["step_file"], point["reason"]) == (5, "step-06-batch.md", "active-skill")

    # The batch script selects the interrupted active skills again.
    lines, summary = batch.build_batch(interrupted, BRIEF)
    assert summary["skills"] == ["util", "cli"]
    assert lines == ["https://github.com/acme/util@v1.4.0", "https://github.com/acme/cli/tree/main"]
    batch_map.write_text(json.dumps(batch.build_map(lines, summary, "_batch-input.txt")), encoding="utf-8")

    # The rerun batch finishes; its results are joined and recorded with the stage.
    qs_summary = {"results": [
        {"batch": 1, "target": lines[0], "status": "success", "skill_package": "skills/util", "quality_score": 84},
        {"batch": 2, "target": lines[1], "status": "error", "error_code": "extraction-failed", "exit_code": 4},
    ]}
    joined = batch.join_results(json.loads(batch_map.read_text(encoding="utf-8")), qs_summary)
    results = tmp_path / "_batch-results.json"
    results.write_text(json.dumps(joined), encoding="utf-8")
    rc, out = _run(capsys, "apply-batch", "--state-file", str(path), "--map-file", str(batch_map),
                   "--results-file", str(results), "--stage", "5")
    assert rc == 0
    assert out["completed"] == ["util"]
    assert out["failed"] == [{"skill": "cli", "error_code": "extraction-failed"}]
    done = _read(path)
    util = done["skills"][1]
    assert (util["status"], util["quality_score"], util["skill_path"]) == ("completed", 84, "skills/util")
    assert util["started_at"] == STAMP and util["completed_at"] == LATER
    assert done["skills"][2]["status"] == "failed"
    assert done["campaign"]["current_stage"] == 5

    # The next resume continues past the batch.
    assert _resume(done)["stage"] == 6


class TestApplyBatchModes:
    def test_start_marks_skip_list_skills_skipped(self, tmp_path, capsys):
        skills = [_skill("util", tier="B"), _skill("cli", tier="B")]
        path = _write(tmp_path, _state(stage=4, skills=skills))
        batch_map = tmp_path / "_batch-map.json"
        batch_map.write_text(json.dumps({"batch_file": "b", "lines": [
            {"batch": 1, "skill": "util", "target": "https://github.com/acme/util", "line": "x"}],
            "skipped_by_directive": [{"name": "cli", "reason": "mid-rewrite"}]}), encoding="utf-8")
        rc, out = _run(capsys, "apply-batch", "--state-file", str(path), "--map-file", str(batch_map), "--start")
        assert rc == 0
        assert out["skipped"] == [{"name": "cli", "reason": "mid-rewrite"}]
        assert [s["status"] for s in _read(path)["skills"]] == ["active", "skipped"]

    def test_empty_batch_completes_the_stage(self, tmp_path, capsys):
        path = _write(tmp_path, _state(stage=4, skills=[_skill("core", status="completed")]))
        batch_map = tmp_path / "_batch-map.json"
        batch_map.write_text(json.dumps({"batch_file": "b", "lines": [], "skipped_by_directive": []}),
                             encoding="utf-8")
        assert _run(capsys, "apply-batch", "--state-file", str(path), "--map-file", str(batch_map), "--start",
                    "--stage", "5")[0] == 0
        assert _read(path)["campaign"]["current_stage"] == 5

    def test_no_results_fails_every_batched_skill(self, tmp_path, capsys):
        skills = [_skill("util", tier="B", status="active"), _skill("cli", tier="B", status="active")]
        path = _write(tmp_path, _state(stage=4, skills=skills))
        batch_map = tmp_path / "_batch-map.json"
        batch_map.write_text(json.dumps({"batch_file": "b", "lines": [
            {"batch": 1, "skill": "util", "target": "u", "line": "u"},
            {"batch": 2, "skill": "cli", "target": "c", "line": "c"}], "skipped_by_directive": []}),
            encoding="utf-8")
        rc, out = _run(capsys, "apply-batch", "--state-file", str(path), "--map-file", str(batch_map),
                       "--no-results", "--stage", "5")
        assert rc == 0
        assert [f["skill"] for f in out["failed"]] == ["util", "cli"]
        assert [s["status"] for s in _read(path)["skills"]] == ["failed", "failed"]

    def test_results_for_a_skill_the_map_does_not_hold_are_refused(self, tmp_path, capsys):
        path = _write(tmp_path, _state(stage=4))
        batch_map = tmp_path / "_batch-map.json"
        batch_map.write_text(json.dumps({"lines": [{"batch": 1, "skill": "util"}]}), encoding="utf-8")
        results = tmp_path / "r.json"
        results.write_text(json.dumps({"results": [{"skill": "core", "status": "completed"}]}), encoding="utf-8")
        rc, err = _run(capsys, "apply-batch", "--state-file", str(path), "--map-file", str(batch_map),
                       "--results-file", str(results))
        assert (rc, err["code"]) == (2, "input-unreadable")

    def test_one_mode_is_required(self, tmp_path):
        with pytest.raises(SystemExit) as exc:
            mod.main(["apply-batch", "--state-file", "s", "--map-file", "m"])
        assert exc.value.code == 2


def test_help_lists_every_operation(capsys):
    with pytest.raises(SystemExit) as exc:
        mod.main(["--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    for op in mod.OPERATIONS:
        assert op in out
    for stage, name in mod.STEP_FILES.items():
        assert name.startswith(f"step-{stage + 1:02d}-")


# --------------------------------------------------------------------------
# #1143: set-skill --pin and --halt-reason, --unattended, apply-batch reasons
# --------------------------------------------------------------------------


class TestSetSkillPin:
    """step-03 §4 writes the pin the operator corrects; the pin script reads the state's pin."""

    def _pins(self, tmp_path):
        return _write(tmp_path, _state(stage=1, skills=[_skill("core", pin="9.9.9"), _skill("util", tier="B")]))

    @pytest.mark.parametrize("pin", ["1.2.0", "v1.2.0", " 1.2.0 "], ids=["plain", "v-prefix", "padded"])
    def test_a_tier_a_version_is_written(self, tmp_path, capsys, pin):
        path = self._pins(tmp_path)
        rc, out = _run(capsys, "set-skill", "--state-file", str(path), "--skill", "core", "--pin", pin)
        assert rc == 0
        assert _read(path)["skills"][0]["pin"] == pin.strip()
        assert out["changed"] == [f"core.pin={pin.strip()}"]

    def test_a_tier_a_branch_writes_nothing(self, tmp_path, capsys):
        path = self._pins(tmp_path)
        before = path.read_bytes()
        rc, err = _run(capsys, "set-skill", "--state-file", str(path), "--skill", "core", "--pin", "main")
        assert (rc, err["code"]) == (2, "input-invalid")
        assert "no X.Y.Z version" in err["error"]
        assert path.read_bytes() == before and not _bak(path).exists()

    def test_a_tier_b_branch_is_written(self, tmp_path, capsys):
        path = self._pins(tmp_path)
        assert _run(capsys, "set-skill", "--state-file", str(path), "--skill", "util", "--pin", "main")[0] == 0
        assert _read(path)["skills"][1]["pin"] == "main"

    @pytest.mark.parametrize("pin", ["", "   "], ids=["empty", "blank"])
    def test_an_empty_pin_is_the_latest_release(self, tmp_path, capsys, pin):
        path = self._pins(tmp_path)
        rc, out = _run(capsys, "set-skill", "--state-file", str(path), "--skill", "core", "--pin", pin)
        assert rc == 0 and out["changed"] == ["core.pin=null"]
        core = _read(path)["skills"][0]
        assert core["pin"] is None and core["status"] == "pending"

    def _brief(self, tmp_path, targets=None) -> pathlib.Path:
        brief = tmp_path / "campaign-brief.yaml"
        body = {"campaign_name": "demo", "targets": targets if targets is not None else [
            {"name": "core", "repo_url": "https://github.com/acme/core", "tier": "A", "pin": "9.9.9",
             "depends_on": [], "language_hint": "python"},
            {"name": "util", "repo_url": "https://github.com/acme/util", "tier": "B", "pin": None, "depends_on": []}]}
        brief.write_bytes(b"# Machine-generated campaign brief\n# Written by init\n\n"
                          + yaml.safe_dump(body, sort_keys=False).encode("utf-8"))
        return brief

    def test_the_brief_target_takes_the_corrected_pin_too(self, tmp_path, capsys):
        """#1143: the kickoff's brief summary and a campaign seeded from the brief again see the corrected pin."""
        path, brief = self._pins(tmp_path), self._brief(tmp_path)
        rc, out = _run(capsys, "set-skill", "--state-file", str(path), "--skill", "core", "--pin", "1.2.0",
                       "--brief-file", str(brief))
        assert rc == 0 and out["changed"] == ["core.pin=1.2.0", "brief"]
        assert _read(path)["skills"][0]["pin"] == "1.2.0"
        text = brief.read_text(encoding="utf-8")
        assert text.startswith("# Machine-generated campaign brief\n# Written by init\n\ncampaign_name: demo\n")
        core, util = yaml.safe_load(text)["targets"]
        assert core == {"name": "core", "repo_url": "https://github.com/acme/core", "tier": "A", "pin": "1.2.0",
                        "depends_on": [], "language_hint": "python"}
        assert util["pin"] is None
        assert _run(capsys, "set-skill", "--state-file", str(path), "--skill", "core", "--pin", "",
                    "--brief-file", str(brief))[0] == 0
        assert yaml.safe_load(brief.read_text(encoding="utf-8"))["targets"][0]["pin"] is None

    @pytest.mark.parametrize("pin, targets, code", [
        ("main", None, "input-invalid"),
        ("1.2.0", [{"name": "util", "repo_url": "https://github.com/acme/util", "tier": "B"}], "input-invalid"),
    ], ids=["refused-pin", "no-target"])
    def test_a_refused_write_reaches_neither_file(self, tmp_path, capsys, pin, targets, code):
        path, brief = self._pins(tmp_path), self._brief(tmp_path, targets)
        before = (path.read_bytes(), brief.read_bytes())
        rc, err = _run(capsys, "set-skill", "--state-file", str(path), "--skill", "core", "--pin", pin,
                       "--brief-file", str(brief))
        assert (rc, err["code"]) == (2, code)
        assert (path.read_bytes(), brief.read_bytes()) == before and not _bak(path).exists()

    def test_a_brief_file_goes_with_a_pin(self, tmp_path, capsys):
        path, brief = self._pins(tmp_path), self._brief(tmp_path)
        rc, err = _run(capsys, "set-skill", "--state-file", str(path), "--skill", "core", "--status", "active",
                       "--brief-file", str(brief))
        assert (rc, err["code"], err["error"]) == (2, "input-invalid", "--brief-file goes with --pin")
        assert not _bak(path).exists()

    def test_the_check_is_the_manifest_parsers(self):
        manifest = _load("campaign-parse-manifest")
        assert mod._module(mod.MANIFEST_SCRIPT).VERSION_RE.pattern == manifest.VERSION_RE.pattern


class TestSetSkillHaltReason:
    @pytest.mark.parametrize("status", ["failed", "skipped"])
    def test_written_with_a_failed_or_skipped_status(self, tmp_path, capsys, status):
        path = _write(tmp_path, _state())
        rc, out = _run(capsys, "set-skill", "--state-file", str(path), "--skill", "core", "--status", status,
                       "--halt-reason", "unmet dependency: base is failed")
        assert rc == 0
        assert out["changed"] == [f"core.status={status}", "core.halt_reason"]
        state = _read(path)
        assert state["skills"][0]["halt_reason"] == "unmet dependency: base is failed"
        assert mod.validation_errors(state) == []

    def test_without_a_reason_it_is_null(self, tmp_path, capsys):
        path = _write(tmp_path, _state(skills=[_skill("core", halt_reason="exit 4")]))
        assert _run(capsys, "set-skill", "--state-file", str(path), "--skill", "core", "--status", "failed")[0] == 0
        assert _read(path)["skills"][0]["halt_reason"] is None

    def test_a_reason_is_kept_on_one_line(self, tmp_path, capsys):
        path = _write(tmp_path, _state())
        assert _run(capsys, "set-skill", "--state-file", str(path), "--skill", "core", "--status", "failed",
                    "--halt-reason", "  exit 4\n  no result ")[0] == 0
        assert _read(path)["skills"][0]["halt_reason"] == "exit 4 no result"

    @pytest.mark.parametrize("status", ["pending", "active", "completed"])
    def test_another_status_removes_it(self, tmp_path, capsys, status):
        path = _write(tmp_path, _state(skills=[_skill("core", status="failed", halt_reason="exit 4")]))
        rc, out = _run(capsys, "set-skill", "--state-file", str(path), "--skill", "core", "--status", status)
        assert rc == 0 and "core.halt_reason=removed" in out["changed"]
        assert "halt_reason" not in _read(path)["skills"][0]

    def test_a_write_without_a_status_keeps_it(self, tmp_path, capsys):
        path = _write(tmp_path, _state(skills=[_skill("core", status="failed", halt_reason="exit 4")]))
        assert _run(capsys, "set-skill", "--state-file", str(path), "--skill", "core", "--brief-path", "b.yaml")[0] == 0
        assert _read(path)["skills"][0]["halt_reason"] == "exit 4"

    @pytest.mark.parametrize("extra", [["--status", "active"], ["--status", "completed"], []],
                             ids=["active", "completed", "no-status"])
    def test_a_reason_goes_only_with_failed_or_skipped(self, tmp_path, capsys, extra):
        path = _write(tmp_path, _state())
        before = path.read_bytes()
        rc, err = _run(capsys, "set-skill", "--state-file", str(path), "--skill", "core", *extra, "--halt-reason", "x")
        assert (rc, err["code"]) == (2, "input-invalid")
        assert path.read_bytes() == before and not _bak(path).exists()


class TestUnattended:
    def test_apply_plan_records_the_plan_gates_choice(self, tmp_path, capsys):
        path = _write(tmp_path, _state(order=[]))
        rc, out = _run(capsys, "apply-plan", "--state-file", str(path), "--stage", "1", "--unattended")
        assert rc == 0 and out["unattended"] is True and "campaign.unattended=true" in out["changed"]
        state = _read(path)
        assert state["campaign"]["unattended"] is True and state["campaign"]["current_stage"] == 1

    @pytest.mark.parametrize("before", [None, False, "absent"], ids=["null", "false", "absent"])
    def test_proceed_writes_false(self, tmp_path, capsys, before):
        state = _state(order=[])
        if before != "absent":
            state["campaign"]["unattended"] = before
        path = _write(tmp_path, state)
        # [P]roceed, or headless.
        rc, out = _run(capsys, "apply-plan", "--state-file", str(path), "--stage", "1")
        assert rc == 0 and out["unattended"] is False and "campaign.unattended=false" in out["changed"]
        assert _read(path)["campaign"]["unattended"] is False

    def test_proceed_keeps_the_true_a_resume_wrote(self, tmp_path, capsys):
        # A campaign cancelled at the plan gate resumes there: `campaign resume --unattended`
        # writes true, then [P]roceed (or headless) at the gate must not turn it off.
        path = _write(tmp_path, _state(order=[]))
        assert _run(capsys, "set-campaign", "--state-file", str(path), "--unattended")[0] == 0
        rc, out = _run(capsys, "apply-plan", "--state-file", str(path), "--stage", "1")
        assert rc == 0 and out["unattended"] is True and "campaign.unattended=true" in out["changed"]
        assert _read(path)["campaign"]["unattended"] is True
        # A later pass of the gate keeps it too.
        assert _run(capsys, "apply-plan", "--state-file", str(path), "--stage", "1")[1]["unattended"] is True

    def test_set_campaign_sets_it_and_a_later_write_keeps_it(self, tmp_path, capsys):
        path = _write(tmp_path, _state(stage=3))
        rc, out = _run(capsys, "set-campaign", "--state-file", str(path), "--unattended")
        assert rc == 0 and out["changed"] == ["campaign.unattended=true"]
        assert _read(path)["campaign"]["unattended"] is True
        assert _run(capsys, "set-campaign", "--state-file", str(path), "--architecture-doc-path", "docs/a.md")[0] == 0
        assert _run(capsys, "set-stage", "--state-file", str(path), "--stage", "4")[0] == 0
        assert _read(path)["campaign"]["unattended"] is True

    def test_an_older_state_has_none(self, tmp_path, capsys):
        path = _write(tmp_path, _state(stage=3))
        assert _run(capsys, "set-stage", "--state-file", str(path), "--stage", "4")[0] == 0
        assert "unattended" not in _read(path)["campaign"]


def _batch_map(tmp_path, lines, skipped=()):
    batch_map = tmp_path / "_batch-map.json"
    batch_map.write_text(json.dumps({"batch_file": "b", "lines": [
        {"batch": n, "skill": name, "target": name, "line": name} for n, name in enumerate(lines, start=1)],
        "skipped_by_directive": list(skipped)}), encoding="utf-8")
    return batch_map


class TestApplyBatchReasons:
    def test_start_records_the_skip_list_reason_and_clears_a_rerun(self, tmp_path, capsys):
        skills = [_skill("util", tier="B", status="failed", halt_reason="no-batch-result"),
                  _skill("cli", tier="B"), _skill("doc", tier="B")]
        path = _write(tmp_path, _state(stage=4, skills=skills))
        batch_map = _batch_map(tmp_path, ["util"], [{"name": "cli", "reason": "mid-rewrite"},
                                                    {"name": "doc", "reason": None}])
        rc, out = _run(capsys, "apply-batch", "--state-file", str(path), "--map-file", str(batch_map), "--start")
        assert rc == 0
        # The helper's output keeps its shape: the reason lands in the state.
        assert (out["activated"], out["completed"], out["failed"]) == (["util"], [], [])
        assert out["skipped"] == [{"name": "cli", "reason": "mid-rewrite"}, {"name": "doc", "reason": None}]
        util, cli, doc = _read(path)["skills"]
        assert "halt_reason" not in util
        assert cli["halt_reason"] == "directive Skip List: mid-rewrite"
        assert doc["halt_reason"] == "directive Skip List"

    def test_no_results_records_no_batch_result(self, tmp_path, capsys):
        skills = [_skill("util", tier="B", status="active"), _skill("cli", tier="B", status="active")]
        path = _write(tmp_path, _state(stage=4, skills=skills))
        rc, out = _run(capsys, "apply-batch", "--state-file", str(path), "--map-file",
                       str(_batch_map(tmp_path, ["util", "cli"])), "--no-results", "--stage", "5")
        assert rc == 0
        assert out["failed"] == [{"skill": "util", "error_code": "no-batch-result"},
                                 {"skill": "cli", "error_code": "no-batch-result"}]
        assert [s["halt_reason"] for s in _read(path)["skills"]] == ["no-batch-result", "no-batch-result"]

    def test_results_record_each_error_code(self, tmp_path, capsys):
        skills = [_skill("util", tier="B", status="active", halt_reason="stale"),
                  _skill("cli", tier="B", status="active"), _skill("doc", tier="B", status="active")]
        path = _write(tmp_path, _state(stage=4, skills=skills))
        results = tmp_path / "_batch-results.json"
        results.write_text(json.dumps({"results": [
            {"skill": "util", "status": "completed", "quality_score": 84, "skill_path": "skills/util"},
            {"skill": "cli", "status": "failed", "error_code": "extraction-failed"},
            {"skill": "doc", "status": "failed", "error_code": None}]}), encoding="utf-8")
        rc, out = _run(capsys, "apply-batch", "--state-file", str(path), "--map-file",
                       str(_batch_map(tmp_path, ["util", "cli", "doc"])), "--results-file", str(results))
        assert rc == 0
        assert (out["completed"], out["failed"]) == (
            ["util"], [{"skill": "cli", "error_code": "extraction-failed"}, {"skill": "doc", "error_code": None}])
        util, cli, doc = _read(path)["skills"]
        assert "halt_reason" not in util
        assert (cli["halt_reason"], doc["halt_reason"]) == ("extraction-failed", None)


def test_a_reason_and_a_log_the_helper_wrote_reach_the_report(tmp_path, capsys):
    report = _load("campaign-report")
    skills = [_skill("core", status="completed", quality_score=95), _skill("web", depends_on=["core"]),
              _skill("util", tier="B")]
    path = _write(tmp_path, _state(stage=4, skills=skills))
    log = tmp_path / "_campaign-decision-log.md"
    # An earlier campaign's line, stamped before this state's started_at: archive leaves the log in place.
    log.write_text("- 2026-09-30T09:00:00+00:00 (decision) overwrite: archived demo\n", encoding="utf-8")
    for kind, text in (("decision", "pin: core 9.9.9 corrected to 1.2.0"), ("event", "core failed: exit 4"),
                       ("auto", "unattended: skipped web: core is failed")):
        assert _run(capsys, "log", "--log-file", str(log), "--type", kind, "--text", text)[0] == 0
    assert _run(capsys, "set-skill", "--state-file", str(path), "--skill", "web", "--status", "skipped",
                "--halt-reason", "unmet dependency: core is failed")[0] == 0
    assert _run(capsys, "set-skill", "--state-file", str(path), "--skill", "util", "--status", "failed",
                "--halt-reason", "exit 4")[0] == 0
    template = REPO_ROOT / "skills" / "skf-campaign" / "assets" / "campaign-report-template.md"
    output = tmp_path / "campaign-report.md"
    assert report.run(str(path), str(template), str(output), decision_log=str(log)) == 0
    capsys.readouterr()
    lines = output.read_text(encoding="utf-8").splitlines()
    assert "- **util** (Tier B): exit 4" in lines
    assert "- **web** (Tier A): unmet dependency: core is failed" in lines
    decisions = lines[lines.index("## Operator Decisions") + 1:]
    logged = [line for line in decisions if line.startswith("- ")]
    assert [line.split(" ", 2)[2] for line in logged] == [
        "(decision) pin: core 9.9.9 corrected to 1.2.0", "(auto) unattended: skipped web: core is failed"]
