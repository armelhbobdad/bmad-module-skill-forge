# Contributing to Skill Forge

SKF turns code and docs into verified agent skills. In a skill compiled with Create Skill, almost every documented export cites where it comes from: a file and a line in the source, or a documentation URL. See [README.md](README.md) for the pitch; this file covers how to land changes without setting the test suite on fire.

SKF is a [BMAD](https://github.com/bmad-code-org/BMAD-METHOD) module. For BMAD philosophy, framework conventions, and module-authoring patterns in general, start at [docs.bmad-method.org](https://docs.bmad-method.org). This doc stays scoped to what's SKF-specific.

## What You Can Contribute

- **Workflows** (`skills/skf-*/`): new skill-compilation or lifecycle flows. Example: a `skf-diff-skill` that compares two versions of the same skill and emits a migration note.
- **Knowledge fragments** (`skills/bmod-skf/scripts/knowledge/`): cross-workflow principles Ferris loads just-in-time. Example: a new `security-review.md` that captures rules reused by CS, QS, and AS.
- **Forger assets** (`skills/bmod-skf/scripts/forger/`, `skills/bmod-skf/scripts/shared/`): shared agent memory, preferences, or helpers (e.g. tier detection, health-check templates).
- **Validators** (`tools/validate-*.js`) — deterministic checks that run in `npm run quality`. Example: a new validator that flags `{installed_path}` leaks in step files.
- **Docs** (`docs/`, `website/`): tutorial / reference / explanation content surfaced at [armelhbobdad.github.io/bmad-module-skill-forge](https://armelhbobdad.github.io/bmad-module-skill-forge/). The site is deployed from the latest stable release, not from `main`, so a merged docs change goes live with the next stable release.
- **Ecosystem integrations**: new tool bridges (ast-grep, cocoindex, QMD, tessl, graphify-style indexers) wired through the tier-aware discovery path.
- **Bug reports** — always useful, especially if they come in via the workflow health-check loop (see below).

If you're not sure where a change belongs, open an issue and ask before writing code.

## Local Setup

**Platforms:** Linux, Windows, and macOS. Every PR runs the checks on Linux and Windows (`ubuntu-latest` + `windows-latest`), and the `python` job on macOS too (`python (macos-latest)`): the Python tests and the Toolsmith gate. The `validate` job's Node checks run on Linux and Windows only, since macOS is POSIX-equivalent to Linux for them. On Windows, SKF transparently falls back to NTFS junctions when symlink privilege isn't held, so no Developer Mode or admin rights are required. Git Bash (bundled with [Git for Windows](https://git-scm.com/download/win)), PowerShell, and WSL2 all work.

**Prerequisites** (the [prerequisites table](docs/getting-started.md#prerequisites-full-reference) lists every tool with its minimum and tested versions):

- [Node.js](https://nodejs.org/) >= 22, the supported floor (`engines.node`); development and CI run the version in `.nvmrc`
- [Python](https://www.python.org/) >= 3.11, the version CI runs the Python tests on (`UV_PYTHON=3.11 npm run test:python` does the same locally, where a plain `npm run test:python` uses uv's default Python)
- [uv](https://docs.astral.sh/uv/), which runs the Python test suite
- `git` and `gh`, used by several workflows and by the health-check loop

```bash
git clone https://github.com/armelhbobdad/bmad-module-skill-forge.git
cd bmad-module-skill-forge
npm install           # also wires husky pre-commit hooks via "prepare"
npm run quality       # run the full local pre-flight
```

**BMAD for maintainer workflows (optional).** Building and testing SKF needs no BMAD install: CI runs without one. Maintainers who drive changes with BMAD skills (Amelia (`bmad-agent-dev`), `bmad-code-review`, Toolsmith's `bmad-toolsmith` and `bmad-eval`) install BMAD v7 into the checkout at a pinned release, then ask the `bmad` skill to run `bmad setup`:

```bash
npx skills@~1.12.2 add "bmad-code-org/BMAD-METHOD/skills/core-tools#v7.3.0" --skill "*" -a claude-code --copy
npx skills@~1.12.2 add "bmad-code-org/BMAD-METHOD/skills/method#v7.3.0" --skill "*" -a claude-code --copy
npx skills@~1.12.2 add "bmad-code-org/BMAD-METHOD/skills/toolsmith#v7.3.0" --skill "*" -a claude-code --copy
```

Run them from the root of the checkout, in your own terminal, not through an agent, and choose Project as the scope: the skills land in `.claude/skills/`. Each shows the security findings it could fetch. Read them before you answer its last question ([What the skills CLI asks](docs/getting-started.md#what-the-skills-cli-asks)).

That install stays on your machine: git ignores `_bmad/`, `_bmad-output/`, `.claude/` and `skills-lock.json`. To move an install made at an earlier release, run the same three lines, then `bmad setup`, which offers to remove the skills the new release retired.

### Trying a change in a project

`skills/` is the module's source: the skills CLI installs Skill Forge from it, and the npm package ships no skills. To try a change as a user gets it, install your checkout into a scratch project outside it, not into the checkout itself (the one exception is dogfooding a release, below):

```bash
mkdir -p ~/skf-scratch && cd ~/skf-scratch && git init
npx skills@~1.12.2 add "bmad-code-org/BMAD-METHOD/skills/core-tools#v7.3.0" --skill "*"
npx skills@~1.12.2 add /path/to/bmad-module-skill-forge --skill "*"
```

Then ask your agent in that project to run `bmad setup skf`, which installs the record's scripts into `_bmad/skf/scripts/` and writes `[modules.skf]`, and start Ferris. After each change, run the second `npx skills add` again, then `bmad setup skf` again, so the project gets your new skills and scripts.

**Dogfooding a release in the checkout.** To forge skills with Skill Forge inside this repository, for example skills for the tools SKF itself uses, install a released version from its tag, never from the working tree:

```bash
npx skills@~1.12.2 add "armelhbobdad/bmad-module-skill-forge#v14.5.1" --skill "*" -a claude-code --copy
```

Run it in your own terminal, not through an agent, and read the security findings it shows before you answer its last question. Use a terminal that no coding agent opened, or the skills CLI asks nothing.

When `bmad setup skf` asks, set the skills folder to `{project-root}/_bmad-output/skf-skills` and the forge workspace to `{project-root}/_bmad-output/forge-data`. The default skills folder, `{project-root}/skills`, is SKF's own source tree, where `npm test` rejects any skill that is not SKF's. git and the linters ignore `_bmad-output/`, the installed skills under `.claude/`, the `CLAUDE.md` that Export Skill writes, and the `.cocoindex_code/` folder Setup Forge's `ccc init` creates, so a dogfood install leaves `git status` clean.

### The Toolsmith gate

`npm run toolsmith:gate` runs BMAD's own validators over `skills/`: `validate_manifests.py` on every `bmod.toml` and the `help/` tree, then `check_skill.py` on each skill folder, one at a time. It runs them at the BMAD release `test/toolsmith-baseline.json` names (`bmad_version`, 7.3.0), and fails on a finding the baseline does not hold and on a baseline entry no validator reports any more, so fix a new finding rather than adding it to the baseline. The advisories of `check_skill.py` are counted and never fail it. It needs those scripts: with the pinned maintainer install above, run

```bash
npm run toolsmith:gate -- --bmad-root .claude/skills
```

With BMAD at another release it stops, and prints how to clone the pinned one beside the checkout and pass it as `--bmad-root`. When you ask Toolsmith to validate SKF yourself, name one skill folder at a time: on the repository, or on `skills/` as a whole, `check_skill.py` stops at `skills/module.yaml`, the file that keeps BMAD v6's installer off this module, and checks nothing.

It is not part of `npm run quality`. CI runs it in the job that runs the Python tests, against a BMAD-METHOD checkout at the same release. The same job then runs the `validate_manifests.py` of the oldest BMAD release SKF supports (7.2.1, `required_skills` in `skills/bmod-skf/bmod.toml`), so a required check stands behind that minimum. `npm run test:toolsmith-gate`, which tests the gate's own comparison, is part of `npm run quality`.

The `npm run quality` script is your contract with CI. It runs:

- `format:check` (Prettier), `lint` (ESLint), `lint:md` (markdownlint, on every Markdown file and on the CHANGELOG.md block the change fragments render into), `lint:instructions` (LintLang on the agent instructions under `skills/`)
- `test:bmod-record` (the module record, `skills/bmod-skf/`), `test:install`, `test:cli`, `test:workflow`, `test:python`, `test:rehype`, `test:docs-links-tool`, `test:em-dash-tool`, `test:file-refs-tool`, `test:changes-tool`, `test:tool-requirements-tool`, `test:toolsmith-gate`, `test:knowledge`
- `validate:bmod-scripts` (the record's `[bmod] scripts` list, against the files under `skills/bmod-skf/scripts/`: `node tools/gen-bmod-scripts.js` rewrites it after you add or remove one), `validate:skills`, `validate:refs`, `validate:docs-links`, `validate:em-dash`, `validate:changes` (the change fragments in `changes/`, see [Change Fragments](#change-fragments)), `validate:tool-requirements` (the tool versions, see [Tool Versions](#tool-versions))
- `docs:validate-drift`: SKF docs vs. the canonical [oh-my-skills](https://github.com/armelhbobdad/oh-my-skills) output, read from the `origin/main` of your clone (`../oh-my-skills`, or `OMS`)

`test:python` runs every `test/test-*.py` file and every `tests/<skill>/test_*.py` file with pytest under `uv`, so a new Python test file runs as soon as it exists: there is no list to add it to. The one exception is a test file that runs a real ast-grep, directly (`ast-grep scan`, `ast-grep run`) or through an SKF script that calls it (the extractor, the verifier): it loads `test/ast_grep_pin.py` and gates those tests on `AST_GREP_PIN.binary()`, as `test/test-skf-create-skill-recipes.py` does, and goes on the list of the python job's run on ast-grep's minimum in `.github/workflows/quality.yaml`, so ast-grep's minimum keeps a run behind it. `test/test-ast-grep-pin.py` fails a file that names an ast-grep run in its own text (a PATH lookup, a `scan` or `run` argv, an `ast-grep-cli==` pin) without loading the helper, and a helper-loading file missing from that list. A run through an SKF script, and the gate, it cannot see: check those when you add or review such a file.

CI runs these tests in several processes at once, one per core of the machine: `npm run test:python -- -n auto` does the same locally, and a plain `npm run test:python` runs them in one process. So a test must not count on the tests before it, nor on a file, a folder or a port that another test may be using: write under `tmp_path`, give a server port 0, and give a test that takes a different name in each process, such as a time or a process id, a fixed `id`. A test that reads every file of a `skills/` folder that holds scripts skips `__pycache__`, because another process may be writing there.

Skill Forge's Python tests use pytest, a deliberate departure from BMAD's skill standard, which asks for each script's test at `tests/<skill>/test_<name>.py` (hyphens as underscores) written with `unittest`. The file names follow the standard, and the Toolsmith gate's `check_skill.py` checks only that each script's test file exists. The suite is built on pytest's fixtures (`tmp_path`, `monkeypatch`, `capsys`) and `@pytest.mark.parametrize`, so write a new test the same way. The standard library's `unittest.mock` runs under pytest unchanged, and a few tests use it where `MagicMock` call records or `patch.multiple` read more simply than `monkeypatch`.

`test:install` also runs `test/test-pack-contents.js`, which packs the package from your working tree (`npm pack --dry-run`), leaving out the files git ignores, and fails, naming each file, on every packed file outside the list the package may ship (`tools/cli/`, `tools/skf-npx-wrapper.js`, `docs/_internal/STABILITY.md`, `package.json`, `README.md` and `LICENSE`) and on every file it must ship that the pack lacks (the CLI, its npx wrapper, `tools/cli/lib/platform-codes.yaml` and `docs/_internal/STABILITY.md`). The package is the helper CLI alone: Skill Forge 13 installs its skills from this repository with the skills CLI, so the package ships no `skills/` and no docs site. `.npmignore` is an allowlist: it ignores every top-level entry and lets back only those, so a new file the package must ship needs a rule there that lets it back, and an entry in the test's `ALLOWED` list, and in `REQUIRED` when the package cannot do without it.

If `npm run quality` passes locally, CI should too. The same steps run in [`.github/workflows/quality.yaml`](.github/workflows/quality.yaml) on every pull request. A pull request also runs `npm run changes:pr`, which compares your branch with its base branch and so is not part of `npm run quality`: see [The pull request check](#the-pull-request-check).

Write no em dashes (U+2014) in anything you add, including commit messages: use a colon, a comma, parentheses or a new sentence. `validate:em-dash` fails on any em dash in the published docs (`README.md`, `docs/` outside `docs/_internal/`, `website/`), in any file under `skills/` (every file a skill ships, and the module's own files) and in the lines or commit messages your branch adds. The one exception is the context-snippet lines SKF generates (`|IMPORTANT:`, `|key-types:` and the like, a pipe at the start of the line followed directly by a key and a colon), which docs may quote as they are.

### Tool Versions

[`skills/bmod-skf/scripts/shared/tool-requirements.yaml`](skills/bmod-skf/scripts/shared/tool-requirements.yaml) is the one list of the tools SKF uses (Node.js, Python, uv, git, gh, ast-grep, ccc, qmd, tessl), with each tool's minimum and tested versions. Its header says how those numbers are set: `tested` names versions a run actually used, and a minimum starts at a tested version and comes down only after a run on an older one passes. The prerequisites table in `docs/getting-started.md` and the Tested on column of the README Acknowledgements table are generated from it, so to change a version:

1. Edit `skills/bmod-skf/scripts/shared/tool-requirements.yaml`, not the tables.
2. Run `node tools/tool-requirements.js --write` to regenerate the table and the column. The README rows' Tool and Role in SKF cells are written by hand, and `--write` keeps them.
3. Run `npm run validate:tool-requirements` (`node tools/tool-requirements.js --check`). It names the file and line of every copy that no longer agrees with the list: the Node.js and Python minimums in `README.md` (its install line and Python badge), `docs/` and this file, `engines.node` in `package.json`, `.nvmrc`, the `node-version` and `python-version` values in `.github/workflows/`, the `ast-grep-cli==` pin in `test:python`, the README Acknowledgements rows, and a PEP 723 `requires-python` header under `skills/` below the Python minimum (a new script declares that minimum). Fix those copies by hand. One copy it does not check: the `ast-grep-cli==` version of the python job's run on ast-grep's minimum in `.github/workflows/quality.yaml`, which must be ast-grep's `minimum`. `test/test-ast-grep-pin.py` (in `test:python`) checks that one, so a change to ast-grep's minimum changes that step too.
4. Add a change fragment when a `minimum` changes, as [Which type](changes/README.md#which-type) in `changes/README.md` says. Raising a minimum, or giving a tool its first one, needs a `breaking` fragment that names the tool by its `name` in backticks, such as `ast-grep`: `npm run changes:pr` refuses the branch without one. Lowering or removing a minimum needs an `added` fragment (or a `breaking` one): the check takes no other type for it. A change to `tested` alone is no covered item, but the file ships, so the branch still needs a fragment or a `Changelog: none (<reason>)` line (see [The pull request check](#the-pull-request-check)).

## Workflow for Changes

1. **Branch from `main`.** Name it like the commit scope: `fix/skf-test-skill-...`, `feat/health-check-...`, `docs/...`.
2. **Match the commit-message convention from the git log.** SKF uses conventional-commit prefixes with a scoped subsystem:
   - `feat(skf-create-skill): ...`
   - `fix(health-check): ...`
   - `docs(readme): ...`
   - `ci(health-check): ...`
   - `refactor(skf-create-skill): ...`
   - `chore: ...` (no scope needed)

   `git log --oneline -20` is the authoritative style guide. Match what you see. The prefix is for the history only: release notes and the version bump come from change fragments (step 7), so the commit type and the merge style do not change what a release says.

3. **Reference issues with `Fixes #NNN`** in the PR body (and optionally in the commit trailer). Use **same-repo GitHub issue numbers only** — do not reference internal IDs under `_bmad-output/todo/` or elsewhere; those are author notes, not public contracts.
4. **The pre-commit hook runs automatically** via husky, in this order:
   - lint-staged. Staged JS runs `npm run lint:fix` and `npm run format:fix`, staged YAML runs `eslint --fix` on those files and `format:fix`, and staged JSON runs `format:fix`. Those two scripts cover the whole repository, not only what you staged. Staged `.md` files are linted with markdownlint, and staged `.astro` files are formatted with Prettier.
   - It clears git's repository variables (such as `GIT_DIR` and `GIT_INDEX_FILE`), so the git repositories the tests create never touch the commit being made.
   - The full `npm test` suite, so a commit takes as long as a test run.
5. **PR description:** explain _why_. What was broken, what does this change, and how did you verify it? Keep it honest and short. The template in [.github/](.github/) is a starting point; ignore the sections that don't apply.
6. **If you used Claude (or any AI assistant)** to help write a non-trivial chunk of the change, add a `Co-Authored-By:` trailer to the commit — SKF's recent history uses the format:

   ```
   Co-Authored-By: Claude Opus 4.6 (1M context) <noreply@anthropic.com>
   ```

   Not mandatory, but we prefer accurate attribution over silent ghostwriting.

7. **Add a change fragment** in the same pull request for each change a user or a pipeline can notice, and run `npm run changes:pr` before you push: see [Change Fragments](#change-fragments).

## Change Fragments

Release notes are written from change fragments, not from commit subjects. A pull request that changes something a user or a pipeline can notice adds one short YAML file per change to [`changes/`](changes/README.md), named after the change: `changes/<topic>.yaml`. At release, the workflow renders every fragment added since the last stable release into the new `CHANGELOG.md` block and the GitHub Release, and refuses a `version_bump` smaller than the fragments call for. Fragments are never deleted: a release takes only the ones added since the last stable tag. A released fragment is never read again, so a new change always goes in a new file: the release refuses a released fragment that was edited, renamed or copied.

**When.** Add a fragment when a workflow behaves differently, when a flag, status, exit code, halt reason or preference appears or goes, when the install changes, or when the user docs gain something worth announcing. Refactors, tests, CI and maintainer-only docs need none; a refactor of the code SKF ships says so in a commit message instead (see [The pull request check](#the-pull-request-check)).

**Which type.** Type the change by what a user sees, not by the commit prefix, and pick the higher type when unsure:

- `breaking`: the change removes or renames a covered item (a schema enum value or property, a Ferris menu code, a pipeline alias or a flag), tightens an input schema, raises a requirement, or makes an input that used to succeed on SKF-generated skills halt or exit non-zero. A refusal that only protects folders SKF did not generate is `fixed`. A `breaking` fragment needs a `migration`: the exact action a user takes.
- `added`: a new flag, menu code, alias, preference key, exit code, status, halt reason or capability.
- `changed`: the output or a default is different, and nothing was removed.
- `fixed`: the behaviour now matches the docs.
- `docs`: a change to the user docs worth announcing.

In 14.x, a change that would move a verdict, a score or a halt ships opt-in, in shadow or as advice, and the fragment of a fix that moves a result says so plainly, as the [release policy](docs/_internal/STABILITY.md#release-policy) says.

`lead` is a sixth type for the paragraph that opens a release's notes, usually added when the release is prepared.

```yaml
type: added
scope: skf-update-skill
summary: |
  New `--target-ref <ref>` flag: update a skill built from a remote repository against a tag, branch, `HEAD` or full commit instead of the ref it recorded.
prs: [517]
issues: [511]
```

Write flags, statuses, codes and file names in backticks: a release that removes a covered item needs a `breaking` fragment that names it, and only a name in backticks counts. Add `prs:` once the pull request has a number. Before pushing, run `npm run changes:preview`: it lists the fragments added since the last stable tag, the covered-surface changes against it (`tools/covered-surfaces.js`), the minimum bump and why, and the rendered block. It also prints the release gate's verdict for the whole next release, not for your pull request alone: a refusal about an item or a fragment your pull request touches is yours to fix; any other refusal is for the maintainer who cuts the release, and your pull request only needs its own fragments to pass `npm run validate:changes` and `npm run changes:pr`. For each new halt reason or exit code it lists, ask again whether an input that used to succeed now stops. `npm run validate:changes` checks the format, which [`changes/README.md`](changes/README.md) describes in full.

### The pull request check

The required `em-dash` check runs `npm run changes:pr` on every pull request. It compares your branch, from its merge base with the base branch to `HEAD`, and fails when:

- the branch changes the code SKF ships (anything under `skills/`, which the skills CLI installs, or under `tools/cli/`, and `tools/skf-npx-wrapper.js`, which the npm package ships) or `.npmignore`, which decides what the package ships, and has no change fragment of its own;
- a covered item the branch removes (a schema enum value or property, a Ferris menu code, a pipeline alias or a flag), unless the last stable release does not hold it (below), or a tool minimum it raises or gives a tool for the first time, is not named in backticks by a `breaking` fragment on the branch (a tool by its `name`);
- a covered item the branch adds (one of those, a preference key or an exit code), or a tool minimum it lowers or removes, has no `added` or `breaking` fragment on the branch;
- a fragment the branch adds or edits is not valid, or the branch edits, renames or copies a fragment an earlier release shipped.

A fragment on the branch is one it adds. A fragment it edits that no release has shipped yet, such as another pull request's pending one, counts only for the covered items it names in backticks: a follow-up that removes a flag can name it in the pending `breaking` fragment it extends, and then needs no other fragment, but an edit that names none of the branch's covered items never stands in for a fragment of its own.

The last stable release decides which removals need a `breaking` fragment: those of which the diff from the last stable tag to the branch, which the release gate makes too, has a hard finding of the same kind and name, and those of a workflow which that diff holds as renamed. A hard finding which that diff alone shows counts too: main began the removal or the rename, and the branch completes it. (The tag is the last one reachable from the base, or the ref `npm run changes:pr -- --tag <ref>` gives.) Any other removal takes nothing from that release and is listed apart. A flag which the tag's Markdown of its workflow names only outside the flag rows has its own heading there: decide whether it needs a note. A schema value or property counts by its place: it is removed when that place no longer lists it (an enum loosened to a plain `type` counts too) or refuses it, even if the file still names it, and the `breaking` fragment that names it says where it moved. One its place still lists at another pointer, such as behind a `$ref` or in an `anyOf`, is listed for review. The check does not read every keyword: a value beside a branch or part with a `minLength` or a `pattern`, or beside an object branch with no `type`, is listed for review when its pointer changed, and not at all when it did not, although that keyword may refuse it, so look at such a schema yourself. One moved to where the check cannot tell, such as under `then` or behind a `$ref` to another file, counts as removed, and the finding names the keyword. A rename is a removal and an addition: the new name still needs an `added` fragment, and a flag that leaves the flag rows while its workflow's Markdown still names it stays a hard possible rename, until that mention goes or a `breaking` fragment names the old flag, when any flag that Markdown never named before has entered the rows since the last stable release, on this branch or before it on main, whether or not it is the new name (otherwise the old flag is listed for review).

The check reads only the code SKF ships. The package also ships `package.json`, `README.md` and `docs/_internal/STABILITY.md`, and the check asks nothing of a branch that changes only those or other files (`docs/`, the other `tools/*.js` scripts, `test/`, `.github/`). A change a user notices there still takes a fragment, as **When** says above: a user docs change worth announcing takes a `docs` fragment, and a raised `engines.node` floor or a new runtime requirement in `package.json` is `breaking`.

When no user or pipeline can notice any change the branch makes to the code SKF ships, such as a refactor with the same output or a reworded comment, give the reason in one of the branch's commit messages instead of a fragment, on a line of its own (with the other trailers is best). A merge commit on the branch counts too. To add the line to a branch you already pushed, push an empty commit that carries it (`git commit --allow-empty`):

```text
Changelog: none (refactor, the output is unchanged)
```

The reason inside the parentheses is required: `Changelog: none` alone covers nothing, and neither does `Changelog: none (<reason>)` pasted as it is. One such line covers the whole branch, so use it only when nothing the branch changes in the code the package ships is noticeable: a branch that mixes a refactor and a fix still needs a fragment for the fix. The line only stands in for a fragment the first rule asks for. It never covers a covered item the branch removes or adds: those always need their fragment, because the release notes and the version bump come from it.

Run the check before you push. It reads commits, not the working tree, so commit first, and fetch the base branch so the merge base is current:

```bash
git fetch origin
npm run changes:pr
```

It compares with `origin/main` by default (on a pull request, with `origin/<base branch>`); pass `-- --base <ref>` for another base. In a fork, `origin` is your fork, so compare with the upstream repository instead:

```bash
git fetch upstream
npm run changes:pr -- --base upstream/main
```

The released-fragment rule takes the last stable tag reachable from the base, as CI does, so a branch forked before the latest release is still checked against it. On a failure the check prints what is missing and a fragment to fill in (or, when a pending `breaking` fragment already names the item, which one to extend), with the type and scope worked out from what the branch changes, and exits `1`; in CI the same text is in the job summary. The fragment it prints fails `npm run validate:changes` until you rewrite each sentence that starts with "Rewrite this paragraph". It exits `2` when it cannot run, for example when the base branch has not been fetched, or when a shallow clone does not hold the merge base (`git fetch --unshallow origin`). The release workflow's own pull request, from a `release/bot/*` branch of this repository, is exempt: its one commit bumps the version, moves the docs' install commands to a stable release's tag and renders the notes from fragments already merged. A `release/bot/*` branch from a fork, or from a repository the check cannot confirm, is checked like any other.

## The Quality Gate

`npm run quality` must pass before you push. If it fails:

- **Fix the root cause.** Do not `git commit --no-verify`. Do not disable a rule to make the linter shut up. If a hook is wrong, fix the hook in a separate PR.
- **If a Python test gives a different result on your machine than in CI,** run the tests on the Python CI uses (see [Local Setup](#local-setup)), check your `uv` version, and re-run `npm run test:python` from a clean shell.
- **If `docs:validate-drift` fails,** first run `git fetch` in your [oh-my-skills](https://github.com/armelhbobdad/oh-my-skills) clone: the check reads its `origin/main`, which may be old or missing. If it still fails, you either touched a pinned version/commit SHA that no longer resolves there, or you added a library reference the whitelist doesn't cover. Fix the reference; don't relax the validator unless the fix is clearly out of scope.

CI re-runs everything on the PR. A green local run and a red CI run means (a) you have uncommitted files, (b) your Node/uv/Python versions drift from `.nvmrc` / `test:python` / the Python minimum, or (c) the pull request check failed: `npm run changes:pr` is not part of `npm run quality`, so run it after committing. Check all three before filing a CI bug.

## Releasing

Maintainers only — if you're not cutting a release, skip this section.

- **Canonical path:** `.github/workflows/release.yaml`, triggered via GitHub Actions → Run workflow → choose `version_bump` (`alpha` / `beta` / `rc` / `patch` / `minor` / `major`, or `resume` on `main` to finish a cut whose bot PR merged but whose tag, npm publish or GitHub Release is missing: see [Scenario H](docs/_internal/RELEASING.md#scenario-h-bot-pr-merged-but-the-version-was-not-published)). That is the only supported route: OIDC-backed publish, required-reviewer gate on the `release` environment, auto-provenance on the npm tarball.
- **Before dispatch:** run `npm run changes:preview -- --bump <type>` on an up-to-date `main`. The workflow's release gate refuses a `version_bump` below the minimum the preview prints, before anything is committed.

See [docs/\_internal/RELEASING.md](docs/_internal/RELEASING.md) for the full procedure: branch-protection rules, the `release` environment with its required-reviewer gate, npm Trusted Publisher registration, and the [rollback playbook](docs/_internal/RELEASING.md#rollback-playbook).

## Adding a New Workflow Skill

The `skills/skf-*/` directories each follow the same shape:

```
skills/skf-<name>/
  SKILL.md            # frontmatter (name, description, "Use when ..."), stages table
  references/            # one file per step, loaded one-at-a-time by Ferris
  references/         # step-scoped rules, protocols, decision tables
  assets/             # step-scoped templates, schemas, output formats
```

- **Start from an existing skill** with similar shape — `skf-quick-skill` is the simplest, `skf-create-skill` is the reference for the full pipeline.
- **Or scaffold with BMAD tooling:** the `bmad-toolsmith` skill (Smithy, which replaces the retired BMad Builder skills) builds, edits and converts skills interactively; `@Ferris CS` (skf-create-skill) is the content-extraction pattern SKF uses for its own skills in the wild.
- **Frontmatter matters.** `validate:skills` enforces SKILL-01 through STEP-07 (see [`tools/validate-skills.js`](tools/validate-skills.js)): SKILL.md must have `name` + `description`, whose trigger clause follows the SKILL-06 rule that [STABILITY.md](docs/_internal/STABILITY.md) states (Skill Manifest & Frontmatter Contract); step files must not have `name`/`description`; step count must be 2–10; step filenames must match `step-NN-<slug>.md`.
- **Membership.** Every skill folder holds a `bmod.toml` that names its module (`bmod = "bmod-skf"`) and its `source`, with optional `[skill.help]` lines for BMAD's advisor. Copy the one from `skills/skf-quick-skill/` and adapt; the Toolsmith gate checks it with BMAD's `validate_manifests.py`.
- **Knowledge JiT.** If your workflow shares a principle with others, factor it into `skills/bmod-skf/scripts/knowledge/` and load it from the step rather than inlining the rule.
- **Quality review.** Before shipping, ask BMAD v7's Toolsmith (`bmad-toolsmith`) to review the changed skill folder: its review mode writes a report and changes nothing in the skill. On BMAD 7.3.0 it reviews at `medium` unless you name another depth: `medium` runs the craft and structure lenses, `high` adds the cold-consumer, scripts-and-tests and ecosystem-and-evals lenses where they apply, and `low` is a quick two-pass review with no subagents. It replaces BMad Builder's retired `quality-analysis` workflow. With a [Tessl](https://tessl.io) account, `tessl review run <skill-folder>` adds an AI-judge review of the whole skill folder (each fresh review spends Tessl credits); `skills/bmod-skf/scripts/shared/references/tessl-review.md` lists the suggestions SKF does not follow.
- **Register the workflow** in the module record: add its name to `skills` in `skills/bmod-skf/bmod.toml` and to the plugin's `skills` in `.claude-plugin/marketplace.json` (`npm run test:bmod-record` checks that the two agree), add a route to `skills/bmod-skf/help/routing.toml` so BMAD's advisor recommends it, and add it to the `docs/workflows.md` reference table. A skill is renamed or removed only through `skills/bmod-skf/retired.toml`, so `bmad setup` can clean up the old name in a user's project, and a rename or a removal is a `breaking` change.

## Adding Knowledge Fragments

Knowledge lives in [`skills/bmod-skf/scripts/knowledge/`](skills/bmod-skf/scripts/knowledge/) and is loaded just-in-time by workflow steps, never preloaded.

- Keep each file single-concern: zero-hallucination, confidence-tiers, provenance-tracking, version-paths, etc.
- Add the new file to the **Knowledge Map** table in [`skills/bmod-skf/scripts/knowledge/overview.md`](skills/bmod-skf/scripts/knowledge/overview.md) with its purpose and the workflow codes (CS, QS, US, ...) that consume it.
- Reference it from the step that needs it with a `Load:` directive (see any `references/step-*.md` for the pattern).
- If the principle cuts across ≥2 workflows, it belongs in `knowledge/`. If it's step-scoped, it belongs in the workflow's `references/` instead.

Forger-sidecar (`skills/bmod-skf/scripts/forger/`) is Ferris's own memory: `preferences.yaml` and `forge-tier.yaml`. Changes here should be rare and tied to a real behavioural change in a workflow.

## Reporting Bugs

- **Normal bugs:** open a GitHub issue with a reproducer: input (URL / package / brief), SKF version (`npx bmad-module-skill-forge@14 status` prints it), capability tier Ferris reported at setup, the error or wrong output, and what you expected. The bug-report template in [`.github/ISSUE_TEMPLATE/`](.github/ISSUE_TEMPLATE/) prompts you for the rest.
- **Workflow friction:** every SKF workflow ends with a health-check reflection step that can file a GitHub issue on your behalf. Reports are **auto-deduped by fingerprint**: the [`.github/workflows/health-check-dedup.yaml`](.github/workflows/health-check-dedup.yaml) Action extracts the `fp-XXXXXXX` label on a new issue, finds the earliest open issue numbered below it with the same fingerprint, comments "duplicate of #N", upvotes that canonical issue to preserve the signal count, and closes the duplicate. A report filed without labels (its reporter has no push access, so the health check filed it again without `--label`, or a template filing whose labels were dropped) is labelled first, from its `[health-check][{severity}][{fp}]` title or else from its `## Fingerprint` and `## Severity` sections. Only `opened` and the labels it reads (`health-check`, `fp-*`) start it, so a triage label never re-closes a reopened duplicate; the Action's header comment gives the rules. Re-reporting is safe. If you skipped the terminal step in-session, ask Ferris: `@Ferris please run the workflow health check for this session`.
- **What the health check sends, and when.** It drafts each finding's issue body under `{forge_data_folder}/improvement-queue/bodies/` and shows the drafts at its review gate, which names the repository it files on: **[Y]** files the bug findings, **[A]** every finding. Evidence cites only SKF's own files, and `skf-health-check-seen.py check-draft` refuses a draft that names the project's folder or the home folder before anything is posted. `skf-health-check-seen.py settings` reads `health_check_repo` and `health_check_autosubmit`. A headless run queues every finding unless `health_check_autosubmit = true` is set under `[modules.skf]` in `_bmad/custom/config.toml` (or `config.user.toml`), and then files bug findings only; `health_check_repo = ""` there turns the check off (see [docs/workflows.md](docs/workflows.md#turning-it-off)), which keeps a development checkout from filing at all. A queued finding is its draft, with no frontmatter, saved as `hc-<workflow>-<UTC time>.md` by `skf-health-check-seen.py queue`, which prints the `gh` commands that submit it. [docs/workflows.md](docs/workflows.md#terminal-step-health-check) gives the `gh` allow rules a headless run needs.
- **A finding about the health check itself.** A defect in `skills/bmod-skf/scripts/shared/health-check.md` or in `health-check-findings.md` beside it (the half a run loads only when it has a finding), in their helper or in a `gh` command they run takes the workflow `health-check` and the step file `skills/bmod-skf/scripts/shared/health-check.md`, for both files: the helper's `fingerprint` call is given `health-check` as its workflow and `shared/health-check.md` as its step file, with the severity and a names file on stdin as for any finding. The step never files one: it queues it, at most one per run, so the run's last step never posts a report about itself. Review such a queue file before you submit it with the commands it was listed with.
- **Closing out a health-check finding.** The reporter's machine keeps a global seen-cache at `$HOME/.skf/health-check-seen.json` that stops the same fingerprint being re-reported. Once a finding is fixed, that entry must stop suppressing, or a later **regression** of the same defect is silently swallowed — the one report the loop most needs to surface. Two mechanisms, in the order they actually fire:
  - **Close the issue as completed, and nothing else is required.** The health check reads the issue's own `state` and `stateReason`, and treats `CLOSED/COMPLETED` (or a `MERGED` PR link) as a regression trigger on the next sighting. Issue state is shared, so this works for every reporter, on every machine, with no action on their part. Closing as *not planned* deliberately does not count: that is how the dedup Action closes duplicates and how a wontfix is closed, neither of which is a fix.
  - **Only when there is no issue to close** (a finding that was only ever queued locally, or one whose issue the health check cannot read), record the fix in your own cache with the helper, never by hand, the fingerprint being the one the finding records:

    ```bash
    uv run skills/bmod-skf/scripts/skf-health-check-seen.py record \
      --fp fp-XXXXXXX --action resolved \
      --issue-url "<the fixing issue's or pull request's https:// URL, or empty>" --date YYYY-MM-DD
    ```

    It takes the cache's lock and replaces any record under that fingerprint; `--date` is the fix's date, which the regression's opening line names. This is machine-local, so it clears the suppression for you and nobody else. Prefer deleting nothing: `resolved` keeps the record that the defect was once seen, which is what lets the next sighting be reported as a regression rather than as a first sighting.

- **The fixture shared with UltraCode Goal.** `test/fixtures/health-check-shared.json` pins what `skf-health-check-seen.py` shares with UltraCode Goal's `health_check_fp.py`: the golden fingerprints, the defect-key and section-slug rules, the seen verdicts with their opening lines, and the record rules. It is byte-identical in both repositories, and each runs every row through its own helper (`test/test-skf-health-check-shared-fixture.py` here). A change to it, or to a rule it pins, is one pull request per repository: make the same edit, byte for byte, in both copies, and set `FIXTURE_SHA256` in both adapters to the new file's sha256. The pin catches an accidental edit only, since a deliberate one updates it. The [drift job](.github/workflows/health-check-fixture-drift.yaml) compares this copy with the one on UltraCode Goal's `main` every day; run it on demand with `gh workflow run health-check-fixture-drift.yaml`. It is red between the merges of the two pull requests, as expected, and turns green once both are merged.

- **Provenance failures are bugs.** If an `[AST:...]` citation in a skill that Create Skill compiled from a remote repository doesn't resolve to the claimed line at the claimed commit, please file it: that's the whole deal breaking. For a skill compiled from a local folder, first check that the folder held no uncommitted changes, since nothing in the skill says that it did.

## What We Don't Accept

- **Features that fork core BMAD conventions.** SKF is a module; it follows the framework. If your idea needs BMAD to behave differently, take it upstream to [bmad-code-org/BMAD-METHOD](https://github.com/bmad-code-org/BMAD-METHOD) first.
- **Tests that mock the database / the real extraction pipeline.** SKF's validation is meaningful because it runs against real extraction output and real oh-my-skills skills. Mocks that hide that contract don't buy us anything.
- **Changes that bypass `npm run quality`** — skipping hooks, excluding files from linters, loosening a validator to make a PR green. Fix the underlying issue instead.
- **Documentation that duplicates external canonical sources.** Link out to [docs.bmad-method.org](https://docs.bmad-method.org), [agentskills.io](https://agentskills.io), tool docs, etc., rather than restating them. SKF docs are for what's unique to SKF.
- **Emoji in source files and docs.** Project standard. (Badges and contributor avatars in the README are the exceptions.)
- **Drive-by reformats.** Please don't reflow whole files or rename things you didn't touch.

## Code of Conduct and License

By participating, you agree to the [Code of Conduct](.github/CODE_OF_CONDUCT.md). Be decent; assume good faith; disagree with the argument, not the person.

Contributions are licensed under the project's [MIT License](LICENSE).

## Acknowledgement

SKF is maintained in spare hours. Good issues, small focused PRs, and willingness to iterate on review are the most useful things you can send. If SKF saved you an afternoon, a ⭐ or a [coffee](https://buymeacoffee.com/armelhbobdad) keeps the forge lit.
