"""Pins for what the user docs say about ccc's embedder and a first ccc index.

- The architecture guide's Security bullet says when source code can leave
  the machine: the AI agent SKF runs in sends what its model reads to that
  model's provider, ccc indexes with the embedder its own global_settings.yml
  names (LiteLLM, possibly hosted, unless it is sentence-transformers), and
  QMD embeds locally unless its `models.embed` names a remote endpoint. It no
  longer says, unqualified, that code never leaves the machine.
- Getting Started gives the order that keeps folders out of a first index:
  run setup with `--ccc-skip-index`, add the exclusions, run it again; an
  interactive run asks before a large first index, and a headless one never
  does. Workflows says how a headless run gets the count first.
"""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ARCHITECTURE = REPO_ROOT / "docs" / "architecture.md"
GETTING_STARTED = REPO_ROOT / "docs" / "getting-started.md"
WORKFLOWS = REPO_ROOT / "docs" / "workflows.md"
UPGRADING = REPO_ROOT / "docs" / "upgrading-to-13.md"
CONTRACT = REPO_ROOT / "skills" / "skf-init-forge" / "references" / "invocation-contract.md"


def _bullet(path: Path, start: str) -> str:
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.startswith(start)]
    assert len(lines) == 1, f"{path.name}: expected one line starting {start!r}, found {len(lines)}"
    return lines[0]


def test_the_security_bullet_makes_the_local_claim_conditional_on_the_embedders():
    text = ARCHITECTURE.read_text(encoding="utf-8")
    assert "never leaves the machine" not in text
    assert "All processing is local" not in text
    bullet = _bullet(ARCHITECTURE,
                     "- **SKF's own tools keep source code on the machine, but your AI agent's model reads it.**")
    # The local claim holds only for SKF's own tools: the agent's model reads the source first.
    assert ("SKF's workflows run inside your AI agent, so the source and extraction results its model reads go to "
            "that model's provider") in bullet
    assert ("SKF's own processing is local: AST extraction, and validation with SKF Skill Check and the security "
            "checks") in bullet
    for needle in ("`global_settings.yml`", "`$COCOINDEX_CODE_DIR`", "`~/.cocoindex_code/`",
                   "`sentence-transformers`", "LiteLLM", "hosted API",
                   "any local source an SKF workflow searches or compiles from, a workspace clone or a local folder",
                   "any ccc search can refresh the index it reads (all of it after a `--ccc-skip-index` setup)",
                   "ccc follows a link to a folder, so a link in the project brings in that folder's files too, even "
                   "outside it",
                   "`ccc_embedder_remote`", "`models.embed`"):
        assert needle in bullet, needle
    # The project's settings.yml chooses files, not the embedder.
    assert "`.cocoindex_code/settings.yml` only lists the files to index" in bullet
    # The Tessl Review exception stays in the same bullet; the security checks are local and need no token.
    assert "There is one opt-in exception besides." in bullet and "`tessl_review_workspace`" in bullet
    assert "TOKEN" not in bullet


def test_getting_started_lets_a_user_exclude_folders_before_the_first_index():
    bullet = _bullet(GETTING_STARTED, "- **To exclude a folder yourself,**")
    assert "only after setup has run" not in bullet
    skip = bullet.index("run `/skf-init-forge --ccc-skip-index` first")
    add = bullet.index("add them", skip)
    again = bullet.index("then run `/skf-init-forge` again", add)
    assert skip < add < again
    assert "`ccc_index_large`" in bullet and "1000 files or more" in bullet
    # An interactive run asks before a large first index; a headless one gets the count from a skip run.
    assert "asks whether to build it now, skip it for now or stop so you can add exclusions first" in bullet
    assert "A `--headless` or `--quiet` run never asks" in bullet
    assert "`--ccc-skip-index`, which reports the count and builds nothing" in bullet
    # Setup keeps a built index for a day, so only `ccc index` applies an exclusion to it.
    assert "takes effect at the next `ccc index` in the project root" in bullet


