/**
 * SKF Status Command
 * Reports which Skill Forge the project holds (13 or later from the skills
 * CLI, 12 or earlier from the npm installer, both, or none), the record
 * version, the [modules.skf] config, the forge tier, the tools installed now
 * against the installed tool-requirements.yaml, and the files of Skill Forge
 * 12 or earlier that migrate would move (its own plan of the moves, which
 * only reads), with any detect signal of migration-1.toml that plan leaves. When _bmad/skf/ or its
 * scripts/ cannot be read, it names the path and gives the error's fix as the
 * next step, as migrate refuses and setup can fail until then. It changes nothing.
 */

const path = require('node:path');
const chalk = require('chalk');
const fs = require('fs-extra');
const yaml = require('js-yaml');
const { readManifest } = require('../lib/manifest');
const { planMoves } = require('../lib/migrate');
const { resolveProjectFolder } = require('../lib/project-folders');
const {
  CONFIG_LAYERS,
  V12_CONFIG,
  V12_MODULE_DIR,
  V13_PREFLIGHT,
  isUnfilled,
  isUnusable,
  posix,
  readProjectState,
  unreadableModuleText,
} = require('../lib/project-state');
const { findPython, readTomlFiles, resolveConfig } = require('../lib/python');
const { commands } = require('../lib/steps');
const { startToolCheck } = require('../lib/tool-check');
const { MODULE_CODE, MODULE_DEFAULTS } = require('../lib/v13-defaults');

const amber = chalk.hex('#F59E0B');
/** The user's own config layer: migrate writes under it, so a value there is theirs to fix. */
const USER_LAYER = CONFIG_LAYERS[2];

async function readYaml(file) {
  try {
    const data = yaml.load(await fs.readFile(file, 'utf8'));
    return data && typeof data === 'object' ? data : {};
  } catch {
    return null;
  }
}

/** The [modules.skf] keys _bmad/custom/config.user.toml sets, or [] when it sets none or cannot be read. */
function userLayerKeys(python, root) {
  const file = path.join(root, USER_LAYER);
  try {
    const table = readTomlFiles(python, [file])[file]?.data?.modules?.[MODULE_CODE];
    return table && typeof table === 'object' && !Array.isArray(table) ? Object.keys(table) : [];
  } catch {
    return [];
  }
}

/**
 * The project's status. `resolve` (default true) reads [modules.skf] through
 * the project's resolve_config.py when Python 3.11 or later is there, and,
 * when a value it reads is one Skill Forge 13 cannot use, which keys
 * _bmad/custom/config.user.toml sets (`userKeys`).
 */
