---
title: Troubleshooting
description: Common Skill Forge errors and how to fix them, from setup and tiers to skill ownership, updates, renames, Tessl Review and campaigns.
---

If something isn't working, start here. For general setup help see [Getting Started → Need help?](/docs/getting-started.md#need-help).

---

## Common errors

### "Setup cannot proceed: `uv` is not installed"

Setup checks for `uv` when it starts, before it detects your tools or writes anything. Every SKF helper script runs through `uv`, which installs the Python packages it needs and picks a Python that meets its minimum, so without `uv` no step can run. Setup stops at once with one clear message instead of failing partway through. Under `--headless` or `--quiet`, the helper that builds the `SKF_SETUP_RESULT_JSON` line runs through `uv` too, so the run's one line is the message alone. Pipelines should treat a run with no `SKF_SETUP_RESULT_JSON` line as a failure.

**Fix:** install `uv` from <https://docs.astral.sh/uv/getting-started/installation/> and re-run `/skf-init-forge`. `uv` is documented as a runtime prerequisite in [Getting Started → Prerequisites](/docs/getting-started.md#prerequisites-full-reference).

### "Setup cannot proceed: skf-setup-args.py could not read the flags"

Surfaced by `/skf-init-forge` when SKF's scripts are missing from `_bmad/skf/scripts/`, because `bmad setup skf` has not run in this project. Usually you ran `/skf-init-forge` from a folder that is not your project, or installed SKF with the skills CLI and skipped setup. A project upgraded from Skill Forge 12 that skipped setup stops here too, since Skill Forge 12 had no `_bmad/skf/scripts/`. Setup reads its flags with that script before anything else, so it stops there, before it writes anything. When that script is there and only `skf-preflight.py` is missing, setup stops with "Setup cannot proceed: skf-preflight.py was not found, so SKF is not set up in this project" instead. With SKF's scripts missing, nothing can build an `SKF_SETUP_RESULT_JSON` line, so under `--headless` or `--quiet` the run's one line is the message alone. Pipelines should treat a run with no `SKF_SETUP_RESULT_JSON` line as a failure.

Ferris stops before he greets you, with "Cannot initialize. SKF is not set up in this project (`skf-preflight.py` not found)". Every other workflow stops when it starts, with a line of its own, such as "Quick Skill cannot load its config." or "SKF cannot load its config:", that says SKF is not set up in this project and names `bmad setup skf`. KI says so when the knowledge index is missing.

**Fix:** from the project root, ask your agent to run `bmad setup skf` (in Claude Code, `/bmad setup skf`), which installs SKF's scripts and knowledge files and writes its config. When the project has no `bmad` skill or no SKF yet, install them first ([Getting Started → Install](/docs/getting-started.md#install)). Then re-run `/skf-init-forge`, or start Ferris again and give him SF. In a project upgraded from Skill Forge 12, run `bmad migrate skf` after setup ([Upgrading to SKF 13](/docs/upgrading-to-13.md)).

### "Setup cannot proceed: SKF is not set up in this project"

