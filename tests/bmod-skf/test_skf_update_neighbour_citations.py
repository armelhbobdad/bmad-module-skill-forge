"""After an update, an export that only moved keeps its citations when another export now stands on its old line.

Merge cites an export it writes anew at its new line. When that line was another export's, which moved on, two kinds
of citation name it: merge's new one and the neighbour's old ones. `fix --moves --earlier-dir` tells them apart by the
package as it was before merge.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "skills/bmod-skf/scripts/skf-verify-provenance-completeness.py"
_spec = importlib.util.spec_from_file_location("skf_verify_neighbour_citations", SCRIPT)
verifier = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verifier)

SRC = "src/io.py"
ENTRIES = [("load", 4), ("other", 9)]
LOAD = {"name": "load", "change_type": "MODIFIED_EXPORT", "old_line": 4, "new_line": 9}
OTHER = {"name": "other", "change_type": "MOVED_EXPORT", "old_line": 9, "new_line": 13}


def _cite(line: int, prefix: str = "AST") -> str:
    return f"[{prefix}:{SRC}:L{line}]"


def _package(folder: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode("utf-8"))
    return folder


def _fix(tmp_path: Path, before: dict[str, str] | None, merged: dict[str, str], *, changes: tuple = (LOAD, OTHER),
         entries: list = ENTRIES, moves: dict | None = None, extra: tuple = ()) -> tuple[dict[str, str], dict, int]:
    """(each file of the merged package after the run, its JSON, its exit code); `before` None gives no option."""
    skill = _package(tmp_path / "skill", merged)
    moves = moves or {"per_file": [{"file_path": SRC, "status": "MODIFIED", "exports_affected": list(changes)}]}
    held = {"entries": [{"export_name": name, "source_file": SRC, "source_line": line} for name, line in entries]}
    for name, value in (("moves.json", moves), ("map.json", held)):
        (tmp_path / name).write_bytes(json.dumps(value).encode("utf-8"))
    option = [] if before is None else ["--earlier-dir", str(_package(tmp_path / "earlier", before))]
    code = verifier.main(["fix", "--moves", str(tmp_path / "moves.json"), "--provenance", str(tmp_path / "map.json"),
                          "--skill-dir", str(skill), *option, *extra, "-o", str(tmp_path / "out.json")])
    assert code in (0, 1)
    return ({name: (skill / name).read_bytes().decode("utf-8") for name in merged},
            json.loads((tmp_path / "out.json").read_bytes()), code)


def _one(tmp_path: Path, before: str, merged: str, **more) -> tuple[str, list[int], list[str]]:
    """(SKILL.md after the run, the lines of the citations that moved, why each other one stayed)."""
    texts, out, _code = _fix(tmp_path, {"SKILL.md": before}, {"SKILL.md": merged}, **more)
    return texts["SKILL.md"], [a["line"] for a in out["applied"]], [w["why"] for w in out["left_as_warn"]]


@pytest.mark.parametrize("change", [
    LOAD,
    {"name": "load", "change_type": "NEW_EXPORT", "old_line": None, "new_line": 9},
    {"name": "load", "old_name": "read", "change_type": "RENAMED_EXPORT", "old_line": 4, "new_line": 9,
     "modified": True},
], ids=["modified", "new", "renamed"])
def test_the_neighbours_citations_move_and_merges_own_stays(tmp_path: Path, change: dict) -> None:
    before = {"SKILL.md": f"| `other` | pads | {_cite(9)} |\n", "references/api.md": f"`other` pads. {_cite(9, 'SRC')}\n"}
    merged = {"SKILL.md": before["SKILL.md"] + f"| `load` | reads | {_cite(9)} |\n",
              "references/api.md": before["references/api.md"]}
    texts, out, code = _fix(tmp_path, before, merged, changes=(change, OTHER))
    assert texts == {"SKILL.md": f"| `other` | pads | {_cite(13)} |\n| `load` | reads | {_cite(9)} |\n",
                     "references/api.md": f"`other` pads. {_cite(13, 'SRC')}\n"}
    assert [(a["file"], a["line"], a["export_names"]) for a in out["applied"]] == [
        ("SKILL.md", 1, ["other"]), ("references/api.md", 1, ["other"])]  # `load` did not move
    # the warning names the one that stays, and no other
    assert code == 1 and len(out["warnings"]) == 1 and f"{_cite(9)} at SKILL.md:2 not moved (shared-line)" in (
        out["warnings"][0])
    assert out["warnings"][0].endswith(f": {change['name']}, other")


def test_no_citation_left_gives_no_warning(tmp_path: Path) -> None:
    """A new export the skill does not document still takes the line: every citation there is the neighbour's."""
    text = f"| `other` | pads | {_cite(9)} |\n"
    texts, out, code = _fix(tmp_path, {"SKILL.md": text}, {"SKILL.md": text})
    assert texts["SKILL.md"] == text.replace("L9", "L13")
    assert code == 0 and out["warnings"] == [] and out["left_as_warn"] == []