async function getStatus(projectDir, { resolve = true, homeDir } = {}) {
  const root = path.resolve(projectDir);
  const state = await readProjectState(root, homeDir === undefined ? {} : { homeDir });

  let config = null;
  let configError = null;
  let userKeys = [];
  if (resolve && state.resolver && state.moduleTableIn.length > 0) {
    const python = findPython();
    if (python) {
      const resolved = resolveConfig(python, root, [`modules.${MODULE_CODE}`]);
      if (resolved.ok) {
        config = resolved.data[`modules.${MODULE_CODE}`] || {};
        const unusable = Object.keys(MODULE_DEFAULTS).some((key) => key in config && isUnusable(key, config[key]));
        if (unusable && state.moduleTableIn.includes(posix(USER_LAYER))) userKeys = userLayerKeys(python, root);
      } else {
        configError = resolved.error.split('\n')[0];
      }
    } else {
      configError = 'Python 3.11 or later was not found, so the values were not read';
    }
  }

  const v12Config = state.v12 ? await readYaml(path.join(root, V12_CONFIG)) : null;
  const manifest = state.v12 || state.v12Leftovers ? await readManifest(root) : null;
  let v12Version = manifest?.version ?? null;
  if (!v12Version) v12Version = (await fs.readFile(path.join(root, V12_MODULE_DIR, 'VERSION'), 'utf8').catch(() => '')).trim() || null;

  // The sidecar the workflows read: [modules.skf] first, then SKF 12's config, then the default. An
  // empty value is no folder (the workflows halt on it), and BMAD v6's unfilled "{project-root}/{value}"
  // template is no value, so each falls through.
  const given = (value) => (isUnusable('sidecar_path', value) ? null : value);
  const sidecarValue = given(config?.sidecar_path) || given(v12Config?.sidecar_path) || MODULE_DEFAULTS.sidecar_path;
  const sidecarDir = resolveProjectFolder(root, sidecarValue);
  const forgeTier = await readYaml(path.join(sidecarDir, 'forge-tier.yaml'));

  // What migrate would move, then each detect signal it would leave in place. A _bmad/skf/ that cannot be read plans
  // none of its entries, and its signals are left out: what it holds is not known, and migrate refuses until it can
  // be read.
  const planned = state.v12 || state.v12Leftovers ? await planMoves(root, manifest) : { moves: [], warnings: [], unlisted: null };
  const unreadable = state.moduleUnreadable ?? planned.unlisted ?? null;
  const { moves } = planned;
  const leftovers = moves.map((move) => `${move.path}${move.type === 'folder' ? '/' : ''}`);
  const covered = (signal) => moves.some((move) => signal === move.path || signal.startsWith(`${move.path}/`));
  const inModule = (signal) => signal.startsWith(`${posix(V12_MODULE_DIR)}/`);
  // A signal in a shared/ or knowledge/ folder with no copy of Skill Forge's files to compare it with names the folder:
  // migrate cannot tell which of its files Skill Forge installed, so it leaves it.
  const unreferenced = [];
  for (const signal of state.v12Signals.filter((signal) => !covered(signal) && !(unreadable && inModule(signal)))) {
    const folder = (planned.unreferenced ?? []).find((entry) => signal.startsWith(`${entry}/`));
    if (!folder) {
      leftovers.push(signal);
    } else if (!unreferenced.includes(`${folder}/`)) {
      unreferenced.push(`${folder}/`);
      leftovers.push(`${folder}/`);
    }
  }

  return {
    projectDir: root,
    kind: state.v13 ? (state.v12 ? 'both' : 'v13') : state.v12 ? 'v12' : 'none',
    state,
    config,
    configError,
    userKeys,
    v12: state.v12 ? { version: v12Version, ides: manifest?.ides ?? v12Config?.ides ?? [], config: v12Config } : null,
    sidecar: { path: path.relative(root, sidecarDir).split(path.sep).join('/') || '.', exists: await fs.pathExists(sidecarDir) },
    tier: forgeTier?.tier ?? null,
    tierDetectedAt: forgeTier?.tier_detected_at ?? null,
    leftovers,
    unreferenced,
    warnings: planned.warnings,
    // Where reading _bmad/skf/ stopped ({ path, code }, the code EACCES, for one), or null.
    unreadable,
  };
}

function label(text) {
  return `    ${text.padEnd(14)}`;
}

/**
 * The next step toward a Skill Forge 13 setup: "bmad setup skf" only once Skill
 * Forge 13 is installed in a BMAD v7 project, and _bmad/skf/, where it
 * installs its scripts, can be read (`unreadable` holds the path that cannot
 * and the error's code). A BMAD v6 project needs BMAD v7 first (or stays on
 * Skill Forge 12), and a project without Skill Forge 13 installs it first:
 * install prints the steps for both.
 */
function setupAdvice(state, unreadable) {
  if (unreadable) return `first fix ${unreadable.path} (${unreadable.code}), as the files section below says`;
  if (state.v13 && !state.v6Only) return 'ask the bmad skill to run "bmad setup skf"';
  const install = commands().helperInstall;
  return state.v6Only
    ? `Skill Forge 13 or later needs BMAD v7: ${install} prints the steps (or to stay on Skill Forge 12)`
    : `install Skill Forge 13 or later first: ${install} prints the steps`;
}