Surfaced by `/skf-init-forge` when SKF's scripts are installed but its config is missing: BMAD v7's config resolver, `_bmad/scripts/resolve_config.py`, or `_bmad/config.toml` is not there, or it holds no `[modules.skf]` table (or one with only the defaults SKF's record ships). `bmad setup skf` writes that table in the same run that installs the scripts, so this usually means BMAD's config was lost or reset afterwards. The check runs before setup writes anything. Under `--headless` or `--quiet`, the same message arrives as the `error.reason` of an `SKF_SETUP_RESULT_JSON` line whose `status` is `"blocked"`, since SKF's scripts are installed and `uv` can run them.

Ferris makes the same check before he greets you and stops with "Cannot initialize. SKF is not set up in this project". Neither setup nor Ferris can fix this: `bmad setup skf` writes SKF's config (`bmad migrate skf` only restores values once it is set up), so both messages name it. Every other workflow runs the same check when it starts and stops with a line of its own, such as "Quick Skill cannot load its config." or "SKF cannot load its config:", followed by the helper's message (Test Skill and Audit Skill also show its code, `CONFIG_MISSING`). The fix below is the same; then re-run that workflow.

**Fix:** from the project root, ask your agent to run `bmad setup skf` (in Claude Code, `/bmad setup skf`). Then re-run `/skf-init-forge`, or start Ferris again and give him SF. When BMAD's config is there but its resolver fails, setup and Ferris stop with `CONFIG_MALFORMED` and the resolver's own error, which names the BMAD config file to repair or restore from version control. If `sidecar_path` under `[modules.skf]` is empty or still holds a placeholder, both stop with `SIDECAR_UNDEFINED` instead, which `bmad setup skf` does not fix: see the next entry.

### "Cannot initialize. sidecar_path holds the placeholder {value}" or "is not defined"

Surfaced by `/skf-init-forge`, Ferris and every other workflow, with the code `SIDECAR_UNDEFINED`, when `sidecar_path` under `[modules.skf]` is empty, not set, or holds a placeholder such as `{value}`. A project that got Skill Forge 12 through BMAD v6's installer has `sidecar_path = "{project-root}/{value}"` in `_bmad/config.toml`: BMAD v6 left that template unfilled, and `bmad setup skf` keeps a value that is already there, so running setup again changes nothing.

**Fix:** from the project folder, run `npx bmad-module-skill-forge@14 migrate --dry-run`, then the same with `--yes`: it writes the default into `_bmad/custom/config.toml`. Or add it yourself, under `[modules.skf]` in `_bmad/custom/config.toml`:

```toml
[modules.skf]
sidecar_path = "{project-root}/_bmad/_memory/forger-sidecar"
```

When `_bmad/custom/config.user.toml` sets `sidecar_path`, fix it there: that file overrides the other two. Then re-run the workflow.

### "Setup cannot proceed: this project holds the SKF 12 config"

Surfaced by `/skf-init-forge` when SKF 13's scripts are installed but BMAD's config has no `[modules.skf]` table, for example after `_bmad/config.toml` was lost, while Skill Forge 12's config, `_bmad/skf/config.yaml`, is still there. Skill Forge 13 never reads the Skill Forge 12 file, not even as a fallback. Ferris stops the same way, with "Cannot initialize. This project holds an SKF 12 install (...) but SKF 13 is not set up", and every other workflow stops with a line of its own followed by that message (Test Skill and Audit Skill also show its code, `CONFIG_LEGACY`). A project upgraded from Skill Forge 12 that skipped `bmad setup skf` stops earlier, on the missing scripts: see the `skf-setup-args.py` entry above. Once setup has run, workflows go on while Skill Forge 12's files remain, and each shows the warning "SKF 12 files remain in this project (...); SKF 13 does not read them".

**Fix:** ask your agent to run `bmad setup skf`, then `bmad migrate skf`, which moves the Skill Forge 12 files into a backup and keeps your settings. Then re-run `/skf-init-forge`. See [Upgrading to SKF 13](/docs/upgrading-to-13.md) for the whole move. On a BMAD v6 project, stay on Skill Forge 12 instead: Skill Forge 13 does not run there.

### After `npx skills add`, `git status` lists Skill Forge 12 skill files as deleted

Seen in a project moving from Skill Forge 12 or earlier, after step 2 of [Upgrading to SKF 13](/docs/upgrading-to-13.md#the-steps) and before its migration. The skills CLI installs Skill Forge into `.agents/skills/` in every case, and with its recommended Symlink method it links the skill folders of the agents that do not read `.agents/skills/` themselves, such as Claude Code, to the copies there. So each Skill Forge 12 `skf-*` folder in `.claude/skills/`, or in another skills folder it links, that a Skill Forge 13 skill shares a name with is now that link, and git lists the old folder's files as deleted. The rest of Skill Forge 12 is still in place.

**Fix:** nothing is wrong. Go on with the upgrade guide: `bmad setup skf`, then `bmad migrate skf`, which moves what is left of Skill Forge 12 into a backup. Commit the result when you are ready.

### "Installation failed: Map keys must be unique"

Printed by BMAD v6's installer (`npx bmad-method@6 install`) in a project that added Skill Forge as a custom module from this repository without a tag, once BMAD v6 reads Skill Forge 13 or later from it: on a run that adds the source, on Modify and on Quick Update. It reads:

```text
■  Installation failed: Map keys must be unique at line 13, column 1:
│
│  # SKF 13 needs BMAD v7. For the BMAD v6 command that keeps SKF 12, run:
│  code: npx bmad-module-skill-forge@13 update (in the project folder)
│  ^
```

This is BMAD v6 stopping on purpose, before it changes anything. Skill Forge 13 or later is a BMAD v7 module and cannot run on BMAD v6, so its `skills/module.yaml` is a file BMAD v6 cannot parse, and the two lines under the error say what to run. The `YAMLParseError` and stack trace BMAD v6 prints after them are expected, not a crash: the project, its modules and its settings are as they were.

**Fix:** from the project folder, run `npx bmad-module-skill-forge@13 update`. It prints the BMAD v6 command that pins the source to Skill Forge 12's last tag, with the project's modules and IDEs filled in, for this machine: run that command as printed, after anything a note under it says to do first, and do both once on each machine. To write it yourself, `npx bmad-method@6 install --custom-source https://github.com/armelhbobdad/bmad-module-skill-forge@v12.0.1 --modules <modules> --tools <tools> -y`, put every module the project has but `core` and Skill Forge in `--modules` (`core` alone when there is none) and every IDE in `--tools`, and keep `-y`: without `--modules`, BMAD v6 removes any other custom module, one added with `--custom-source`, and adds `bmm` to a project without it. Keep Skill Forge selected in every later BMAD v6 run in that project: pass its `@v12.0.1` source again, or put `skf` in `--modules`. A run that leaves it out, such as `-y` with another module's `--custom-source` and no `--modules`, deletes `_bmad/skf/`, pinned to Skill Forge 12 or not. A CI job that installs with BMAD v6 pins the source in its own command. [Upgrading to SKF 13 → Who upgrades](/docs/upgrading-to-13.md#who-upgrades) gives the details, another custom module from a local folder or a git repository included, and how to move the project to BMAD v7 and Skill Forge 13 or later instead.

### A message says "Re-install SKF"

Since Skill Forge 14.0, a halt message names the step that brings back a missing file: "ask the bmad skill to run `bmad setup skf`" for a file in `_bmad/skf/scripts/`, or "add Skill Forge again with the skills CLI at the installed version, then ask the bmad skill to run `bmad setup skf`" for a file in your agent's skills folder. A Skill Forge 13.0 message ends with "Re-install SKF" or "Re-install SKF, then re-run ..." instead, wording that comes from Skill Forge 12, whose npm installer copied every file. On Skill Forge 13 it means:

1. When the missing file belongs to a skill, in that skill's folder in your agent's skills folder, first add Skill Forge again with the skills CLI at the version you have installed: `npx skills@~1.13.1 add "armelhbobdad/bmad-module-skill-forge#v<version>" --skill "*"`, with `-g` for a global install. `<version>` is `version` under `[bmod]` in `bmod-skf/bmod.toml` in your skills folder. Run the command in your own terminal, not through your agent, and read the security findings it shows before you answer its last question ([What the skills CLI asks](/docs/getting-started.md#what-the-skills-cli-asks)). Use a terminal that no coding agent opened, or the skills CLI asks nothing.
2. Ask your agent to run `bmad setup skf` (in Claude Code, `/bmad setup skf`). It reinstalls the module scripts in `_bmad/skf/scripts/`, where most of the files these messages name live.

Then re-run the workflow that stopped. Neither step touches the skills you generated or your forge data.

### `bmad setup` lists an SKF override as incompatible

From BMAD 7.3.0, `bmad setup` compares each override file, `_bmad/custom/<skill-name>.toml` and `_bmad/custom/<skill-name>.user.toml`, with the `customize.toml` its skill ships. It lists under `custom_incompatible`, and calls the install not current until you fix it:

- a value of another type than the bundled one, such as the TOML boolean `true` for `force_source_authority_in_headless` or `forbid_purge_in_headless`, a number without quotes for `default_threshold`, or a number in quotes for `quality_gate_soft_target` (for `on_complete`, `bmad setup` also accepts a list of strings, while SKF needs one string);
- a key the bundled file does not have there, such as one written above the `[workflow]` line, one under `[workflow]` in Ferris's file, or Test Skill's `scoring_rules_path`, which SKF removed;
- a file that does not parse.

BMAD may add that the skill will halt on its next run, and that you should update or remove the override. No SKF workflow halts because of this report: each one reads the file as it did before BMAD 7.3.0. The four settings above work in either form, a key above the `[workflow]` line is ignored, and a file that does not parse makes the workflow warn and use its bundled settings.

**Fix:** correct how the setting is written, and do not delete one that is in effect just to clear the report: without `forbid_purge_in_headless`, the headless purge guard is off, and without `force_source_authority_in_headless`, a headless rename of an official skill halts unless you pass `--acknowledge-official`. Write each setting under the file's `[workflow]` line (`[agent]` for Ferris; add the line if the file has none), in the type of its bundled value:

| Setting | How to write it |
| --- | --- |
| Drop Skill `forbid_purge_in_headless` | `forbid_purge_in_headless = "true"` |
| Rename Skill `force_source_authority_in_headless` | `force_source_authority_in_headless = "true"` |
| Test Skill `default_threshold` | `default_threshold = "85"` |
| Campaign `quality_gate_soft_target` | `quality_gate_soft_target = 85` |
| Campaign `quality_gate_soft_fallback` | `quality_gate_soft_fallback = 75` |

Keep the value you meant: the table turns the purge guard and the rename approval on. `force_source_authority_in_headless = ""` (or `"false"`) keeps the approval off. `forbid_purge_in_headless = ""` turns the guard off, while `"false"` leaves it on.

A key above the `[workflow]` line has never applied, so deleting it changes nothing, while moving it below the line turns it on. A setting you move under the right table (`[workflow]`, or `[agent]` for Ferris) takes effect from then on. Ferris has no `on_complete`, so delete it from his file. Delete a key that SKF removed too, such as `scoring_rules_path`: it does nothing. Then ask your agent to run `bmad setup skf` again. [Customizing a Workflow](/docs/workflows.md#customizing-a-workflow) describes the settings.

### Forge reports ast-grep is unavailable

If setup reports that ast-grep was not detected, install it to unlock the Forge tier: <https://ast-grep.github.io>. Re-run `@Ferris SF` afterward and your tier upgrades automatically. If `tier_override` is set in `_bmad/_memory/forger-sidecar/preferences.yaml`, setup keeps that tier instead; set it to `~` to use the detected one.

### "No skill brief found"

Create Skill (`CS`) always needs a skill brief. Given a skill name, it loads `<forge_data_folder>/<skill-name>/skill-brief.yaml`; given a path, it loads that brief file. Run with no brief path, skill name or `--batch`, it loads the only brief in `forge_data_folder` and names it in its banner, and with several briefs there it asks which one to compile. A headless run that finds several stops with exit code 2 (`brief-missing`) and names them: pass the brief's path or skill name, or `--batch` to compile them all. "No skill brief found" means the brief you named does not exist or, with nothing named, that `forge_data_folder` holds no brief.

**Fix:** run `@Ferris BS` to write a brief (or `@Ferris AN` to get recommended briefs for a large repo), then run `@Ferris CS <skill-name>`. To make a skill without a brief, use `@Ferris QS` instead.

### "Could not read `<address>`" for a repository outside GitHub

Skill Forge reads a repository on another host than github.com (GitLab, Bitbucket, Codeberg, GitHub Enterprise or a server of your own) only through git, at every tier. The address must hold an owner and a name, as `https://git.example.com/acme/widgets` does. When it holds no owner, or git cannot read it, Create Skill stops with exit code 3 (`source-not-found`) and shows the reason, which is git's message when git was asked: the address is wrong, the host cannot be reached, or git has no access to a private repository.

**Fix:** check that `git ls-remote <address>` works in your terminal without asking for a password, because Skill Forge runs git with its prompts off. Then run Create Skill again.

- **SSH address** (`git@host:owner/name` or `ssh://`): check that your SSH key has access to the host.
- **`https://` address:** if the GitHub CLI is signed in to the host, as with GitHub Enterprise, `gh auth setup-git --hostname <host>` lets git use that login. It has no effect on an SSH address: write the `https://` form in the brief to use it.
- **An address with a login in it** (`https://<user>:<password>@<host>/...` or `https://<token>@<host>/...`): the brief holds the address without its login; the notes of a chain (`forge-auto <address>`) keep it as you typed it, under `_bmad-output/.skf-run/`, until the chain is done, and its result file in `_bmad/_memory/forger-sidecar/` keeps one that you wrote in a bracket. Skill Forge's own clone of the repository keeps one that worked, on this machine alone, in plain text as git does: `~/.skf/workspace/repos/<host>/<owner>/<repo>/.git/config`. Everywhere else, git needs the login from somewhere else: set up a [git credential helper](https://git-scm.com/docs/gitcredentials) and run `git ls-remote <address with the login>` once: git hands a user and a password that worked to the helper. It does not hand over a token that stands alone before the `@`: put it in the place of the password for that one command, with the user name your host asks for. With two accounts on one host, name yours with `git config --global credential.https://<host>.username <user>`. When you renew a password, the old one can stand in two places on this machine: in git's credential helper, and in that clone. To take it out of the clone, delete its `<repo>` folder: the next run makes it again.
- **Neither works:** clone the repository yourself and set `source_repo` in the brief to the folder.

Brief Skill reads GitHub repositories and local folders only, so give it the folder too. Two of its runs stop with exit code 3 (`target-inaccessible`) for a repository on another host: a headless run that gets it as `target_repo`, and `[R] Revise Scope` on a brief that names it. Opening such a brief and approving it without `[R] Revise Scope` works, whether you give its path, pick `[U] Revise` or pass `from_brief` in a headless run. An SSH alias of your own, such as `git@github-work:owner/name`, counts as another host in Brief Skill: write `https://github.com/owner/name` instead.

### A skill holds the login of its source address

Export Skill warns that a file `holds the login or the key of a source address` when a package still has the password, the token or the `?token=...` of the address it was built from. Skill Forge 14.6.1 and older wrote that address into the skill's files as you gave it. 14.6.2 writes it there without its login, but it still cited a documentation page with the login that an older brief holds for it.

**Fix:** renew the password or the token first when the skill was committed or published. The export names a password, and a token or a key that it recognises: it does not recognise a short token that stands alone before the `@`. Then update the skill (`@Ferris US <name>`), which takes the login out of its files. Build it again with `@Ferris CS <name>` when the update finds no change, or when the skill was built from documentation alone, since an update leaves the pages such a skill cites as they are and only names them. Create Skill still opens a page with a login that an older brief holds for it, but the new skill cites the page without it. These places stay for you:

- a `[MANUAL]` block, which each update and export names until the login is out of it;
- `skill-brief.yaml` and `evidence-report.md` in the skill's forge data folder. The brief loses the login when Brief Skill writes it next, too: open it with `@Ferris BS` and approve it;
- `forge-tier.yaml`, and an analysis report with the `analyze-source-units-*.json` beside it;
- an older version folder, which `@Ferris DS <name>` removes;
- the git history, and each copy you published.

After that, git needs a login of its own on every machine but the one whose Skill Forge clone has it: see [An address with a login in it](#could-not-read-address-for-a-repository-outside-github). A scheduled `skf-drift-sentinel.py check` needs the credential helper in its job, and without it exits 1. Audit Skill does not stop there when Skill Forge's clone of the repository is on that machine: it warns, and compares the skill with the version it was built from when the clone holds it, else with the clone as it is. Without a clone it stops with `source-dir-missing`. A brief that Skill Forge writes holds no login for its documentation either, so Create Skill cannot open a page that needs one: a skill built from documentation alone then stops with exit code 3, and any other goes on without that page.

The address of a page keeps its `?...` and its `#...`, which can name the page. When one is named like a key or starts like a known token, Brief Skill says so and leaves it to you. A repository's address keeps them too, unless they hold a key.

### "Ecosystem match found"

No run stops here today. Quick Skill has a step that checks for an official skill that already covers your source, but agentskills.io offers no registry API to ask, so the step skips the check and Quick Skill goes straight on to extraction. Create Skill has no such check since 3.0.0. Once a registry API lists an official skill for your source, Quick Skill will show it with three choices: **[P] Proceed** compiles your own skill anyway, for a different scope or custom content; **[I] Install** stops so you can install the official skill instead; **[A] Abort** cancels. A headless run will pick **[P]**. When you already know of an official skill that fits your needs, installing it with `npx skills@~1.13.1 add <skill-name>` is usually the better choice, because the library's maintainers test it and keep it current.

### Quick-tier skills have lower confidence scores

Quick tier reads source without AST analysis, so signatures are read directly from files rather than structurally verified, and its claims carry the T1-low confidence label. Install ast-grep to upgrade to the Forge tier, where each export whose definition an ast-grep rule matches is AST-verified and labeled T1. The label follows the tool that read the export, not the tier: an export ast-grep cannot match, because it cannot parse the file or no rule fits the export, is still read by eye and labeled T1-low, at Forge, Forge+ and Deep too. See [Confidence Tiers](/docs/concepts.md#confidence-tiers-t1t1-lowt2t3).

### Want semantic discovery for large codebases?

Install [cocoindex-code](https://github.com/cocoindex-io/cocoindex-code) (the `ccc` command) alongside ast-grep to unlock the Forge+ tier, then re-run `@Ferris SF`. CCC indexes your codebase and ranks its files by meaning, so a step that reads files one at a time reads the most relevant ones first, which helps most on projects with 500+ files. The ast-grep recipe runner reads every file in scope either way.

### `git status` lists a `.cocoindex_code` folder inside a source folder

When ccc is available (Forge+, or Deep with ccc), create-skill indexes the skill's source with it. A local source folder inside your project or inside another git checkout (a subfolder such as `./packages/lib`, a linked worktree or a submodule) becomes a ccc project of its own, and ccc does not gitignore an index there. create-skill keeps it out of git by writing a `.gitignore` holding `*` inside that `.cocoindex_code/` folder, and says so in one line; it never edits your own `.gitignore`. For a folder an earlier SKF release left untracked, run create-skill for that source again, or create `<source>/.cocoindex_code/.gitignore` holding the single line `*`. If you already committed the index, `git rm -r --cached <source>/.cocoindex_code` stops tracking it.

### Setup says the CCC index failed

Surfaced by `@Ferris SF` when ccc is available and `ccc index` exits with an error: the forge status shows `indexing failed, semantic discovery unavailable this session` with ccc's own message. Setup still finishes at your tier; only semantic discovery is off until the index builds. One cause is an index that an older ccc wrote and the installed ccc cannot read, with a message such as `Failed to deserialize pickle payload`.

**Fix:** from the project root, run `ccc reset`, then `ccc daemon restart`, then re-run `@Ferris SF`. `ccc reset` deletes only the index databases and keeps `.cocoindex_code/settings.yml` with SKF's exclusions. Restart the daemon before indexing again: it still holds the databases `ccc reset` deleted, so an index built right after the reset can fail with `environment already open in this program`. In a headless run, a first index of a large project can also outlast the longest timeout the agent's shell gives a command, and Setup then reports the stopped call as a failed index (an interactive run builds such an index in the background and waits for it): run `ccc index` in a terminal in the project, then re-run `@Ferris SF`.

### `@Ferris deepwiki` shows a deprecation notice

The auto pipeline was briefly named `deepwiki`; it's now [`forge-auto`](/docs/forge-auto.md). It was renamed to avoid confusion with the DeepWiki MCP server, since the pipeline compiles a verified skill from source and does **not** call that server. `deepwiki` still works (it resolves to `forge-auto`) but prints a one-time notice. Switch your commands to `@Ferris forge-auto <repo-or-doc-url>`.

### `@Ferris onboard` returns an error

The `onboard` alias was removed. Its replacement is [`forge-auto`](/docs/forge-auto.md), which does everything `onboard` did plus auto-scope, auto-brief, and a stricter 90% quality gate. Run `@Ferris forge-auto <repo-or-doc-url>` instead.

### Test Skill stops with `workspace-drift`

Test Skill checks a skill against the source commit it was made from. When the source folder's git checkout is at a different commit from the one the skill records (`source_commit` in its `metadata.json`), the results would show false gaps, so Test Skill stops before it writes a report.

**Fix:** follow the command the message shows, as a rule `git -C <source> checkout <pinned commit>`, then re-run `@Ferris TS <name>`. The checkout line names that commit, not the skill's `source_ref`: checking out a branch leaves the folder on the branch's newer commit, and Skill Forge's clone may not hold the tag. A skill built from a local folder records `source_ref` `local`, which names no ref: for it, and for a skill made from a folder of your project before SKF recorded `source_ref`, the message also offers to run Update Skill, which records the commit the folder is on. An update that finds no change records it too, in the version you have, when git shows that every file the skill is made from is the same at both commits. Otherwise its report says why the pin stays, for example because git no longer has the pinned commit or a source file has uncommitted edits, and then only `--allow-workspace-drift` or the checkout gets past the stop. For such a folder the checkout moves the whole repository the folder is in, so a skill committed to that repository after the pin leaves the disk, and Test Skill cannot find it, until `git -C <source> checkout -` returns the repository to where it was: the message says so. A commit elsewhere in your project does not stop a skill built from one of its folders: only a commit that changes a file under that folder does. So for a skill of a whole repository that is committed in that same repository, test first and commit after: that commit moves HEAD again. Uncommitted edits are not checked: the check compares the folder's committed files. When the repository does not hold the pinned commit, as after a squash merge or in a shallow clone, no checkout can work, and the message says so. For a commit recorded with its full 40-digit id, it names `git fetch origin <pinned commit>` instead, which works while the remote still has that commit (GitHub keeps those of a pull request), and Update Skill for a local folder. To test against the source as it is now, re-run with `--allow-workspace-drift`: the findings then describe the current checkout, and a pass under that flag does not clear the skill for export until you re-test at the pinned commit. Right after an update, follow the update's report instead (see "Update Skill stops with `blocked` before detecting changes").

### Test Skill stops with `another-run-active`

Surfaced by `@Ferris TS` (exit `1`) at the start or partway through. At the start (under `--headless`, `error.phase` is `init:run-lock`), another test of the same skill version holds its run lock, `.test-skill.lock` in `<forge_data_folder>/<name>/<version>/`, and the lock has not gone stale (60 minutes after it was taken or renewed, 180 when it was renewed as a subagent started or, without subagents, as the main thread started a subagent's work, or while the subagent that reads the skill was at work). Partway through (`<step>:run-lock` as a step starts or while it runs, such as `coverage-check:run-lock`, or `report:run-lock` around its discovery subagents or just before it writes its results), the run's own lock went stale, because one subagent ran 180 minutes, or the main thread's own work 60 minutes, past its last renewal (the run renews its lock as each step before the health check starts, after it reads source files by eye, just before each subagent starts or, without subagents, before the main thread starts a subagent's work, and each time a subagent finishes (its completion result or notification arrives, never at its launch) or, without subagents, the main thread finishes a subagent's work; a renewal before a subagent or that work lasts 180 minutes, since nothing renews the lock while it runs, and so does each renewal while the subagent that reads the skill is at work, the one subagent the run works beside), and another run took it over, so it stops and writes no result. A run that was cut off, by a closed session or by a `claude -p` run whose agent ended its turn early (no `SKF_TEST_RESULT_JSON` line, and `claude -p` still exits `0`), leaves its lock behind, with its in-progress report `.skf-test-report-<name>-<run_id>.md` in the version folder and its run folder `_bmad-output/.skf-run/skf-test-skill-<run_id>/`.

**Fix:** wait until the other test ends, then re-run. If no test of that skill is running, delete the lock file the message names, or wait until the time it gives: a test that finds a stale lock takes it over. After a halt partway through, re-run once the run that took the lock over has ended. A run cut off before its result step wrote no result, so `skf-test-skill-result-latest.json` still holds an earlier run's verdict, and one cut off later wrote it: re-run the test rather than read that file. Its in-progress report and run folder are safe to delete once no test of that skill is running.

### forge-auto halted at the Test stage

forge-auto aims for 90%, stricter than the default 80%. A score of at least 80% but under 90% still passes unless a cap fired, and the test report's Threshold Fallback subsection (in its Completeness Score section) records the shortfall. TS stops the pipeline on any verdict but PASS: every FAIL (a score below 80%, a Critical or High gap at the hard gate, or a cap that turned a pass into a fail whatever the score), INCONCLUSIVE, and pass-with-drift. Run `@Ferris US <name> --from-test-report` to repair the gaps the report lists, then `@Ferris TS[<name>] EX` to test and export again (the brackets give Test Skill the skill's name). A plain `@Ferris US <name>` finds a failed or pass-with-drift test report that is newer than the skill and that no repair has applied, and offers to repair its gaps; a headless run checks the source for changes instead and adds an `unconsumed-test-report` warning. For a FAIL a cap forced, no skill edit lifts the cap: restore the tooling the report's **Cap:** line names and test again, and repair the gaps too only when the score is also under the threshold. For INCONCLUSIVE, add evidence as [Pass/fail](/docs/verifying-a-skill.md#passfail) describes; for pass-with-drift, test again at the pinned commit. If 90% is stricter than you need, run the individual workflows or `forge` instead, which use the default threshold.

### "Inventory scan unreliable"

Surfaced by Verify Stack and Refine Architecture (exit `7`, `inventory-unreliable`) when there is more than one warning for every four skills SKF generated. Each of these counts as a warning: a `metadata.json` or version folder SKF cannot read, a skill SKF generated with no `SKILL.md` or no exports found in `metadata.json`, `references/` or `SKILL.md`, or a `composes` cycle. Skills SKF did not generate, such as a module's own skills in a shared `skills_output_folder`, are listed once as "Skipped (not SKF output)" and never count. A `metadata.json` SKF cannot read counts whoever made the skill, because SKF then cannot tell whether it generated that skill.

**Fix:** the message names each warning. Re-save an unreadable `metadata.json` as a plain UTF-8 JSON object, without comments or a byte-order mark, or restore it from version control; when another tool owns that skill and needs the file as it is, move the skill out of `skills_output_folder`. Regenerate a skill whose exports are missing with the workflow that made it (`@Ferris CS <name>`, `@Ferris QS` for a Quick Skill, or `@Ferris SS` for a stack skill). For a `composes` cycle, the named skills list each other, directly or through other skills, in the `composes` field of their `metadata.json`: remove the loop from one of those lists. Then re-run.

### "`<name>` is not SKF output"

SKF only writes into, migrates, renames or purges a skill whose `metadata.json` carries SKF's marker. A folder in `skills_output_folder` without that marker, such as a BMad module's own skills or skills another tool installed, makes the workflow stop before it changes anything when:

- create-skill, quick-skill or create-stack-skill would write a new version into it;
- update-skill, export-skill, audit-skill or test-skill would move a flat skill in it into the versioned layout;
- drop-skill would delete it, or rename-skill would rename it.

Drop and rename also refuse a skill folder that mixes SKF output with other files. Rename and the three writers refuse an SKF skill that is still in the old flat layout (`flat-layout`). Drop and rename check the skill's folder in `forge_data_folder` too. They refuse one that mixes SKF's brief and reports with other files, and rename also refuses one that is a link, is not a folder, or cannot be listed. A folder there that SKF did not generate, such as another tool's folder of the same name, stays where it is, and both list it as "Left in place (not SKF output)". Verify Stack, Refine Architecture and compose-mode Stack Skill never stop on such skills. They list them once as "Skipped (not SKF output)" and leave them out of every inventory check, unless SKF cannot read a skill's `metadata.json` (see "Inventory scan unreliable").

**Fix:** a `skills_output_folder` shared with skills from elsewhere is supported, and SKF leaves the skills it did not generate alone, so manage `<name>` yourself (to remove it, delete its folder). For create-skill, set a different `name` in the brief to create the skill beside that folder; for create-stack-skill, pass another `stack_name` (or choose a different `project_name`); Quick Skill names a skill after its target, so use Brief Skill and Create Skill to pick another name. If the entries SKF names are in `forge_data_folder/<name>/`, move your own files out of that folder (for a link, replace it with the folder it points to; for a path that is not a folder or cannot be listed, move it out of the way or fix its permissions), then re-run. Relocate only when the folder holds a module's own source rather than skills: then set `skills_output_folder` under `[modules.skf]` in `_bmad/custom/config.toml` to a folder of its own, move your SKF skills there, and re-run `/skf-init-forge`. If SKF did generate the skill and its `metadata.json` was edited or lost, restore that file; if the message says SKF cannot read it (for example `Unexpected UTF-8 BOM`), re-save it as plain UTF-8. For `flat-layout`, run `@Ferris TS <name>` once to move the skill into the versioned layout, then re-run the workflow that stopped. If the entries SKF names include a version folder with no `metadata.json`, an interrupted update-skill, create-skill, quick-skill or create-stack-skill run may have left it: delete that folder, then re-run the workflow. An entry named `<version>/<entry>` is a file or folder placed inside an SKF version folder: move it out of `<name>/<version>/`, then re-run.

**`<name>` still uses the flat layout:** update-skill `--detect-only` and `--dry-run` never move a skill, but they need the versioned layout, so they stop on an SKF skill that is still flat. Run `@Ferris US <name>` once without the flag (or AS, TS or EX) to move it into the versioned layout, then re-run with the flag.

**Skills an earlier SKF already moved:** an SKF release without this check could move a module's flat skill into `<name>/<version>/<name>/` and add an `active` link. Recover it from version control: `git status` shows what moved, `git restore <skills-folder>/<name>` brings back the original files, and you then delete the `<version>/` folder and `active` link that SKF added. The same recovery applies when an SKF release without this check wrote a new version into such a folder: delete the `<version>/` folder and `active` link it added, and restore any file it replaced with `git restore`. Until you recover them, `/skf-init-forge` keeps those skills in the ccc search index as long as none of their version folders carries the SKF marker. It warns when the skills folder holds no SKF output at all.

**`skills_output_folder` or `forge_data_folder` set to `_bmad-output`:** create-skill stages a skill in `_bmad-output/.skf-stage/<name>/` before it writes the version. An earlier SKF release staged it in `_bmad-output/<name>/`, which with this setting is also the skill's folder or its forge folder, and left `SKILL.md`, `metadata.json`, `context-snippet.md`, `references/`, `evidence-report.md` and `provenance-map.json` at the root of that folder. That leftover can make create-skill stop with `flat-layout`, and make drop and rename refuse the skill folder or its forge folder as one that holds entries SKF did not generate. Delete those leftovers yourself and keep everything else in the folder, such as the `<version>/` folders, the `active` link and `skill-brief.yaml`; when the folder holds nothing but the leftovers, delete it whole. Then re-run.

### A flat skill cannot be moved into the versioned layout

Surfaced by update-skill, export-skill, audit-skill and test-skill when they find an SKF skill still in the old flat layout (`<skills_output_folder>/<name>/SKILL.md`, with no version folder) and `skf-skill-inventory.py migrate` cannot move it into `<name>/<version>/<name>/`. Update Skill stops with `blocked` (under `--headless`, `error.phase` is `init:migrate` and `error.reason` starts with `migrate:`), Export Skill exits `3` with `resolution-failure`, Audit Skill exits `3` with `skill-not-found`, and Test Skill stops with `helper-failed` (exit `1`). The message gives the reason, and nothing was moved unless it says otherwise.

**Fix:** match the reason:

- **`<name>/<version>` already exists; SKF never writes over another version** (`TARGET_EXISTS`): a version folder is already there beside the flat files, as a move that stopped partway leaves. Delete it if it holds nothing you keep, or move it out of `<name>/`, then re-run.
- **`<name>/<version>.skf-migrate` is left from a migration that was cut off** (`TARGET_EXISTS`): a closed terminal or a killed process stopped an earlier migration partway. Move everything in `<name>/<version>.skf-migrate/<name>/` back into `<name>/`, delete the empty `<version>.skf-migrate` folder, then re-run. When `SKILL.md` itself is in that folder, the workflow finds no skill at all instead: put the files back the same way.
- **`active` is not a link** (`TARGET_EXISTS`): move the `<name>/active` folder out of the way, then re-run.
- **a flat package entry is a link, which SKF never moves** (`PACKAGE_LINK`): replace each link the message names, such as `<name>/references`, with the folder or file it points to, then re-run.
- **metadata.json's version names no version, or is not written as its version folder name** (`NOT_A_VERSION`): set `version` in `<name>/metadata.json` to a full version such as `1.0.0`, or to the folder name the message gives, then re-run. Export records that value in the export manifest, so it must be the version folder's name.
- **cannot migrate `<name>`, cannot create the staging folder, or cannot load the active-link helper** (`MIGRATE_FAILED`): a move, the flip of the `active` link or the setup before them failed, for example on permissions or while another run flipped the link, and the migration put back what it had moved. Fix the cause the message names, or ask your agent to run `bmad setup skf` when it cannot load `skf-update-active-symlink.py`, then re-run. When the message names entries it could not move back, move them from the folder it gives into `<name>/` first.
- **the migration of `<name>` did not check out** (`VERIFY_FAILED`): the files moved into `<name>/<version>/<name>/`, but the check after the move failed on the point the message names, such as an `active` link that names another version. Fix that point, then re-run.

### Rename Skill stops with `verify-failed`

Surfaced by `@Ferris RS` (exit `5`) when the old name would stay in the renamed skill's files. Rename checks this twice: before it copies anything, on what its rewrite would make of the old skill's files (`error.phase` is `select:predict-verify`), so `--dry-run` reports it too, and again before it deletes anything (`execute:verify`). It checks each version's `SKILL.md` frontmatter, `metadata.json`, `context-snippet.md` and `provenance-map.json` for the old name as a whole name: a longer name that contains it, such as `<old>-kit`, does not count. In the two JSON files it skips the values of `source_repo`, `source_root`, `source_commit`, `source_ref`, `source_package` and `source_library`: they name the source the skill was made from, not the skill, and rename leaves them as they are. On a match before the copy it stops with nothing changed; after the copy it removes the new folders and stops, so the skill keeps its old name and every file as it was either way. The message names each file and line: at `select:predict-verify` the old skill's file, the one to edit, with the line number and text of that file as the rename would write it. A JSON file comes out indented, with a non-ASCII letter as a `\u` escape, so find the line in the old file by its key.

Rename rewrites the skill's `name` fields, the name where the snippet template writes it (the header, the `|IMPORTANT:` line and the `root:` path) and paths into the skill's own folders, such as a test report path an update run recorded. It leaves every other mention, because there the old name may mean something other than the skill. The source values above and the paths of files in the source stay as they are even when they look like a path into the skills folder, as in a repository that keeps its packages under `skills/<name>/`.

**Fix:** match the line the message names:

- **The skill is named after its library or repository**, as Quick Skill names a skill, and a value that rename does not skip names the library or the repository: the `description` in the `SKILL.md` frontmatter or in `metadata.json`, an export that has the library's name, the path of a file in the source such as `skills/<name>/scripts/fill.py`, or, for a skill named like its repository, the README URL create-skill records in `metadata.json` `doc_sources`. A rename does not rename the library. Such a skill cannot be renamed. Create it again under the new name with Brief Skill and Create Skill.
- **A note an earlier run wrote in its own words**, such as an `update_source` value in `metadata.json` that names the skill: edit or remove it in the old skill's file, then re-run the rename.
- **A `context-snippet.md` line other than the header, `|IMPORTANT:` and `root:`** names the skill, for example its `|gotchas:` text: edit that line in the old skill's snippet, then re-run. When the old name is a label or fixed word of the snippet template itself (`api`, `root`, `data`), the skill cannot be renamed; create it again under the new name.

### Rename Skill stops with `halted-for-concurrent-run`

Surfaced by `@Ferris RS` (exit `5`) when another rename of the same skill holds its run lock, `.skf-rename-<name>.lock` in `forge_data_folder`, and the lock has not gone stale (60 minutes after it was taken or renewed). A rename that waited at a question past that time stops the same way before it copies anything, because another rename may have run in the meantime. `--dry-run` takes no lock.

**Fix:** wait until the other rename ends, then run the rename again. If no rename of that skill is running (a closed session or a cut-off `claude -p` run leaves its lock behind), delete the lock file the message names, or wait until the time it gives.

### Rename Skill stops with `name-collision` and lists old folders

Surfaced by `@Ferris RS` (exit `5`) when an earlier rename of the skill to the same new name stopped after it moved the export manifest entry to the new name, but before it deleted the old folders. The new name is now the renamed skill. The message lists the old folders still on disk, and the run changes nothing.

**Fix:** if you do not want to keep the old skill, run the checked delete the message gives (`skf-skill-inventory.py guarded-delete` with those folders), then run `@Ferris EX` to rebuild the context files that may still name the old skill. A `name-collision` without that list means the new name is already in use: pick another one.

### Update Skill stops with `blocked` before detecting changes

Surfaced by `@Ferris US` for a skill built from a remote repository at Forge tier or above, or at Quick tier from another host than GitHub, when `--target-ref` is passed for any other skill, when `--source-root` is passed for a skill that is not read from a local folder, or when `--target-version` is passed for a skill that is not docs-only (under `--headless`, `error.phase` is `init:source-tree`). Update Skill reads the commit that the skill's `source_ref` points to now, or the tag, branch or commit passed with `--target-ref`, so every step compares the skill with one known commit. It stops before comparing anything when it cannot get that commit, and `error.reason` says why:

- `ref-not-found`: the ref no longer exists upstream. `invalid-ref`: the ref is not a valid tag or branch name.
- `upstream-unreachable`: the repository cannot be reached, and either `--target-ref` was passed (it always needs the network) or the skill's pinned commit is not on this machine.
- `fetch-failed` or `checkout-failed`: git could not fetch or check out the commit, for example after a dropped connection or on a full disk.
- `timed-out`: reading the commit did not finish within the time limit Update Skill gives it; a first fetch of a large repository is slow.
- `tree-folder-failed`: no folder for the checkout could be created, neither in SKF's own cache folder nor in the system temp folder.
- `git-unavailable`: `git` is not installed. `helper-failed`: `skf-source-tree.py` is missing, it was stopped before it printed a result, or the disk was full when it wrote its files.
- `target-ref-needs-remote-source`: `--target-ref` was passed for a skill built from a local folder, from documentation only, or at Quick tier from a repository on GitHub.
- `source-root-needs-local-source`: `--source-root` was passed for a skill built from a remote repository, at any tier, or from documentation only. Such a skill is read from its repository: drop the flag.
- `target-version-needs-docs-only`: `--target-version` was passed for a skill built from source code. Such a skill takes the next patch version, or its source's version when that is higher and the skill was built from a remote repository at Forge tier or above, or at Quick tier from another host than GitHub: drop the flag, or, for such a remote skill, pass `--target-ref <tag>` to move it to another release.

**Fix:** for `upstream-unreachable`, `fetch-failed` or `timed-out`, check your network and your access to the repository, then re-run. For `checkout-failed` or `tree-folder-failed`, free disk space and check that you can write to those folders. Install `git` for `git-unavailable`. For `helper-failed`, the message says which: when `skf-source-tree.py` is missing, ask your agent to run `bmad setup skf`; when the shell stopped it, re-run with a longer timeout for your shell tool, since a first fetch of a large repository is slow; when it says `No space left on device`, free disk space. When the tag or branch was deleted or renamed upstream, pass the one to use with `--target-ref <tag|branch|HEAD>`; the skill then records it as its `source_ref`. When only the network is down, `--target-ref` was not passed and the pinned commit is on this machine, Update Skill does not stop: it compares that commit, and its report and `warnings[]` say that upstream changes were not checked (`source-not-fetched`).

If Test Skill stops with `workspace-drift` right after an update, the update's report says why the source that Test Skill reads was not moved to the commit the update recorded (`workspace-clone-not-updated`). It also gives the `git` commands that move it there once no other skill needs it where it is. Use those commands, once you know that no other skill needs the source where it is: Test Skill's own message does not remind you of that.

### Update Skill stops with `blocked`: no document could be compared

Surfaced by `/skf-update-skill` for a docs-only skill, interactive or headless, `--detect-only` and `--dry-run` included (under `--headless`, `error.phase` is `detect-changes:doc-hashes`), when it could compare none of the documents that `doc_sources` in `metadata.json` tracks: each one failed to fetch, or `doc_sources` holds none. The message names each document with the reason it could not be read, or says that `metadata.json` records no `doc_sources`. An update that compared some of them goes on and warns `doc-fetch-failed` for each one it could not read. Before SKF 12.0.0, an update that compared none ended `no-changes` and called the skill current, so a pipeline that read `no-changes` for such a skill now gets `blocked`.

**Fix:** when the documents failed to fetch, re-run once they can be reached: check your network and each URL the message names. When `doc_sources` holds none, re-create the skill with Create Skill (`CS`), which records each document with its hash.

### Update Skill stops with `halted-for-write-failure` because the version already exists

Surfaced by `@Ferris US` (under `--headless`, `error.phase` is `merge:new-version-folder`). An update that writes puts the new version of the skill in a folder of its own and never overwrites an existing one. The new version is the source's version when the skill was built from a remote repository and that version is higher; otherwise it is the next patch version. A docs-only skill takes the release `--target-version` or its skill brief names, when that is higher. It updates the version the skill's `active` link names, so a second update before an export builds on the first. It stops before writing anything when `<skills_output_folder>/<name>/<version>/` or `<forge_data_folder>/<name>/<version>/` already exists. A version folder in `<skills_output_folder>/<name>/` that holds no `<name>/` folder, as one emptied by hand leaves, does not stop it: the update leaves that folder as it is, writes the next patch version and warns `version-folder-skipped`. The version it updates is unchanged.

**Fix:** if an earlier update stopped after creating that version, delete both folders (whichever exist) by hand, then re-run. If you keep that version on purpose, move both folders out of the way by hand before updating. Never remove the version the `active` link names. Drop Skill removes a single version only when the export manifest lists it (`@Ferris DS <name> --mode purge`, choosing that version); for a skill that was never exported it can only drop every version, and a soft drop (`--mode deprecate`) keeps the files on disk.

### Update Skill stops with `halted-for-concurrent-run`

Surfaced by `@Ferris US` when another update of the same skill holds its run lock, `.skf-update.lock` in `<forge_data_folder>/<name>/` (under `--headless`, `error.phase` is `init:concurrency-guard`). The message names the update that holds the lock, the lock file, and when the lock goes stale (60 minutes after it was taken or renewed). `--detect-only` and `--dry-run` take no lock.

**Fix:** wait until the other update ends, then re-run. If no update of that skill is running (a session that crashed or was closed, or a `claude -p` run cut off when its agent ended its turn, leaves its lock behind), delete the lock file the message names, or wait until the time it gives. An update that finds a stale lock takes it over and undoes what the interrupted update left half written.

**`run-lock-lost`:** the same status with this reason means the update waited at a question past the stale time, so another update may have changed the skill (`error.phase` is `merge:run-lock`). It stops before it writes anything to the skill package. Re-run the update once no other update of that skill runs.

**`busy`:** the same status with this reason means another run's flip of the skill's `active` link (Create Skill, Quick Skill or Drop Skill) held the link's lock for 5 seconds while the update was pointing the link at its version (`error.phase` is `write:active-symlink`). The update did not change the link, and the halt undid what the update wrote. Re-run the update once that run ends.

### A report says `Tessl Review: off`, `not run`, `no result` or `failed`

Create Skill and Test Skill record one `Tessl Review:` line in the evidence report and the test report. Tessl Review is optional and never stops a run, so the line says why it produced no score:

| Status | What it means and what to do |
|---|---|
| `off` | The default. Set `tessl_review_workspace` in `_bmad/_memory/forger-sidecar/preferences.yaml` to the name of one of your Tessl workspaces (`tessl workspace list` shows them) to enable it. The review uploads the skill's `SKILL.md`, `references/`, `scripts/` and `assets/` to Tessl, where it stays in that workspace's history, and each fresh review spends Tessl credits: in our test on tessl 0.130.0, one review counted 10 credits, on a Free plan of 1,000 a month. |
| `invalid-config` | `tessl_review_workspace` is set to something that is not a workspace name, such as `true`, a value with spaces or one with characters other than letters, digits, `.`, `_` and `-`. Set it to the workspace name, or to `~` to turn the review off. |
| `not-installed` | Neither `tessl` nor a cached npm copy of it was found. Install the Tessl CLI (see [tessl.io](https://tessl.io)); SKF never installs it. |
| `signed-out` | Run `tessl login`, or set `TESSL_TOKEN` for an unattended run. |
| `command-unavailable` | The installed tessl has no working `tessl review run`. Update tessl. |
| `pending` | The workflow stopped checking before Tessl finished. The review may still complete on Tessl's side: `tessl review view <run id>` shows it (the line names the run id); re-run the workflow later. |
| `unknown-run` | Tessl has no review with the run id the workflow checked, or the workflow passed something that is not a run id. Re-run the workflow; `tessl review list` shows your reviews. |
| `timeout` | The workflow did not see Tessl finish while it waited (about ten minutes): Tessl was still working, or the last checks failed or did not answer. The review may still complete on Tessl's side: `tessl review view <run id>` shows it (the line names the run id); re-run the workflow later. |
| `failed` | The line carries tessl's own message, a skill file SKF could not read, or a tessl call that did not answer in time. When it is about the workspace, check the name against `tessl workspace list`. `did not answer within` means tessl was slow, for example while its npm launcher downloads tessl on a first run: re-run the workflow. `stopped before skf-tessl-review.py reported a result` means your agent's shell tool stopped a helper call; when Tessl had accepted the review, the report names its run id for `tessl review view <run id>`. |
| `parse-failure` | tessl printed no review SKF can read. Update tessl, or run `tessl review run <skill-folder> --json` yourself to see its output. |

When Tessl Review produces no score, Test Skill's External Validation uses SKF Skill Check's score alone.

### `npx skills add` finds no skill in a repository you published

Skill Forge keeps a symbolic link named `active` beside the versions of each skill. Version 1.11.0 of the skills CLI stops with `No valid skills found` when someone installs from the web address of a folder in a repository that holds such links, for example `https://github.com/<owner>/<repo>/tree/main/skills/<name>/<version>/<name>`. Version 1.12.1 fixed it ([vercel-labs/skills#3130](https://github.com/vercel-labs/skills/issues/3130)). The commands Export Skill prints are not affected: the one for your own project installs from a folder on your disk, and the one an official skill's readers run names a version that holds the fix.

**Fix:** give your readers the command with a version that holds the fix, `npx skills@~1.13.1 add <address>`. Do not replace the address with `--skill <name>`: when a repository holds several versions of a skill, the skills CLI installs the one whose folder name sorts first, which may not be the newest.

### "Description sanitization failed"

Create Skill checks the staged skill's frontmatter `description` for `<` and `>` before it writes the skill, because the Claude platform does not accept XML tags there. When it finds them, it replaces them with `{` and `}` and checks again; this message means they were still there after that, so nothing was written to `skills_output_folder`. Under `--headless` the stderr envelope carries `halt_reason: "description-angle-brackets"`.

**Fix:** check that `_bmad-output/.skf-stage/<name>/SKILL.md` can be written (its permissions, and no other program holding it open), then re-run `@Ferris CS`. To keep angle brackets out of the description from the start, write placeholders in the brief as `{name}` or `NAME` rather than `<name>`.

### My campaign stopped partway: how do I resume?

Campaign is designed for exactly this. Its state lives on disk in `_campaign-state.yaml` (by default in `forge-data/_campaign/`), so context death, a session timeout, or a machine restart loses nothing. Run `@Ferris campaign resume`. Ferris validates the state file, skips completed skills, and picks up from the next incomplete skill in dependency order. If the state file is corrupted, Ferris restores the `.bak` copy automatically when that copy is valid; when neither file is usable, it stops and shows both errors. To process one specific skill again, use `@Ferris campaign resume --from=<skill>`; for a skill that already finished, choose **[R]e-run** when asked.

---

## Still stuck?

1. Run `@Ferris SF` to check your tool availability and current tier
2. Check `_bmad/_memory/forger-sidecar/forge-tier.yaml` for the tools setup detected and your current tier
3. Ask BMAD's advisor, `/bmad`, and describe your state, for example `/bmad my batch creation failed halfway, how do I resume?` It comes with BMAD v7's core tools, which SKF installs with, and it knows SKF's workflows.
4. [File an issue](https://github.com/armelhbobdad/bmad-module-skill-forge/issues/new/choose). SKF's [health check system](/docs/workflows.md#terminal-step-health-check) is the main way SKF collects feedback, and issues you file by hand reach the same place.
