---
title: Upgrading to SKF 13
description: Move a project from Skill Forge 12 to Skill Forge 13, the BMAD v7 module. Who upgrades, the steps, what the migration moves into a backup, the renamed setup skill, the config keys and how to roll back.
---

Skill Forge 13 is a BMAD v7 module. Skill Forge 12 came with its own npm installer, which copied SKF into `_bmad/skf/` and into each IDE's skills folder and kept its settings in `_bmad/skf/config.yaml`. Skill Forge 13 installs with the skills CLI, BMAD v7's `bmad` skill sets it up, and its settings live under `[modules.skf]` in BMAD's config. The npm package is now a helper: it prints the install steps and converts a Skill Forge 12 install. Your skills, your forge workspace and Ferris's memory carry over unchanged.

---

## Who upgrades

- **Skill Forge 12 alone, or on a BMAD v7 project:** follow the steps below. Skill Forge 13 needs BMAD v7's core tools (the `bmad` skill, 7.2.1 or later); step 1 adds them when the project does not have them yet.
- **Skill Forge 12 on a BMAD v6 project:** stay on Skill Forge 12. Skill Forge 13 does not run on BMAD v6. Keep installing and updating with `npx bmad-module-skill-forge@12 install` and `npx bmad-module-skill-forge@12 update`; without the `@12`, the helper sees the BMAD v6 project and prints that same advice. Upgrade the project to BMAD v7 first when you want Skill Forge 13.
- **A project with no Skill Forge yet:** there is nothing to migrate. Follow [Getting Started → Install](/docs/getting-started.md#install).

Not sure which one you have? `npx bmad-module-skill-forge status` reports which Skill Forge the project holds (13, 12, both or none) and the Skill Forge 12 files a migration would move.

**Release candidates.** Until 13.0.0 is published, `@13` finds no release, so a command written `npx bmad-module-skill-forge@13` on this page fails. Pin the exact version you test instead, such as `npx bmad-module-skill-forge@13.0.0-rc.1`: it is the `version` under `[bmod]` in `bmod-skf/bmod.toml` in your agent's skills folder once step 2 has run.

## Before you start

- You need Node.js 22 or later, Python 3.11 or later and `uv`, as for Skill Forge 12 ([prerequisites](/docs/getting-started.md#prerequisites-full-reference)). The migration runs Python 3.11 or later itself.
- Commit your work, or copy the project. The migration deletes nothing, but it moves files: where `_bmad/` or a skills folder is under git, `git status` then lists Skill Forge 12's files as deleted.
- Finish or stop any SKF workflow running in another session.

---

## The steps

Run each command from the project root, in this order.

1. **Add the `bmad` skill** (BMAD v7's core tools), when the project does not have it yet:

   ```bash
   npx skills add bmad-code-org/BMAD-METHOD/skills/core-tools#v7.2.1 --skill '*'
   ```

2. **Install Skill Forge 13** with the skills CLI, pinned to a release tag (take the newest `v13.x.y` from the [releases](https://github.com/armelhbobdad/bmad-module-skill-forge/releases)):

   ```bash
   npx skills add armelhbobdad/bmad-module-skill-forge#v13.0.0 --skill '*'
   ```

   The skills CLI asks which agents to install it for. `npx bmad-module-skill-forge@13 install` prints these two commands, pinned to its own version, with the steps below.

3. **Set it up:** ask your agent to run `bmad setup skf` (in Claude Code, `/bmad setup skf`). Setup asks where Skill Forge should save the skills it compiles and keep its forge workspace. Accept the defaults it proposes: step 4 puts back each Skill Forge 12 answer you had changed. Setup writes `[modules.skf]` into `_bmad/config.toml`, installs SKF's scripts into `_bmad/skf/scripts/` and, when it finds the old `skf-setup` skill, offers to remove it, since Skill Forge 13 [renamed it](#renamed-skf-init-forge). Removing it deletes it; decline, and step 4 moves it into the backup instead. Setup then offers the migration of step 4.

4. **Migrate:** accept the migration setup offers, or ask your agent to run `bmad migrate skf` later. The `bmad` skill reads Skill Forge's migration and runs `npx bmad-module-skill-forge@13 migrate --project-root <project> --dry-run`, shows you the plan, and applies it with `--yes` once you approve. It then runs the [checklist](#the-checklist) and names the backup folder.

   To run it yourself instead, read the plan, then apply it:

   ```bash
   npx bmad-module-skill-forge@13 migrate --project-root . --dry-run
   npx bmad-module-skill-forge@13 migrate --project-root . --yes
   ```

   Without `--yes`, in a terminal, `migrate` shows the plan and asks before it changes anything. Add `--json` for one JSON object instead of text. `migrate` refuses and changes nothing when step 3 has not run (no `[modules.skf]` yet): run `bmad setup skf` first.

5. **Run Setup Forge again:** `/skf-init-forge`, or `@Ferris SF`. It checks your tools and confirms your capability tier.

Started a workflow between steps 2 and 4? Before step 3, Skill Forge 13's scripts are not installed yet, so every SKF 13 workflow stops and names `bmad setup skf`: Setup Forge with "skf-setup-args.py could not read the flags", Ferris with "SKF is not set up in this project (`skf-preflight.py` not found)". After step 3 and before step 4, workflows run, and each warns that Skill Forge 12 files remain in the project.

---

## What the migration does

### Settings it restores

Skill Forge 12 kept its settings in `_bmad/skf/config.yaml`; Skill Forge 13 never reads that file. For each of the seven `[modules.skf]` keys, the migration copies your Skill Forge 12 value into `_bmad/custom/config.toml`, under `[modules.skf]`, only when the Skill Forge 13 value is still the default: a value you already set for Skill Forge 13 stays. A folder relative to the project is written as `{project-root}/<folder>`. Each restored value is read back through BMAD's resolver, and when one does not read back, the file is put back as it was.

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
- from every agent skills folder in the project (`.claude/skills/`, `.cursor/skills/`, `.agents/skills/` and the others): each `skf-*` folder that holds no `bmod.toml`, which is a Skill Forge 12 copy (every Skill Forge 13 skill has one), `skf-setup` included when setup did not remove it, and the files Skill Forge 12 installed in `shared/`;
- `skf-migrate-report.json`, the record of what the migration did, and, when a restore changed a `_bmad/custom/config.toml` that already existed, a copy of that file as it was;
- a `.gitignore` holding `*`, so git never lists the backup.

Nothing is deleted. The only folders removed are the ones a move left empty inside a skills folder's `shared/`. A file in `shared/` that Skill Forge 12 did not install, such as a skill of your own, stays where it is, and the plan names it. When the plan would move something you want to keep in place, such as an `skf-*` skill of your own, stop there, move it out of the way, and run the migration again, or move it back from the backup afterwards.

### What stays

- Your skills in `skills_output_folder` and your forge workspace in `forge_data_folder`.
- Ferris's memory in `_bmad/_memory/forger-sidecar/`: your tier, preferences and pipeline results. When no line of `.gitignore` keeps `_bmad/_memory/` out of git, the migration adds one.
- `_bmad/skf/scripts/`, Skill Forge 13's module root.
- The SKF section in `CLAUDE.md`, `AGENTS.md` or `.cursorrules`.
- Your workflow overrides in `_bmad/custom/skf-*.toml`. `bmad setup` moves the overrides of the renamed skill, `_bmad/custom/skf-setup.toml` and `_bmad/custom/skf-setup.user.toml`, to the `skf-init-forge` names.

When Skill Forge 12 was installed for several IDEs and you added Skill Forge 13 for fewer agents, the plan warns about each IDE left with no SKF skill, and prints the command that adds Skill Forge for it at the version you installed in step 2: `npx skills add armelhbobdad/bmad-module-skill-forge#v13.x.y --skill '*'`, choosing that agent. That version is `version` under `[bmod]` in `bmod-skf/bmod.toml`, in any skills folder Skill Forge 13 was installed into.

### The checklist

After it applies the plan, `bmad migrate skf` checks seven things and reports each one. You can check them yourself:

1. Your restored settings read back: `uv run _bmad/scripts/resolve_config.py --project-root . --key modules.skf` prints each value the plan restored.
2. `_bmad/skf/` holds only `scripts/`.
3. `_bmad/_config/skf-manifest.yaml` is gone from the project, and is in the backup.
4. No skills folder in the project holds Skill Forge 12's `shared/scripts/skf-preflight.py` or an `skf-*` folder without a `bmod.toml`.
5. The backup exists, holds everything that moved and its `.gitignore` of `*`, and `git status` does not list it.
6. SKF reads its config with no Skill Forge 12 warning: `uv run _bmad/skf/scripts/skf-preflight.py --project-root . --config-only` prints `"status": "ok"`.
7. A second dry run finds nothing to do: `npx bmad-module-skill-forge@13 migrate --project-root . --dry-run --json` prints `"status": "nothing-to-do"`.

---

## Renamed: skf-init-forge

Skill Forge 12's Setup Forge skill, `skf-setup`, is `skf-init-forge` in Skill Forge 13, because BMAD v7 keeps the `-setup` ending for its own module setup. Type `/skf-init-forge`, or give Ferris `SF` as before. Only the skill's name changed. The menu code `SF` and the headless result keep theirs: the `SKF_SETUP_RESULT_JSON:` line, its `skf_setup` key and its schema, `skf-setup-result-envelope.v1.json`. A pipeline that reads that line needs no change, only the command that starts it.

## Config keys

Skill Forge 13 reads its settings only through BMAD v7's resolver, which merges `_bmad/config.toml` (written by `bmad setup`; do not edit it) with `_bmad/custom/config.toml` (shared with your team) and `_bmad/custom/config.user.toml` (just for you). To change a setting, add it under `[modules.skf]` in one of the two custom files, for example:

```toml
[modules.skf]
health_check_autosubmit = true
```

The keys and their defaults are the seven in [Settings it restores](#settings-it-restores). [Getting Started → Configuration](/docs/getting-started.md#configuration) says what each one does, with the runtime preferences Ferris keeps in his memory folder.

## Updating Skill Forge 13 later

Run `npx skills update`, then ask your agent to run `bmad setup` (in Claude Code, `/bmad setup`), which installs the new scripts and applies the new version's migrations. Pinned to a tag, add Skill Forge again at the newer tag instead: `npx skills add armelhbobdad/bmad-module-skill-forge#v13.x.y --skill '*'`. `npx bmad-module-skill-forge@13 update` prints these steps.

## Rolling back

The migration deleted nothing. The backup holds Skill Forge 12's module files, its manifest, `_skf-learn/` and the Skill Forge 12 skill copies the migration moved. It does not hold the Skill Forge 12 skills that step 2 replaced in the agents you installed Skill Forge 13 for, or `skf-setup` if you let setup remove it: step 5 below reinstalls those. To go back to Skill Forge 12:

1. **Remove Skill Forge 13:** ask your agent to run `bmad remove module skf`, then remove what is left with `npx skills remove` (pick `bmod-skf` and the `skf-*` skills). Skill Forge 12's installer refuses to run while a Skill Forge 13 record is in a skills folder.
2. **Move the backup's entries back,** each to the same path from the project root: `.skf-v12-backup-<YYYYMMDD-HHMM>/_bmad/skf/config.yaml` back to `_bmad/skf/config.yaml`, and so on for `_bmad/skf/`, `_bmad/_config/skf-manifest.yaml`, `_skf-learn/` and each skills folder the backup holds. Where those files were committed, `git restore` puts them back too.
3. **Rename Setup Forge's overrides back:** `bmad setup` renamed `_bmad/custom/skf-setup.toml` and `_bmad/custom/skf-setup.user.toml` to the `skf-init-forge` names in step 3. If `_bmad/custom/skf-init-forge.toml` or `_bmad/custom/skf-init-forge.user.toml` exists, rename it back to `skf-setup.toml` or `skf-setup.user.toml`: Skill Forge 12 reads only those names.
4. **Put `_bmad/custom/config.toml` back:** copy it from the backup when the backup holds one, or else delete the `[modules.skf]` lines the migration added.
5. **Refresh Skill Forge 12:** `npx bmad-module-skill-forge@12 update`, which installs Skill Forge 12's skills again for the IDEs its config names, then `@Ferris SF`.

Your skills, your forge workspace and Ferris's memory were never moved. Once you are sure you will stay on Skill Forge 13, delete the backup folder yourself.

## Not supported in 13.0.0

Installing Skill Forge 13 as a Claude Code plugin (the repository's `.claude-plugin/marketplace.json`) is not verified and not supported in 13.0.0: install it with the skills CLI and set it up with `bmad setup skf`.