@pytest.mark.parametrize("before", [None, {}, {"SKILL.md": ""}], ids=["no-option", "no-folder", "file-not-in-it"])
def test_without_the_earlier_text_every_one_stays(tmp_path: Path, before: dict | None) -> None:
    """No option, a folder that is gone or a file it does not hold: what the run did before, and no new stop."""
    merged = {"references/api.md": f"`other` pads. {_cite(9)}\n", "SKILL.md": "# lib\n"}
    texts, out, code = _fix(tmp_path, before, merged)
    (tmp_path / "plain").mkdir()
    same, plain, same_code = _fix(tmp_path / "plain", None, merged)
    assert texts == same == merged and (code, out["files_written"]) == (same_code, []) == (1, [])
    assert {k: v for k, v in out.items() if k != "files_changed"} == {
        k: v for k, v in plain.items() if k != "files_changed"}
    assert [w["why"] for w in out["left_as_warn"]] == ["shared-line"]


@pytest.mark.parametrize("line", [
    "- {}", "**Source:** {}", "Source: {}", "Defined at {}", "See {}.", "Quelle: {}", "定义于 {}", "| Source | {} |",
    "You can find it in the source file at {}", "In no other file: {}", "| other | {} |", "### other {}",
    "`another` and `other$` and `others` and `other-wise` {}", "Defined in `src/other.py`: {}", "`other.py` {}",
    "`other/io.py` {}", "Defined in `src/other`: {}", "`any-other` {}", "`load` {}",
])
def test_a_line_that_names_no_moved_export_proves_nothing(tmp_path: Path, line: str) -> None:
    """Merge dropped the neighbour's line and wrote its own, which reads the same: the citation is merge's."""
    text = line.format(_cite(9)) + "\n"
    after, moved, why = _one(tmp_path, text, text)
    assert after == text and moved == [] and why == ["shared-line"]


@pytest.mark.parametrize("line", ["`other` {}", "| `other` | {} |", "### `other(text: str)` {}", "`x = io.other()` {}",
                                  "{} gives `<other />`", "`other` can load {}", "`other` reads `src/load.py` {}"])
def test_a_line_that_names_it_alone_is_its_own(tmp_path: Path, line: str) -> None:
    """It is taken for an old one of `other`. That is an assumption: the earlier skill may have cited another export's
    place there already, or merge may have dropped the line and written the same words for another export."""
    after, moved, why = _one(tmp_path, line.format(_cite(9)) + "\n", line.format(_cite(9)) + "\n")
    assert after == line.format(_cite(13)) + "\n" and moved == [1] and why == []


@pytest.mark.parametrize("line", ["`load` calls `other` {}", "| `load(path)` | pads it through `other` | {} |",
                                  "`other` pads what `io.load()` gives {}", "`load(other)` {}"])
@pytest.mark.parametrize("change", [LOAD, {**LOAD, "change_type": "NEW_EXPORT", "old_line": None},
                                    {**LOAD, "change_type": "RENAMED_EXPORT", "old_name": "read", "modified": True}],
                         ids=["modified", "new", "renamed"])
