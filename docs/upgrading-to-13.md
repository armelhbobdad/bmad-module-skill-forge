---
title: Upgrading to SKF 13
description: Move a project from Skill Forge 12 or earlier to Skill Forge 13, the BMAD v7 module. Who upgrades, the steps, what the migration moves into a backup, the renamed setup skill, the config keys, the move from 13 to 14 and how to roll back.
---

Skill Forge 13 is a BMAD v7 module. Skill Forge 12 came with its own npm installer, which copied SKF into `_bmad/skf/` and into each IDE's skills folder and kept its settings in `_bmad/skf/config.yaml`. Skill Forge 13 installs with the skills CLI, BMAD v7's `bmad` skill sets it up, and its settings live under `[modules.skf]` in BMAD's config. The npm package is now a helper: it prints the install steps and converts a Skill Forge 12 install. Your skills, your forge workspace and Ferris's memory carry over unchanged.

Skill Forge 14 is the same module, set up and migrated the same way, so these steps take a Skill Forge 12 project straight to the newest release, and what this page says of Skill Forge 13 holds for 14 as well. Already on Skill Forge 13? See [Upgrading from 13 to 14](#upgrading-from-13-to-14).

The steps cover Skill Forge 12 or earlier, as its npm installer left it: the migration finds Skill Forge's files by what they are, not by their version, and was tested from 10.0.0. What this page says of Skill Forge 12's files holds for those of 10 and 11, which also copied a `knowledge/` folder beside `shared/` into each IDE's skills folder. The advice for a BMAD v6 project below keeps it on Skill Forge 12 itself.

---

## Who upgrades

- **Skill Forge 12 or earlier, alone or on a BMAD v7 project:** follow the steps below. Skill Forge 13 needs BMAD v7's core tools (the `bmad` skill, 7.2.1 or later); step 1 adds them when the project does not have them yet.
- **Skill Forge 12 or earlier on a BMAD v6 project:** stay on Skill Forge 12. Skill Forge 13 does not run on BMAD v6. Keep installing and updating with `npx bmad-module-skill-forge@12 install` and `npx bmad-module-skill-forge@12 update`; without the `@12`, the helper sees the BMAD v6 project and prints that same advice.
  - **Added Skill Forge as a custom module of BMAD v6's installer** (`npx bmad-method@6 install` with this repository as a custom source)? Pin that source to the 12.0.1 tag instead. From the project folder, run:

    ```bash
    npx bmad-module-skill-forge@13 update
    ```

    It reads the project's `_bmad/_config/manifest.yaml` and prints the BMAD v6 command that pins the source, with the project's modules and IDEs filled in, and the sources of its other custom modules where this machine needs them. Notes under the command say why, and what to do first when a custom module's local folder is not on this machine. Run the helper, then that command, from the project folder, once on each machine: the command depends on what the machine has, and BMAD v6 keeps the pin in its cache there (`~/.bmad/cache/custom-modules/`), so its later updates on that machine stay on 12.0.1. A CI job that installs with BMAD v6 starts with an empty cache, so its own install command pins the source the same way.

    To write the command yourself:

    ```bash
    npx bmad-method@6 install --custom-source https://github.com/armelhbobdad/bmad-module-skill-forge@v12.0.1 --modules <modules> --tools <tools> -y
    ```

    - `--modules`: every module the project has but `core` and Skill Forge, comma-separated, such as `bmm,tea`, or `core` alone when there is none. The manifest lists them under `modules:`. BMAD v6 removes an installed module that `--modules` leaves out, and without `--modules` it removes any other custom module, one the project added with `--custom-source`, and adds the BMad Method module (`bmm`) to a project that does not have it. Keep Skill Forge selected in every later BMAD v6 run in that project: pass its `@v12.0.1` source again, or put `skf` in `--modules`. A run that leaves it out, such as `-y` with another module's `--custom-source` and no `--modules`, deletes `_bmad/skf/`, pinned to Skill Forge 12 or not.
    - `--tools`: every IDE the project uses, comma-separated, such as `claude-code,cursor`, as the manifest lists them under `ides:`.
    - `--custom-source`: after the Skill Forge URL, add, comma-separated:
      - the folder of each other custom module the project added from a local folder (its `localPath` in the manifest). BMAD v6 reinstalls such a module only from its folder: without it, the run fails partway through. When that folder is not on this machine, put it back first, or add the folder where the module is now: otherwise BMAD v6 keeps the module's files but drops its settings and its source record.
      - the source of each other custom module the project added from a git repository (its `repoUrl` in the manifest) when this machine has no clone of it in BMAD v6's cache (`~/.bmad/cache/custom-modules/<host>/<owner>/<repo>`), with `@<tag>` if you pinned that module to one: without it, BMAD v6 keeps the module's files but drops its settings and its source record. Leave it out when the clone is there, so a module pinned on this machine stays pinned.
    - Keep `-y`: without it, BMAD v6 offers Quick Update first, which ignores `--custom-source`.

    BMAD v6 takes the tag as an `@` suffix. Without one, it follows the default branch, which holds the newest Skill Forge, and Skill Forge 13 and later cannot run on BMAD v6: once BMAD v6 reads it, the run stops before it changes the project, a Quick Update included, with "Installation failed: Map keys must be unique" and two lines that name `npx bmad-module-skill-forge@13 update` ([Troubleshooting](/docs/troubleshooting.md#installation-failed-map-keys-must-be-unique) shows them).
  - **To move to Skill Forge 13,** upgrade the project to BMAD v7 first: back up `_bmad/` and `_bmad-output/` (or commit them), run `npx bmad-method@7 install`, then ask your agent to run `bmad setup`, which cleans up what BMAD v6 left. BMAD v7's installer adds the `bmad` skill, so continue at step 2 below. Run that installer in your own terminal: it asks questions only you can answer. Do not count on it for a security review: with `--yes` it shows none, and SKF has not tested whether it shows one without. Read the skills' pages on [skills.sh](https://skills.sh/bmad-code-org/BMAD-METHOD) yourself. Two of its questions need care. "Install BMad v7 into this v6 project?" defaults to No: answer Yes. Its module list preselects BMad Method and BMad Toolsmith, whatever the project had: select the modules the project had instead (BMAD v6's `bmm` is Method, `cis` is Creative, `tea` is Test Architect). Skill Forge needs none of them.
  - BMAD's clean-up leaves a second backup, `.v6-v7-migration-backup-<datetime>/`, a full copy of `_bmad/`. [Rolling back](#rolling-back) puts Skill Forge 12 back on the BMAD v7 project; BMAD v6's own files come back only from BMAD's backup.
- **A project with no Skill Forge yet:** there is nothing to migrate. Follow [Getting Started → Install](/docs/getting-started.md#install).

Not sure which one you have? `npx bmad-module-skill-forge status` reports which Skill Forge the project holds (13 or later, 12 or earlier, both or none) and the files of Skill Forge 12 or earlier a migration would move.

## Before you start

- You need Node.js 22 or later, Python 3.11 or later and `uv`, as for Skill Forge 12 ([prerequisites](/docs/getting-started.md#prerequisites-full-reference)). The migration runs Python 3.11 or later itself. The skills CLI of steps 1 and 2 needs Node.js 22.20 or later.
- Commit your work, or copy the project. The migration deletes nothing, but it moves files: where `_bmad/` or a skills folder is under git, `git status` then lists Skill Forge 12's files as deleted.
- Finish or stop any SKF workflow running in another session.

---

## The steps

Run each command from the project root, in this order. Run those of steps 1 and 2 yourself, in your own terminal, not through your agent: each shows the security findings it could fetch, to read before you answer its last question. Use a terminal that no coding agent opened, or the skills CLI asks nothing.

1. **Add the `bmad` skill** (BMAD v7's core tools), when the project does not have it yet:

   ```bash
   npx skills@~1.12.2 add "bmad-code-org/BMAD-METHOD/skills/core-tools#v7.3.0" --skill "*"
   ```

2. **Install Skill Forge** with the skills CLI, pinned to a release tag (take the newest `v14.x.y` from the [releases](https://github.com/armelhbobdad/bmad-module-skill-forge/releases)):

   ```bash
   npx skills@~1.12.2 add "armelhbobdad/bmad-module-skill-forge#v14.4.0" --skill "*"
   ```

   The skills CLI asks which agents to install it for, unless it detects only one. Write `"*"` in double quotes, as here: Windows' cmd.exe passes single quotes on, and the skills CLI then finds no skill named `'*'`. `npx bmad-module-skill-forge@14 install` prints these two installs, Skill Forge's at its own version, and the steps below. The `bmad` skill shows Skill Forge's install message only when it installs or updates Skill Forge itself, so an install with the skills CLI, as here, shows none: steps 3 and 4 give its advice.

   The skills CLI asks where and how to install: choose Project as the scope. When it could fetch findings from third-party scanners, it then shows a "Security Risk Assessments" table, with a link to the skills.sh page of each skill they flagged, and asks "Security findings flagged above. Proceed with installation anyway?", with No as the default. Read the table and those pages before you answer; with no table, read the skills' pages on skills.sh yourself, [Skill Forge's](https://skills.sh/armelhbobdad/bmad-module-skill-forge) and [BMAD's core tools'](https://skills.sh/bmad-code-org/BMAD-METHOD). Run by an agent, it asks nothing, and stops only when it could fetch a critical rating ([What the skills CLI asks](/docs/getting-started.md#what-the-skills-cli-asks)). It always installs into `.agents/skills/` too, which the agents of its Universal group, such as Cursor and Codex, read themselves, and with its recommended Symlink method it links the skill folders of the other agents, such as Claude Code's, to the copies there. So in `.claude/skills/` and the other folders it links, each Skill Forge 12 `skf-*` folder that a Skill Forge 13 skill shares a name with is replaced before step 4 runs, and where that folder is under git, `git status` lists its Skill Forge 12 files as deleted. That is the skills CLI's install, not a failed migration: step 4 moves what is left of Skill Forge 12, such as `skf-setup` and `shared/`, into the backup. A Skill Forge 12 copy in a folder the skills CLI does not link, such as `.cursor/skills/`, stays as it was until then.

3. **Set it up:** ask your agent to run `bmad setup skf` (in Claude Code, `/bmad setup skf`). Setup asks where Skill Forge should save the skills it compiles and keep its forge workspace. Accept the defaults it proposes: step 4 puts back each Skill Forge 12 answer you had changed. Setup writes `[modules.skf]` into `_bmad/config.toml`, installs SKF's scripts into `_bmad/skf/scripts/` and, when it finds the old `skf-setup` skill, offers to remove it, since Skill Forge 13 [renamed it](#renamed-skf-init-forge). Removing it deletes it; decline, and step 4 moves it into the backup instead. Setup then offers the migration of step 4.

   Added Skill Forge 12 as a custom module of BMAD v6's installer? Then `[modules.skf]` was there before setup, written by BMAD v6, so setup asks no Skill Forge question and keeps those values. Step 4 keeps each one Skill Forge 13 can use and repairs the rest, such as the `sidecar_path` BMAD v6 left as `"{project-root}/{value}"`.

4. **Migrate:** accept the migration setup offers, or ask your agent to run `bmad migrate skf` later. The `bmad` skill reads Skill Forge's migration and runs `npx bmad-module-skill-forge@<version> migrate --project-root <project> --dry-run`, at the version you installed in step 2, shows you the plan, and applies it with `--yes` once you approve. It then runs the [checklist](#the-checklist) and names the backup folder.

   To run it yourself instead, read the plan, then apply it:

   ```bash
   npx bmad-module-skill-forge@14 migrate --dry-run
   npx bmad-module-skill-forge@14 migrate --yes
   ```

   Without `--yes`, in a terminal, `migrate` shows the plan and asks before it changes anything. Add `--json` for one JSON object instead of text. A dry run names the backup folder `.skf-v12-backup-<YYYYMMDD-HHMM>/`, since its name is the minute the plan is applied; `--yes` prints the real one. Run step 3 before this step in every case: `migrate` refuses and changes nothing when step 3 has not run, that is when `[modules.skf]` lacks setup's answers or `_bmad/skf/scripts/` is missing. A `[modules.skf]` that BMAD v6 wrote for Skill Forge 12 is not a setup. When there is nothing to migrate but Skill Forge 13 still cannot start, `migrate` says so with status `config-error` and the code SKF's preflight halts with. On a project BMAD v6 still runs, it refuses with the steps to BMAD v7.

5. **Run Setup Forge again:** `/skf-init-forge`, or `@Ferris SF`. It checks your tools and confirms your capability tier. With ccc installed, at Forge+ or Deep tier, it also runs `ccc init`, which adds lines to `.gitignore`, and builds the project's semantic index with ccc's configured embedding provider, which may be a remote API that receives your project's files; at Quick or Forge it builds none. `/skf-init-forge --ccc-skip-index` skips the index. At Forge+ or Deep, when `.cocoindex_code/settings.yml` is missing, `ccc init` still runs and creates it, and a ccc plugin or hook in your agent that runs `ccc index` whenever that folder exists can build the index anyway (the run warns `ccc_project_initialized` when it created the `.cocoindex_code/` folder).

Started a workflow between steps 2 and 4? Before step 3, Skill Forge 13's scripts are not installed yet, so every SKF 13 workflow stops and names `bmad setup skf`: Setup Forge with "skf-setup-args.py could not read the flags", Ferris with "SKF is not set up in this project (`skf-preflight.py` not found)". After step 3 and before step 4, workflows run, and each warns that Skill Forge 12 files remain in the project.

---

## What the migration does

### Settings it restores

Skill Forge 12 kept its settings in `_bmad/skf/config.yaml`; Skill Forge 13 never reads that file. For each of the seven `[modules.skf]` keys, the migration copies your Skill Forge 12 value into `_bmad/custom/config.toml`, under `[modules.skf]`, only when the Skill Forge 13 value is still the default: a value you already set for Skill Forge 13 stays. A folder relative to the project is written as `{project-root}/<folder>`. Each restored value is read back through BMAD's resolver, and when one does not read back, the file is put back as it was. A `[modules.skf]` value Skill Forge 13 cannot use, an empty `sidecar_path` or one holding a placeholder such as `{value}`, counts as unset: the migration writes the Skill Forge 12 value in its place, or the default when that one cannot be used either.

| Key | What it sets | Skill Forge 13 default |
| --- | --- | --- |
| `skills_output_folder` | Where generated skills are saved | `{project-root}/skills` |
| `forge_data_folder` | Where SKF keeps its working files: briefs, test and evidence reports | `{project-root}/forge-data` |
| `sidecar_path` | Ferris's memory folder | `{project-root}/_bmad/_memory/forger-sidecar` |
| `health_check_repo` | The repository the health check files on; `""` turns the health check off | `armelhbobdad/bmad-module-skill-forge` |
| `health_check_autosubmit` | `true` lets a headless run file its bug findings | `false` |
| `ides` | The IDEs whose context file Export Skill writes | `claude-code` |
| `snippet_skill_root_override` | The skill folder a context index points at, for a repo that keeps its skills in one folder | empty |

Some Skill Forge 12 settings have no Skill Forge 13 key, and the migration writes none of them:

- `user_name`: Skill Forge 13 takes the author name it writes into briefs and reports from `git config user.name`, and leaves it empty when that is not set.
- `communication_language` and `document_output_language`: gone. Put language rules in `_bmad/custom/rules.toml`, which BMAD v7 applies to every skill.
- `project_name` and `output_folder`: these are BMAD core settings. When yours differ from BMAD's, the plan says so, and you set them under `[core]` in `_bmad/custom/config.toml` yourself.

### What moves into the backup

The backup folder is `.skf-v12-backup-<YYYYMMDD-HHMM>/` in the project root. Each entry keeps its path from the project root inside it, so `_bmad/skf/config.yaml` lands at `.skf-v12-backup-<YYYYMMDD-HHMM>/_bmad/skf/config.yaml`. It receives:

- every entry of `_bmad/skf/` except `scripts/`: Skill Forge 12's `config.yaml`, its `shared/` and `knowledge/` folders and its workflow folders;
- `_bmad/_config/skf-manifest.yaml`, Skill Forge 12's install manifest;
- `_skf-learn/`, the learning material, when you installed it;
- from every agent skills folder in the project (`.claude/skills/`, `.cursor/skills/`, `.agents/skills/` and the others): each `skf-*` folder that holds no `bmod.toml`, which is a Skill Forge 12 copy (every Skill Forge 13 skill has one), `skf-setup` included when setup did not remove it, the files Skill Forge 12 installed in `shared/`, and those Skill Forge 11 or earlier installed in `knowledge/`;
- `skf-migrate-report.json`, the record of what the migration did, and, when a restore changed a `_bmad/custom/config.toml` that already existed, a copy of that file as it was;
- a `.gitignore` holding `*`, so git never lists the backup.

This list describes Skill Forge 12's own installer. Added as a custom module of BMAD v6's installer, Skill Forge 12 left only `config.yaml` and `module-help.csv` in `_bmad/skf/`, with no manifest and no `shared/`, so only those and its skill copies move.

Nothing is deleted. The only folders removed are the ones a move left empty inside a skills folder's `shared/` or `knowledge/`. A file in `shared/` or `knowledge/` that Skill Forge did not install, such as a skill of your own, stays where it is, and the plan names it. When the plan would move something you want to keep in place, such as an `skf-*` skill of your own, stop there, move it out of the way, and run the migration again, or move it back from the backup afterwards.

### What stays

- Your skills in `skills_output_folder` and your forge workspace in `forge_data_folder`.
- Ferris's memory in `_bmad/_memory/forger-sidecar/`: your tier, preferences and pipeline results. When that folder exists and no line of `.gitignore` keeps `_bmad/_memory/` out of git, the migration adds one; otherwise Setup Forge adds it when it creates the folder.
- `_bmad/skf/scripts/`, Skill Forge 13's module root.
- The SKF section in `CLAUDE.md`, `AGENTS.md` or `.cursorrules`.
- Your workflow overrides in `_bmad/custom/skf-*.toml`. `bmad setup` moves the overrides of the renamed skill, `_bmad/custom/skf-setup.toml` and `_bmad/custom/skf-setup.user.toml`, to the `skf-init-forge` names.

When Skill Forge 12 was installed for several IDEs and you added Skill Forge 13 for fewer agents, the plan warns about each IDE left with no SKF skill. To add Skill Forge for it at the version you installed in step 2, run `npx skills@~1.12.2 add "armelhbobdad/bmad-module-skill-forge#v14.x.y" --skill "*" -p` from the project folder, in your own terminal, as in step 2, choosing that agent if the skills CLI lists it to pick (Claude Code, CodeBuddy or Trae). The skills CLI includes the others without asking, unless it lists them to pick too, and it cannot add Skill Forge for iFlow. For Kiro, it adds Skill Forge to `.agents/skills/` alone, which Kiro's docs name for Kiro CLI 3.7.1 or later only, so the plan still warns about Kiro. The version you installed is `version` under `[bmod]` in `bmod-skf/bmod.toml`, in any skills folder Skill Forge 13 was installed into.

### The checklist

After it applies the plan, `bmad migrate skf` checks seven things and reports each one. You can check them yourself:

1. Your restored settings read back: `uv run _bmad/scripts/resolve_config.py --project-root . --key modules.skf` prints each value the plan restored.
2. `_bmad/skf/` holds only `scripts/`.
3. `_bmad/_config/skf-manifest.yaml` is gone from the project, and is in the backup when the project had one.
4. No skills folder in the project holds Skill Forge 12's `shared/scripts/skf-preflight.py`, the `knowledge/skf-knowledge-index.csv` of Skill Forge 11 or earlier, or an `skf-*` folder without a `bmod.toml`.
5. The backup exists, holds everything that moved and its `.gitignore` of `*`, and `git status` does not list it.
6. SKF reads its config with no Skill Forge 12 warning: `uv run _bmad/skf/scripts/skf-preflight.py --project-root . --config-only` prints `"status": "ok"`. `migrate` runs this check itself, as `checks.preflight_config_ok`.
7. A second dry run finds nothing to do: `npx bmad-module-skill-forge@14 migrate --dry-run --json` prints `"status": "nothing-to-do"`. A `"status": "leftovers"` lists the Skill Forge 12 files the migration left because their bytes differ from what Skill Forge 12 installed, such as a copy an older Skill Forge 12 left, and each `shared/` or `knowledge/` folder it leaves whole because it has no copy of Skill Forge's files to compare it with: move or delete each yourself, a folder once you know it holds nothing of yours. A `migrate` of 14.0.2 or earlier left the `knowledge/` folder of Skill Forge 11 or earlier in place: run the migration again, and it moves that folder too, compared with the copy of `_bmad/skf/knowledge/` in the backup that run made. Without that backup, it lists the folder as leftovers.

`migrate --yes` exits 1 when a check fails, and its `--json` result still says `migrated`, with the `checks`.

---

## Renamed: skf-init-forge

Skill Forge 12's Setup Forge skill, `skf-setup`, is `skf-init-forge` in Skill Forge 13, because BMAD v7 keeps the `-setup` ending for its own module setup. Type `/skf-init-forge`, or give Ferris `SF` as before. Only the skill's name changed. The menu code `SF` and the headless result keep theirs: the `SKF_SETUP_RESULT_JSON:` line, its `skf_setup` key and its schema, `skf-setup-result-envelope.v1.json`. A pipeline that reads that line needs no change, only the command that starts it.

## Config keys

Skill Forge 13 reads its settings only through BMAD v7's resolver, which merges `_bmad/config.toml` (written by `bmad setup`; do not edit it) with `_bmad/custom/config.toml` (shared with your team) and `_bmad/custom/config.user.toml` (just for you). To change a setting, add it under `[modules.skf]` in one of the two custom files, for example:

```toml
[modules.skf]
health_check_autosubmit = true
```

When two of these files set a list, the higher file's items are added to the lower file's; otherwise the higher file's value replaces the lower one. So when `_bmad/custom/config.toml` lists IDEs, as the migration writes them, `ides = ["cursor"]` in `_bmad/custom/config.user.toml` adds Cursor to them and drops none. To set the IDEs outright, write them as one comma-separated string, such as `ides = "cursor"`, which replaces the lists below it.

The keys and their defaults are the seven in [Settings it restores](#settings-it-restores). [Getting Started → Configuration](/docs/getting-started.md#configuration) says what each one does, with the runtime preferences Ferris keeps in his memory folder.

## Updating Skill Forge 13 later

Step 2 pinned Skill Forge to a tag, which `npx skills update` keeps, so add it again at the newer tag, in your own terminal: `npx skills@~1.12.2 add "armelhbobdad/bmad-module-skill-forge#v14.x.y" --skill "*"`. As in step 2, read the security findings before you answer its last question. When it asks for the scope, choose the same one as in your first install. Then ask your agent to run `bmad setup` (in Claude Code, `/bmad setup`), which installs the new scripts and applies the new version's migrations. Installed from the default branch, not a tag? `npx skills@~1.12.2 update` updates it, and asks about each skill with findings. `npx bmad-module-skill-forge@14 update` prints these steps, pinned to its own version. `npx bmad-module-skill-forge@latest pin` prints the re-add at the newest release of the major you have, which it reads from npm, and `pin --yes` runs it, with the same questions. From 13 to 14, see the next section.

## Upgrading from 13 to 14

Skill Forge 14 is installed and set up as Skill Forge 13 is, and needs no migration: your settings, your skills, your forge workspace and Ferris's memory stay as they are. From the project folder:

1. **Add Skill Forge again at a 14 tag**, since `npx skills update` keeps an install on the tag it was added at (take the newest `v14.x.y` from the [releases](https://github.com/armelhbobdad/bmad-module-skill-forge/releases)): `npx skills@~1.12.2 add "armelhbobdad/bmad-module-skill-forge#v14.x.y" --skill "*"`, with `-g` for a global install. Run it in your own terminal, not through your agent, and read the security findings before you answer its last question, as in [step 2 above](#the-steps). When it asks for the scope, choose the same one as in your first install. Installed from the default branch, not a tag? `npx skills@~1.12.2 update` updates it, and asks about each skill with findings.
2. **Apply it:** ask your agent to run `bmad setup` (in Claude Code, `/bmad setup`), which installs the new scripts.
3. **Run Setup Forge again:** `@Ferris SF`, so SKF re-detects your tools.

`npx bmad-module-skill-forge@14 update` prints steps 1 and 2 for the project. Skill Forge 14 is a major release because a run that succeeded on 13 can end differently. The Breaking section of the 14.0.0 release in the [changelog](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/CHANGELOG.md) lists each change with what to do; in short:

- **Test Skill:** SKF Skill Check's score now counts in every test. On a machine where 13 never ran skill-check and Tessl Review is not configured, a PASS near the threshold, or an INCONCLUSIVE, can become a FAIL, which a campaign or a Ferris pipeline then does not export. Where 13 never ran skill-check but Tessl Review is configured, External Validation is now the mean of Tessl Review's score and SKF Skill Check's, so the total moves up or down with the gap between the two. Signature Accuracy now leaves out the names no judge compared, and a documented form that cites a function defined inside another one is compared with it when two or more other functions share its name, so a skill with a signature mismatch can score lower or stop at the hard gate. Run Test Skill again before you rely on a PASS that 13 gave near the threshold, and fix the gaps it names.
- **Quick Skill:** a description with no literal "Use when" clause, or under 50 characters, loses 15 points for each. Quick Skill is now told to write both into the descriptions it derives, so this mostly concerns a description you give it yourself (`--description`, or `[E]` at the compile review) and a quick skill built with 13: run Quick Skill again on it, or edit your description. 14.0.0 kept a quick skill's frontmatter that is not valid YAML as written: it scored 70, and Test Skill halted on it (`frontmatter-invalid`) until the frontmatter parsed. From the first release after 14.0.0, Quick Skill writes such a frontmatter again from the skill's `metadata.json`, so run Quick Skill again on a quick skill 14.0.0 built. It still keeps the frontmatter as written, and says why, when a line it would replace could be the body's, when text other than blank lines, and no heading, comes before the frontmatter, or when `metadata.json` holds no name or description: fix those by hand.
- **Campaigns:** a campaign builds each Tier B skill afresh, so one scores lower only when the description Quick Skill writes misses a rule: it then exports at best as `fallback`, or not at all. After a campaign, check its `export_verdicts` and the skills its Export step lists as excluded; to keep such a skill, add a `## Quality Overrides` entry to the campaign directive (`- <name>: soft_target 85, soft_fallback 70`), or rebuild it on its own with Quick Skill and export it. The capstone is now `<campaign name>-campaign-stack`, beside any capstone a 13 campaign composed. After a 13.0 campaign named after your project, check where `<project>-stack`'s `active` link points, and if a campaign moved it, point it back at your project's own version: `uv run _bmad/skf/scripts/skf-update-active-symlink.py update --skill-group <skills_output_folder>/<project>-stack --version <version>`.
- **`skill-check.config.json`:** a `skill-check.config.json` in the project folder is no longer read by any workflow, so a Test Skill verdict or a quick skill's score that it raised can drop. Fix what SKF Skill Check reports instead of turning its rules off.
- **Brief Skill:** a headless `doc_urls` string now takes http(s) URLs separated by commas, each label after `|`. A URL without its scheme, URLs separated by spaces or lines, or a `url,label` label that holds `|` now stops the run (`input-invalid`, exit 2): pass those in the JSON list form, `["https://a.dev/docs", {"url": "https://a.dev/api", "label": "API"}]`.
- **Version folders:** a tag pin such as `v2.0.3` now gives the folder `2.0.3/`. Rebuilding a skill that sits in `v2.0.3/` from a brief that holds `2.0.3` writes a new `2.0.3/` without that folder's `[MANUAL]` content: set the brief's `target_version` to `v2.0.3` to keep writing `v2.0.3/`, or copy the content over. A headless Quick Skill pinned to the plain version of a release that Create Skill built from a `v` pin stops at its overwrite gate: pin it with the tag (`<package>@v2.0.3`) to write `v2.0.3/` beside that build, as 13 did, or run it interactively and answer Y to replace the build.
- **Subagents:** one silent an hour after its launch now counts as failed. Test Skill then halts, and Stack Skill and Verify Stack go on without what it would have read. On a slow host, test or build a smaller skill.

## Rolling back

The migration deleted nothing. The backup holds Skill Forge 12's module files, its manifest, `_skf-learn/` and the Skill Forge 12 skill copies the migration moved. It does not hold the Skill Forge 12 skills that step 2 replaced in the agents you installed Skill Forge 13 for, or the `skf-setup` skill folder if you let setup remove it: step 5 below reinstalls those. (Skill Forge 12's `_bmad/skf/skf-setup/` workflow folder is in the backup, with the other workflow folders.) To go back to Skill Forge 12:

1. **Remove Skill Forge 13:** ask your agent to run `bmad remove module skf`, then remove what is left with `npx skills@~1.12.2 remove` (pick `bmod-skf` and the `skf-*` skills). Skill Forge 12's installer refuses to run while a Skill Forge 13 record is in a skills folder.
2. **Move the backup's entries back,** all but its own `.gitignore` and `skf-migrate-report.json`, each to the same path from the project root. That `.gitignore` holds `*`: in the project root it would make git ignore every new file. For example, move `.skf-v12-backup-<YYYYMMDD-HHMM>/_bmad/skf/config.yaml` back to `_bmad/skf/config.yaml`, and so on for `_bmad/skf/`, `_bmad/_config/skf-manifest.yaml`, `_skf-learn/` and each skills folder the backup holds. Where those files were committed, `git restore` puts them back too.
3. **Rename Setup Forge's overrides back:** `bmad setup` renamed `_bmad/custom/skf-setup.toml` and `_bmad/custom/skf-setup.user.toml` to the `skf-init-forge` names in step 3. If `_bmad/custom/skf-init-forge.toml` or `_bmad/custom/skf-init-forge.user.toml` exists, rename it back to `skf-setup.toml` or `skf-setup.user.toml`: Skill Forge 12 reads only those names.
4. **Put `_bmad/custom/config.toml` back:** copy it from the backup when the backup holds one, or else delete the `[modules.skf]` lines the migration added.
5. **Refresh Skill Forge 12:** `npx bmad-module-skill-forge@12 update`, which installs Skill Forge 12's skills again for the IDEs its config names, then `@Ferris SF`. A project that held Skill Forge 10 or 11 lands on Skill Forge 12 too, not on the version it had.

Your skills, your forge workspace and Ferris's memory were never moved. Once you are sure you will stay on Skill Forge 13, delete the backup folder yourself.

These steps put back Skill Forge 12's own install, on a BMAD v7 project. Skill Forge 12 added as a custom module of BMAD v6's installer runs only on BMAD v6, so going back means going back to BMAD v6 too, from the `.v6-v7-migration-backup-<datetime>/` folder BMAD's clean-up made.

## Not supported

Installing Skill Forge 13 or later from the repository's `.claude-plugin/marketplace.json` is not supported: install it with the skills CLI and set it up with `bmad setup skf`. That covers a Claude Code plugin install, which is not verified, of the plugin now named `skf` (`skill-forge` before 13.0.0), and BMAD v6's custom-module installer (`npx bmad-method@6 install` with this repository as a custom source), which reads that file and stops on Skill Forge 13 or later before it changes the project. To keep Skill Forge 12 through BMAD v6, pin that source to `@v12.0.1` with the command `npx bmad-module-skill-forge@13 update` prints for the project, as [Who upgrades](#who-upgrades) says.