function statusLines(status) {
  const { state } = status;
  const lines = [chalk.white.bold('  Installation')];
  const kinds = {
    v13: chalk.green('Skill Forge 13 or later (skills CLI)'),
    // The npm installer's footprint is the same from 10.x to 12.x, and migrate moves it the same way.
    v12: chalk.yellow(state.v6Install?.customSkf ? 'Skill Forge 12 (BMAD v6 custom module)' : 'Skill Forge 12 or earlier (npm installer)'),
    both: chalk.yellow('Skill Forge 13 or later (skills CLI), with files of Skill Forge 12 or earlier left'),
    none: chalk.dim('not installed'),
  };
  lines.push(`${label('State:')}${kinds[status.kind]}`);
  for (const record of state.records)
    lines.push(`${label('Record:')}${record.path} ${chalk.dim(`(version ${record.version ?? 'unknown'})`)}`);
  if (status.v12) {
    // Named by the major it records (SKF 10 for 10.0.0), as the install can be older than 12.
    const major = /^v?(\d+)(?:\.|$)/.exec(String(status.v12.version ?? '').trim())?.[1];
    lines.push(
      `${label(major ? `SKF ${major}:` : 'Old SKF:')}${status.v12.version ? `v${status.v12.version}` : 'version unknown'}${status.v12.ides.length > 0 ? chalk.dim(`, for ${status.v12.ides.join(', ')}`) : ''}`,
    );
  }
  const bmad = state.v7Markers.length > 0 ? chalk.green('v7') : state.v6Manifest ? chalk.yellow('v6') : chalk.dim('not found');
  lines.push(
    `${label('BMAD:')}${bmad}${state.bmadSkill.length > 0 ? chalk.dim(` (bmad skill: ${state.bmadSkill[0]})`) : ''}`,
    '',
    chalk.white.bold(`  Config [modules.${MODULE_CODE}]`),
  );
  if (state.moduleTableIn.length === 0) {
    const setUpNext = state.v13 && !state.v6Only;
    lines.push(
      `    ${setUpNext ? chalk.yellow('missing') : chalk.dim('missing')}${setUpNext ? chalk.dim(`: ${setupAdvice(state, status.unreadable)}`) : ''}`,
    );
  } else {
    lines.push(`${label('In:')}${state.moduleTableIn.join(', ')}`);
    if (!state.setUp && state.preflightUnreadable) {
      // The scripts may be there: the path out of reach is what to fix, not the setup.
      const { path: at, code } = state.preflightUnreadable;
      lines.push(
        `    ${chalk.yellow('not known')}${chalk.dim(`: ${posix(V13_PREFLIGHT)} could not be checked, as ${at} could not be read (${code})`)}`,
      );
    } else if (!state.setUp) {
      // Looked for and missing, which a _bmad/skf/ that can be searched but not listed tells too: then it is the first fix.
      lines.push(
        `    ${chalk.yellow('not set up')}${chalk.dim(`: no ${posix(V13_PREFLIGHT)} (BMAD v6 can write this table for Skill Forge 12); ${setupAdvice(state, status.unreadable)}`)}`,
      );
    }
    if (status.config) {
      // One column for every key, the longest (snippet_skill_root_override:) included, with two spaces after it.
      const width = Math.max(...Object.keys(MODULE_DEFAULTS).map((key) => key.length + 1)) + 2;
      const unusable = [];
      for (const key of Object.keys(MODULE_DEFAULTS)) {
        if (!(key in status.config)) continue;
        const why = isUnfilled(status.config[key]) ? 'a template BMAD v6 left unfilled' : 'a value Skill Forge 13 or later cannot use';
        const mark = isUnusable(key, status.config[key]) ? chalk.dim(`  (${why}: read as unset)`) : '';
        if (mark !== '') unusable.push(key);
        lines.push(`    ${`${key}:`.padEnd(width)}${JSON.stringify(status.config[key])}${mark}`);
      }
      // bmad setup keeps an existing value, so migrate is what replaces it, but not in the user's own layer, which sits
      // above the one it writes, and not while _bmad/skf/ cannot be read, which migrate refuses.
      if (unusable.length > 0 && state.setUp && !status.unreadable) {
        const mine = unusable.filter((key) => status.userKeys.includes(key));
        if (mine.length < unusable.length)
          lines.push(
            chalk.dim(
              `    Run ${commands().migrateByHand}: it replaces each such value with the Skill Forge 12 value when that one is usable, else with the default.`,
            ),
          );
        if (mine.length > 0)
          lines.push(
            chalk.dim(
              `    Set ${mine.join(', ')} yourself in ${posix(USER_LAYER)}: migrate does not write that file, so it cannot replace a value there.`,
            ),
          );
      }
    } else if (status.configError) {
      lines.push(chalk.dim(`    values not read: ${status.configError}`));
    }
  }
  lines.push('', chalk.white.bold('  Forge Tier'));
  if (status.tier) {
    lines.push(`${label('Tier:')}${amber(status.tier)}${status.tierDetectedAt ? chalk.dim(` (detected ${status.tierDetectedAt})`) : ''}`);
  } else {
    lines.push(chalk.dim(`    Not detected yet: run ${status.kind === 'v12' ? '@Ferris SF' : '/skf-init-forge (Ferris menu SF)'}`));
  }
  lines.push(`${label('Sidecar:')}${status.sidecar.path}/ ${status.sidecar.exists ? chalk.green('present') : chalk.yellow('missing')}`, '');
  return lines;
}