def test_a_line_that_names_both_can_be_either_s(tmp_path: Path, line: str, change: dict) -> None:
    """The earlier skill already cited `load` at line 9, where it stands now, so merge writes the same row again. Moved,
    the right citation of `load` would point at `other`, and nothing would say so."""
    text = f"{line.format(_cite(9))}\n`other` pads. {_cite(9)}\n"
    texts, out, code = _fix(tmp_path, {"SKILL.md": text}, {"SKILL.md": text}, changes=(change, OTHER))
    assert texts["SKILL.md"] == f"{line.format(_cite(9))}\n`other` pads. {_cite(13)}\n"
    assert code == 1 and out["warnings"] == [
        f"provenance: citation {_cite(9)} at SKILL.md:1 not moved (shared-line): load, other"]


@pytest.mark.parametrize("line", ["`load` calls `other` {}", "`save` calls `other` {}", "`load`, `save` and `other` {}"])
def test_one_of_two_new_exports_on_that_line_is_enough(tmp_path: Path, line: str) -> None:
    text = f"{line.format(_cite(9))}\n`other` pads. {_cite(9)}\n"
    after, moved, why = _one(tmp_path, text, text, changes=(
        LOAD, {**LOAD, "name": "save", "change_type": "NEW_EXPORT", "old_line": None}, OTHER))
    assert after == f"{line.format(_cite(9))}\n`other` pads. {_cite(13)}\n" and moved == [2] and why == ["shared-line"]


@pytest.mark.parametrize("new, moved", [("open", "Box.open"), ("Box.open", "open"), ("Crate.open", "Box.open")])
def test_two_exports_with_one_last_part_are_not_told_apart(tmp_path: Path, new: str, moved: str) -> None:
    """The new one's row can read as the other's did, when merge dropped or reworded that one."""
    text = f"- `open(path)` opens a file. {_cite(9)}\n"
    after, lines, why = _one(tmp_path, text, text, entries=[(moved, 9)], changes=(
        {**LOAD, "name": new, "change_type": "NEW_EXPORT", "old_line": None}, {**OTHER, "name": moved}))
    assert after == text and lines == [] and why == ["shared-line"]


@pytest.mark.parametrize("name", ["AST", "io", "L9"])
def test_a_name_in_the_citation_is_not_on_the_line(tmp_path: Path, name: str) -> None:
    """A citation in code marks holds these words, and says nothing of an export of that name."""
    text = f"- `{_cite(9)}`\n"
    after, moved, why = _one(tmp_path, text, text, entries=[("load", 4), (name, 9)],
                             changes=(LOAD, {**OTHER, "name": name}))
    assert after == text and moved == [] and why == ["shared-line"]


def test_an_export_without_a_name_moves_nothing_there(tmp_path: Path) -> None:
    text = f"`` `load` {_cite(9)}\n"
    after, moved, why = _one(tmp_path, text, text, changes=(LOAD, {**OTHER, "name": ""}), entries=[("load", 4)])
    assert after == text and moved == [] and why == ["shared-line"]


def test_a_dotted_export_is_named_by_its_last_part(tmp_path: Path) -> None:
    text = f"`box.open()` opens it. {_cite(9)}\n"
    after, moved, _why = _one(tmp_path, text, text, entries=[("load", 4), ("Box.open", 9)],
                              changes=(LOAD, {**OTHER, "name": "Box.open"}))
    assert after == text.replace("L9", "L13") and moved == [1]


def test_a_line_merge_wrote_or_changed_stays(tmp_path: Path) -> None:
    before = f"| `load` `other` | both | {_cite(4)} {_cite(9)} |\n`other` pads. {_cite(9)}\n"
    merged = f"| `load` `other` | both | {_cite(9)} {_cite(9)} |\n`other` pads well. {_cite(9)}\n"
    after, moved, why = _one(tmp_path, before, merged)
    assert after == merged and moved == [] and why == ["shared-line"] * 3


