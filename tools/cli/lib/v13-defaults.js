/**
 * SKF 13 module defaults, as skills/bmod-skf/bmod.toml declares them.
 *
 * This file duplicates bmod.toml on purpose: the npm package ships the CLI
 * alone, without the record. test/test-installation-components.js holds the
 * values here to the design's, and to bmod.toml once the record exists, so
 * change the two together.
 *
 * `bmad setup skf` writes the answers to CONFIG_QUESTIONS into
 * `_bmad/config.toml [modules.skf]`; the CONFIG_DEFAULTS are the record's
 * `[bmod.config_defaults]`, the lowest layer resolve_config.py reads.
 */

/** The module code: `[modules.skf]`, `_bmad/skf/`, the record `bmod-skf`. */
const MODULE_CODE = 'skf';

/** The record folder the skills CLI installs beside the member skills. */
const RECORD_FOLDER = `bmod-${MODULE_CODE}`;

/** Where the skills CLI and `bmad setup` find newer versions. */
const UPDATE_SOURCE = 'github:armelhbobdad/bmad-module-skill-forge/skills';

/** The GitHub repository the install commands name. */
const REPOSITORY = 'armelhbobdad/bmad-module-skill-forge';

/**
 * The `bmad` skill SKF 13 requires (`[bmod] required_skills`): the oldest
 * release SKF accepts. Raising it is breaking (docs/_internal/STABILITY.md).
 */
const REQUIRED_BMAD = Object.freeze({
  skill: 'bmad',
  version: '7.2.1',
  source: 'github:bmad-code-org/BMAD-METHOD/skills/core-tools',
});

/**
 * The BMAD core-tools release the install steps add (`#v<release>`), which
 * bmod.toml does not hold: the newest release test/e2e/v7_e2e.py runs on,
 * never older than REQUIRED_BMAD.version. Moving it changes what a new
 * project gets, not what SKF accepts. The skills CLI commands in the docs that
 * add the core tools name it too, and no page names another release of them to
 * add (test/test-skf-user-docs.py); `npx bmad-method@7 install` names none and
 * takes the default branch. .github/workflows/v7-e2e.yaml runs on it
 * (test/test-v7-e2e-pins.py).
 */
const CORE_TOOLS_RELEASE = '7.3.0';

/** `[[bmod.config_questions]]`: key and default answer. */
const CONFIG_QUESTIONS = Object.freeze({
  skills_output_folder: '{project-root}/skills',
  forge_data_folder: '{project-root}/forge-data',
});

/**
 * `[bmod.config_defaults]`: the keys setup never asks about. The first three
 * are design A2's; `ides` (export-skill's context files and orphan check, the
 * list SKF 12's installer wrote) and `snippet_skill_root_override` (drop,
 * rename and export; empty when unset) are read from [modules.skf] too.
 */
const CONFIG_DEFAULTS = Object.freeze({
  sidecar_path: '{project-root}/_bmad/_memory/forger-sidecar',
  health_check_repo: 'armelhbobdad/bmad-module-skill-forge',
  health_check_autosubmit: false,
  ides: Object.freeze(['claude-code']),
  snippet_skill_root_override: '',
});

/** Every `modules.skf.*` key with its default, questions first. */
const MODULE_DEFAULTS = Object.freeze({ ...CONFIG_QUESTIONS, ...CONFIG_DEFAULTS });

/** The keys whose value is a folder: `{project-root}/x`, a path relative to the project, or an absolute path. */
const FOLDER_KEYS = Object.freeze(['skills_output_folder', 'forge_data_folder', 'sidecar_path']);

/** The keys whose value is a list of strings. */
const LIST_KEYS = Object.freeze(['ides']);

module.exports = {
  CONFIG_DEFAULTS,
  CONFIG_QUESTIONS,
  CORE_TOOLS_RELEASE,
  FOLDER_KEYS,
  LIST_KEYS,
  MODULE_CODE,
  MODULE_DEFAULTS,
  RECORD_FOLDER,
  REPOSITORY,
  REQUIRED_BMAD,
  UPDATE_SOURCE,
};