function leftoverLines(status) {
  const warnings = status.warnings ?? [];
  if (status.leftovers.length === 0 && warnings.length === 0 && !status.unreadable) return [];
  const c = commands();
  const lines = [chalk.white.bold('  Files of Skill Forge 12 or earlier'), ...status.leftovers.map((entry) => `    ${entry}`)];
  for (const warning of warnings) lines.push(chalk.yellow(`    Warning: ${warning}`));
  const unreferenced = status.unreferenced ?? [];
  if (unreferenced.length > 0 && !status.unreadable)
    lines.push(
      chalk.dim(
        `    migrate has no copy of the files Skill Forge installed in ${unreferenced.join(', ')} to compare with, so it leaves ${unreferenced.length > 1 ? 'those folders' : 'that folder'}: move or delete ${unreferenced.length > 1 ? 'each' : 'it'} yourself if it holds nothing of yours.`,
      ),
    );
  // The next step: the error's fix when _bmad/skf/ cannot be read (setup and migrate cannot go on until then), else
  // migrate when there is something listed to move.
  if (status.unreadable) {
    lines.push(chalk.yellow(`    ${unreadableModuleText(status.unreadable, c.helperStatus)}`));
  } else if (status.leftovers.length > 0 && status.kind === 'both' && !status.state.v6Only) {
    if (status.leftovers.some((entry) => !unreferenced.includes(entry)))
      lines.push(
        chalk.dim(
          status.state.setUp
            ? `    Move them into a backup: ${c.migrateByHand}`
            : `    Ask the bmad skill to run "bmad setup skf", then run ${c.migrateByHand}`,
        ),
      );
  } else if (status.leftovers.length > 0) {
    lines.push(chalk.dim(`    ${c.helperInstall} prints the steps to Skill Forge 13 or later (or to stay on 12 in a BMAD v6 project).`));
  }
  lines.push('');
  return lines;
}

module.exports = {
  command: 'status',
  description: 'Show which Skill Forge the project holds, its config, tier, tools and Skill Forge 12 leftovers',
  options: [],
  getStatus,
  statusLines,
  // Returns rather than exiting, so skf-cli.js prints the update notice after
  // it; a failure sets process.exitCode.
  action: async () => {
    const projectDir = process.cwd();
    // The probes run while the status is read.
    const printToolReport = startToolCheck({ projectDir });
    try {
      const version = require('../../../package.json').version;
      const status = await getStatus(projectDir);
      console.log('');
      console.log(chalk.hex('#F59E0B').bold('  Skill Forge: Status'));
      console.log(chalk.dim(`  this package: v${version}`));
      console.log('');
      for (const line of statusLines(status)) console.log(line);
      await printToolReport();
      for (const line of leftoverLines(status)) console.log(line);
    } catch (error) {
      // No report follows: stop the probes still running, so none outlives the exit.
      printToolReport.stop();
      console.error(chalk.red('\nFailed to read status:'), error.message);
      process.exitCode = 1;
    }
  },
};