def test_a_line_that_stands_twice_moves_twice_and_one_more_of_it_is_merges(tmp_path: Path) -> None:
    line = f"`other` pads. {_cite(9)}\n"
    after, moved, why = _one(tmp_path, f"{line}## B\n{line}", f"{line}## B\n{line}")
    assert after == f"{line}## B\n{line}".replace("L9", "L13") and moved == [1, 3] and why == []
    (tmp_path / "fewer").mkdir()
    after, moved, why = _one(tmp_path / "fewer", line + line, line)
    assert after == line.replace("L9", "L13") and moved == [1] and why == []
    (tmp_path / "more").mkdir()
    after, moved, why = _one(tmp_path / "more", line, line + line)
    assert after == line + line and moved == [] and why == ["shared-line"] * 2


def test_two_lines_that_differ_in_their_cited_line_alone_prove_nothing(tmp_path: Path) -> None:
    """Two entries of one name: the first, written anew, takes the second's line, which merge dropped."""
    before = f"`other` pads. {_cite(4)}\n`other` pads. {_cite(9)}\n"
    after, moved, why = _one(tmp_path, before, f"`other` pads. {_cite(9)}\n")
    assert after == f"`other` pads. {_cite(9)}\n" and moved == [] and why == ["shared-line"]


def test_the_same_words_on_a_line_that_cites_another_file_are_another_line(tmp_path: Path) -> None:
    far = "`other` pads. [AST:src/far.py:L30]\n"
    after, moved, why = _one(tmp_path, f"{far}`other` pads. {_cite(9)}\n", f"{far}`other` pads. {_cite(9)}\n")
    assert after == f"{far}`other` pads. {_cite(13)}\n" and moved == [2] and why == []


def test_a_line_in_another_section_and_with_other_line_ends_is_the_same_line(tmp_path: Path) -> None:
    before = f"## A\r\n`other` pads. {_cite(9)}\r\n## B\r\n"
    merged = f"## A\n## B\n`other` pads. {_cite(9)}\n"
    after, moved, _why = _one(tmp_path, before, merged)
    assert after == merged.replace("L9", "L13") and moved == [3]


def test_another_entry_on_the_old_line_or_two_targets_still_keep_it(tmp_path: Path) -> None:
    text = f"`other` pads. {_cite(9)}\n"
    for name, more in (("held", {"entries": [*ENTRIES, ("third", 9)]}),
                       ("two", {"changes": (LOAD, OTHER, {**OTHER, "new_line": 17})})):
        (tmp_path / name).mkdir()
        after, moved, why = _one(tmp_path / name, text, text, **more)
        assert after == text and moved == [] and why == ["shared-line"], name


def test_a_manual_block_stays(tmp_path: Path) -> None:
    text = f"<!-- [MANUAL:mine] -->\n`other` {_cite(9)}\n<!-- [/MANUAL:mine] -->\n"
    after, moved, why = _one(tmp_path, text, text)
    assert after == text and moved == [] and why == ["inside-manual-block"]


def test_a_dry_run_says_what_the_write_does(tmp_path: Path) -> None:
    before = {"SKILL.md": f"`other` pads. {_cite(9)}\n"}
    merged = {"SKILL.md": before["SKILL.md"] + f"`load` reads. {_cite(9)}\n"}
    texts, planned, code = _fix(tmp_path, before, merged, extra=("--dry-run",))
    assert texts == merged and planned["files_written"] == []
    _texts, done, done_code = _fix(tmp_path, before, merged)
    apart = {"dry_run", "files_written"}
    assert {k: v for k, v in planned.items() if k not in apart} == {k: v for k, v in done.items() if k not in apart}
    assert code == done_code == 1 and len(done["applied"]) == 1 and done["files_written"] == done["files_changed"]


def test_the_option_goes_with_moves_only(tmp_path: Path) -> None:
    (tmp_path / "v.json").write_bytes(b'{"stale": [], "citations": []}')
    (tmp_path / "map.json").write_bytes(b'{"entries": []}')
    skill = _package(tmp_path / "skill", {"SKILL.md": "# lib\n"})
    done = subprocess.run([sys.executable, str(SCRIPT), "fix", "--verify", str(tmp_path / "v.json"), "--provenance",
                           str(tmp_path / "map.json"), "--skill-dir", str(skill), "--earlier-dir", str(skill)],
                          capture_output=True, text=True, encoding="utf-8", check=False)
    assert done.returncode == 2 and "--earlier-dir goes with --moves" in done.stderr