def test_workflows_says_how_a_headless_run_gets_the_count_first():
    text = WORKFLOWS.read_text(encoding="utf-8")
    for needle in ("`..., the build failed this run`", "`..., not built yet`", "`at least <n>`",
                   "run it once with `--ccc-skip-index` to get that count before anything is built"):
        assert needle in text, needle


def test_workflows_says_ccc_skip_index_still_creates_the_ccc_folder():
    """--ccc-skip-index skips the build, not `ccc init`: a ccc plugin or hook that indexes whenever .cocoindex_code/
    exists built the index right after a skip run. The flag's bullet says so and names the warning."""
    text = WORKFLOWS.read_text(encoding="utf-8")
    bullet = next(line for line in text.splitlines() if line.startswith("- `--ccc-skip-index`:"))
    for needle in ("which runs `ccc init` when `.cocoindex_code/settings.yml` is missing",
                   "a ccc plugin or hook in your agent that runs `ccc index` whenever that folder exists",
                   "the envelope's `warnings` then hold `ccc_project_initialized`",
                   "deleting `.cocoindex_code/`, with the settings.yml in it, keeps the project unindexed"):
        assert needle in bullet, needle
    assert ("to get that count before anything is built (unless a ccc plugin or hook builds it first, as "
            "`--ccc-skip-index` above says).") in text


def test_the_docs_say_setup_builds_no_ccc_index_at_quick_or_forge():
    """Round 1 of #1352: at Quick or Forge setup runs no `ccc init` and builds no index, so --ccc-skip-index gives
    `ccc_index.status` "none" there (or the record of an earlier Forge+ or Deep index, "fresh", while that index is
    still current and settings.yml unchanged, else "skipped" when an existing settings.yml is kept current), and
    settings.yml exists only after a Forge+ or Deep run. The flag's docs, the upgrade guide and Getting Started said
    setup indexed whenever ccc was installed."""
    flag = _bullet(WORKFLOWS, "- `--ccc-skip-index`:")
    assert flag.startswith("- `--ccc-skip-index`: skip building the CCC index (at Forge+ or Deep tier the envelope's "
                           "`ccc_index.status` becomes `\"skipped\"`; at Quick or Forge, which build no index anyway, "
                           "it is `\"none\"` when there is no `.cocoindex_code/settings.yml`; an index an earlier "
                           "Forge+ or Deep run built keeps its record while it is still current and the run left "
                           "settings.yml as it was, and otherwise the status is `\"skipped\"`, the run only "
                           "keeping the exclusions of the existing settings.yml current). At Forge+ or Deep, SKF still "
                           "prepares the ccc settings")
    row = _bullet(CONTRACT, "| **Flags** |")
    assert ("`--ccc-skip-index` (skip building the CCC index: at Forge+ or Deep tier settings.yml is still prepared "
            "and its SKF exclusions kept current, and the envelope's `ccc_index.status` becomes `\"skipped\"`; at "
            "Quick or Forge, which build no index anyway, it is `\"none\"` when there is no settings.yml; an index "
            "an earlier Forge+ or Deep run built keeps its record while it is still current and the run left "
            "settings.yml as it was, and otherwise the status is `\"skipped\"`, an existing settings.yml having its "
            "SKF exclusions kept current;") in row
    step = _bullet(UPGRADING, "5. **Run Setup Forge again:**")
    assert ("With ccc installed, at Forge+ or Deep tier, it also runs `ccc init`, which adds lines to `.gitignore`, "
            "and builds the project's semantic index with ccc's configured embedding provider, which may be a remote "
            "API that receives your project's files; at Quick or Forge it builds none. `/skf-init-forge "
            "--ccc-skip-index` skips the index. At Forge+ or Deep, when `.cocoindex_code/settings.yml` is missing, "
            "`ccc init` still runs and creates it, and a ccc plugin or hook in your agent that runs `ccc index` "
            "whenever that folder exists can build the index anyway (the run warns `ccc_project_initialized` when it "
            "created the `.cocoindex_code/` folder).") in step
    exclude = _bullet(GETTING_STARTED, "- **To exclude a folder yourself,**")
    assert "That file exists once setup has run with ccc installed at Forge+ or Deep tier, so" in exclude
