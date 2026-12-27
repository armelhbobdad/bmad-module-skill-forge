/**
 * SKF Migrate Command
 * Converts a Skill Forge 12 install once Skill Forge 13 is installed and set
 * up (see lib/migrate.js for the steps). --dry-run prints the plan and
 * changes nothing; --yes applies it without asking; --json prints one JSON
 * object instead of text. Without --yes, a terminal asks before anything
 * changes, and a run with no terminal changes nothing and exits 1.
 *
 * Statuses (--json `status`): refused, nothing-to-do, leftovers (nothing to
 * move, but a detect signal of migration-1.toml is left: a file that differs
 * from what SKF 12 installed, or a shared/ or knowledge/ folder with no copy
 * of SKF's files to compare it with, named in `leftovers`), config-error (nothing to
 * migrate, but skf-preflight.py --config-only halts, as `preflight` says, so
 * no SKF 13 workflow can start), planned (--dry-run), needs-yes, cancelled,
 * failed and migrated.
 *
 * Exit codes: 0 when the plan is applied with every check passing, printed
 * (--dry-run), declined or empty; 1 when migrate refuses (a BMAD v6 project,
 * SKF 13 not set up, a _bmad/skf/ it cannot read, no Python 3.11, a config
 * layer that does not parse),
 * finds only leftovers or a config SKF 13 cannot start with, cannot apply
 * without --yes, fails, or applies the plan and a check fails (the JSON
 * still says migrated, with its `checks`).
 *
 * The backup folder is named for the minute migrate applies the plan. A plan
 * that is not applied in the same run (--dry-run, needs-yes) names it as the
 * pattern .skf-v12-backup-<YYYYMMDD-HHMM>, so a later --yes does not appear
 * to write to another folder than the one shown.
 */

const path = require('node:path');
const chalk = require('chalk');
const { BACKUP_PREFIX, MigrateRefusal, REPORT_FILE, applyMigration, planMigration } = require('../lib/migrate');
const { guideOptions } = require('../lib/prompts');
const { describe } = require('../lib/python');
const { KIRO, UNIVERSAL_FOLDER, agentChoice } = require('../lib/skills-cli');
const { addAgainCommand, nodeNote, reviewNote } = require('../lib/steps');

const brand = { amber: chalk.hex('#F59E0B'), gold: chalk.hex('#FBBF24') };
/** The backup folder as a plan that is not applied in this run names it. */
const BACKUP_PATTERN = `${BACKUP_PREFIX}<YYYYMMDD-HHMM>`;

/**
 * The plan as text lines. `preview`: the plan is not applied in this run, so
 * the backup folder is named as its pattern.
 */
function planLines(plan, { preview = false } = {}) {
  const backup = preview && plan.backup ? BACKUP_PATTERN : plan.backup;
  const lines = [];
  if (plan.nothingToDo) {
    lines.push(chalk.green('Nothing to do: no Skill Forge 12 files or settings are left in this project.'));
    for (const warning of plan.warnings) lines.push(chalk.yellow(`Warning: ${warning}`));
    return lines;
  }
  if (plan.preflight && !plan.preflight.ok) {
    lines.push(
      chalk.yellow('Nothing left to migrate, but Skill Forge 13 or later cannot start: skf-preflight.py --config-only halts with'),
      chalk.yellow(`  ${plan.preflight.code ?? plan.preflight.status}: ${plan.preflight.error}`),
    );
    for (const note of plan.notes) lines.push(chalk.dim(`Note: ${note}`));
    for (const warning of plan.warnings) lines.push(chalk.yellow(`Warning: ${warning}`));
    return lines;
  }
  if (plan.leftovers.length > 0) {
    // A folder with nothing to compare it with has its own reason: its files' bytes were never compared.
    const unreferenced = plan.unreferenced ?? [];
    const differ = plan.leftovers.some((entry) => !unreferenced.includes(entry));
    lines.push(
      chalk.yellow('Nothing left to move, but these Skill Forge 12 files are still here:'),
      ...plan.leftovers.map((entry) => chalk.yellow(`  ${entry}`)),
    );
    if (differ)
      lines.push(
        chalk.dim(
          `${unreferenced.length > 0 ? 'The bytes of the other files listed' : 'Their bytes'} differ from what Skill Forge 12 installed (an edited copy, or one an older SKF 12 left), so migrate leaves them.`,
        ),
      );
    if (unreferenced.length > 0)
      lines.push(
        chalk.dim(
          `migrate has no copy of the files Skill Forge installed in ${unreferenced.join(', ')} to compare with, so it leaves ${unreferenced.length > 1 ? 'those folders' : 'that folder'}: move or delete ${unreferenced.length > 1 ? 'each' : 'it'} yourself if it holds nothing of yours.`,
        ),
      );
    lines.push(
      chalk.dim(
        `${differ ? 'Move each aside or delete it yourself; until' : 'Until'} none is left, bmad migrate skf keeps offering this migration.`,
      ),
    );
    for (const warning of plan.warnings) lines.push(chalk.yellow(`Warning: ${warning}`));
    return lines;
  }
  if (backup) {
    const named = preview ? 'named for the minute the plan is applied; ' : '';
    lines.push(`Backup folder: ${brand.gold(`${backup}/`)} ${chalk.dim(`(${named}holds a .gitignore of *, so git ignores it)`)}`);
  }
  // A Skill Forge 12 value restored, and a value Skill Forge 13 cannot use replaced with its default, are two kinds of write.
  const restored = plan.restores.filter((restore) => restore.source !== 'default');
  const replaced = plan.restores.filter((restore) => restore.source === 'default');
  if (restored.length > 0) {
    lines.push('', `Restore these Skill Forge 12 settings under [modules.skf] in ${plan.configFile}:`);
    for (const restore of restored) {
      const now = restore.unusable ? 'which Skill Forge 13 or later cannot use' : 'the default';
      lines.push(`  ${restore.key} = ${JSON.stringify(restore.value)}  ${chalk.dim(`(now ${JSON.stringify(restore.effective)}, ${now})`)}`);
    }
  } else {
    // Said even when nothing is restored, so the plan shows the settings were compared, or why they were not.
    const settings = {
      read: `Settings: none to restore. Every Skill Forge 12 value already matches [modules.skf]${plan.notes.length > 0 ? ', or a note below says why it stays' : ''}.`,
      none: 'Settings: none to restore, as there is no Skill Forge 12 _bmad/skf/config.yaml to read.',
      unreadable: "Settings: none restored, as Skill Forge 12's _bmad/skf/config.yaml could not be read: see the warning below.",
      unparsable: "Settings: none restored, as Skill Forge 12's _bmad/skf/config.yaml does not parse: see the warning below.",
    };
    lines.push('', settings[plan.v12Config] ?? settings.none);
  }
  if (replaced.length > 0) {
    lines.push('', `Replace these values Skill Forge 13 or later cannot use with its defaults, under [modules.skf] in ${plan.configFile}:`);
    for (const restore of replaced) {
      lines.push(`  ${restore.key} = ${JSON.stringify(restore.value)}  ${chalk.dim(`(now ${JSON.stringify(restore.effective)})`)}`);
    }
  }
  if (plan.moves.length > 0) {
    lines.push('', `Move into ${backup}/ (same path inside it):`);
    for (const move of plan.moves) lines.push(`  ${move.path}${move.type === 'folder' ? '/' : ''}`);
  }
  if (plan.gitignore.add) lines.push('', `Add ${plan.gitignore.entry} to .gitignore, so the sidecar (${plan.sidecar}/) stays out of git.`);
  if (plan.sidecar)
    lines.push('', chalk.dim(`Kept: the sidecar ${plan.sidecar}/, _bmad/skf/scripts/, your output folders and every other file.`));
  if (plan.kept.length > 0) {
    lines.push('', 'Left in place, not files Skill Forge 12 installed:');
    for (const entry of plan.kept) lines.push(`  ${entry}`);
  }
  for (const note of plan.notes) lines.push(chalk.dim(`Note: ${note}`));
  for (const warning of plan.warnings) lines.push(chalk.yellow(`Warning: ${warning}`));
  return lines;
}

/**
 * The warnings for IDEs that are left with no Skill Forge 13 skills, with the
 * command that adds Skill Forge 13 at the installed record's version, or at
 * this helper's `version` when no record gives one, and what to know before
 * running it. The command has -p wherever Skill Forge is installed: the
 * folders of the IDEs are the project's, so it runs from the project folder.
 * It names the IDEs it serves, and which to pick if the skills CLI lists them:
 * what it lists depends on the agents it detects (agentChoice). A line follows
 * for the IDEs it includes by itself, for Kiro and for those it cannot serve,
 * and there is no command when it can do nothing for any of them.
 */
function agentLines(plan, version) {
  if (plan.agentsLeft.length === 0) return [];
  const at = plan.installedVersion ?? version;
  const lines = [
    chalk.yellow('These IDEs had Skill Forge 12 and have no skills of Skill Forge 13 or later in their skills folder:'),
    ...plan.agentsLeft.map((agent) => chalk.yellow(`  ${agent.name} (${agent.folder}/)`)),
  ];
  const kiro = plan.agentsLeft.some((agent) => agent.ide === KIRO);
  const kiroThere = kiro && plan.universalScopes.length > 0;
  const names = (...choices) =>
    plan.agentsLeft
      .filter((agent) => choices.includes(agentChoice(agent.ide)) && !(kiroThere && agent.ide === KIRO))
      .map((agent) => agent.name);
  const [picked, included, unknown, served] = [names('pick'), names('included'), names('unknown'), names('pick', 'included')];
  const command = served.length > 0;
  if (command) {
    const pick =
      picked.length > 0 ? `, and pick ${nameList(picked)} if the skills CLI lists ${picked.length === 1 ? 'it' : 'them'} to pick` : '';
    lines.push(
      chalk.dim(
        `Run ${addAgainCommand(at, 'project')} from the project folder to install Skill Forge ${at} for ${nameList(served)}${pick}.`,
      ),
    );
  }
  if (included.length > 0) {
    const them = included.length === 1 ? included[0] : 'them';
    lines.push(
      chalk.dim(
        `For ${nameList(included)}, Skill Forge goes into the project's ${UNIVERSAL_FOLDER}/: the skills CLI includes ${them} without asking, unless it lists ${them} to pick.`,
      ),
    );
  }
  if (kiroThere) {
    const where = plan.universalScopes.map((scope) => (scope === 'global' ? "your home folder's" : "the project's"));
    lines.push(
      chalk.dim(
        `Skill Forge is already in ${nameList(where)} ${UNIVERSAL_FOLDER}/: for Kiro, the skills CLI installs it into ${UNIVERSAL_FOLDER}/ alone.`,
      ),
    );
  }
  if (kiro)
    lines.push(chalk.dim(`Kiro's docs name ${UNIVERSAL_FOLDER}/ for Kiro CLI 3.7.1 or later only, and .kiro/skills/ for every Kiro.`));
  if (unknown.length > 0) lines.push(chalk.dim(`The skills CLI cannot add Skill Forge for ${nameList(unknown)}: it has no such agent.`));
  if (command) lines.push(...reviewNote(), ...nodeNote());
  return lines;
}

/** `names` as a phrase: "A", "A and B", "A, B and C"; empty for none. */
function nameList(names) {
  return names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} and ${names.at(-1)}`;
}

/** What the restores wrote, for the done line: Skill Forge 12 settings restored, values replaced with the defaults, or both. */
function restoredLine(restores) {
  const count = (number, one, many) => `${number} ${number === 1 ? one : many}`;
  const defaults = restores.filter((restore) => restore.source === 'default').length;
  const parts = [];
  if (restores.length > defaults)
    parts.push(`${count(restores.length - defaults, 'Skill Forge 12 setting', 'Skill Forge 12 settings')} restored`);
  if (defaults > 0)
    parts.push(
      count(
        defaults,
        'value Skill Forge 13 or later cannot use replaced with its default',
        'values Skill Forge 13 or later cannot use replaced with their defaults',
      ),
    );
  return parts.join(' and ');
}

/** The plan and result as the JSON object --json prints. */
function planJson(plan, extra) {
  return {
    status: extra.status,
    project_root: plan?.projectDir ?? null,
    backup: plan?.backup ?? null,
    config_file: plan?.configFile ?? null,
    restores: plan?.restores ?? [],
    moves:
      plan?.moves.map((move) => ({ path: move.path, kind: move.kind, type: move.type, ...(move.prune ? { prune: move.prune } : {}) })) ??
      [],
    kept: plan?.kept ?? [],
    leftovers: plan?.leftovers ?? [],
    preflight: plan?.preflight ?? null,
    gitignore: plan?.gitignore ?? null,
    agents_left: plan?.agentsLeft ?? [],
    notes: plan?.notes ?? [],
    warnings: plan?.warnings ?? [],
    python: plan?.python ? describe(plan.python) : null,
    ...extra,
  };
}

async function confirmApply() {
  const { confirm, isCancel } = require('@clack/prompts');
  const answer = await confirm({ message: 'Apply this migration?', initialValue: false, ...guideOptions() });
  return !isCancel(answer) && answer === true;
}

module.exports = {
  command: 'migrate',
  description: 'Move a Skill Forge 12 install into a backup and restore its settings, once Skill Forge 13 or later is set up',
  options: [
    ['--project-root <path>', 'the project folder (default: the current folder)'],
    ['--dry-run', 'print the plan and change nothing'],
    ['--yes', 'apply the plan without asking'],
    ['--json', 'print one JSON object instead of text'],
  ],
  planLines,
  // Returns rather than exiting, so skf-cli.js prints the update notice after
  // it; a failure sets process.exitCode.
  action: async (options = {}) => {
    const version = require('../../../package.json').version;
    const projectDir = path.resolve(options.projectRoot || process.cwd());
    const json = Boolean(options.json);
    const say = (line = '') => {
      if (!json) console.log(line);
    };
    const finish = (status, extra = {}, plan = null) => {
      if (json) console.log(JSON.stringify(planJson(plan, { status, ...extra }), null, 2));
    };

    let plan;
    try {
      plan = await planMigration(projectDir);
    } catch (error) {
      process.exitCode = 1;
      if (json) return finish('refused', { reason: error.code || 'error', message: error.message, project_root: projectDir });
      console.error(chalk.red(`\n  migrate: ${error.message}`));
      console.error(chalk.dim('  Nothing was changed.\n'));
      if (!(error instanceof MigrateRefusal)) console.error(chalk.dim(error.stack));
      return;
    }

    say('');
    say(chalk.hex('#F59E0B').bold('  Skill Forge: Migrate from 12'));
    say(chalk.dim(`  ${plan.projectDir}`));
    say('');
    // A dry run, or a run that cannot ask and has no --yes, does not apply the plan.
    const preview = Boolean(options.dryRun) || (!options.yes && (json || !process.stdin.isTTY));
    for (const line of planLines(plan, { preview })) say(line);
    // planMigration looks for leftovers only when it has nothing to move, restore or add.
    const leftoversOnly = plan.leftovers.length > 0;
    const configError = Boolean(plan.preflight) && !plan.preflight.ok;
    if (!plan.nothingToDo && !leftoversOnly && !configError) for (const line of agentLines(plan, version)) say(line);
    say('');

    if (plan.nothingToDo) return finish('nothing-to-do', {}, plan);
    if (leftoversOnly) {
      process.exitCode = 1;
      return finish('leftovers', {}, plan);
    }
    if (configError) {
      process.exitCode = 1;
      return finish('config-error', {}, plan);
    }
    if (options.dryRun) {
      say(chalk.dim('Dry run: nothing was changed. Run again with --yes to apply this plan.'));
      say('');
      return finish('planned', { dry_run: true, ...(plan.backup ? { backup: BACKUP_PATTERN } : {}) }, plan);
    }
    if (!options.yes) {
      if (json || !process.stdin.isTTY) {
        process.exitCode = 1;
        say(chalk.yellow('Nothing was changed: run again with --yes to apply this plan.'));
        say('');
        return finish('needs-yes', plan.backup ? { backup: BACKUP_PATTERN } : {}, plan);
      }
      if (!(await confirmApply())) {
        say(chalk.yellow('Migration cancelled. Nothing was changed.'));
        say('');
        return finish('cancelled', {}, plan);
      }
    }

    let result;
    try {
      result = await applyMigration(plan);
    } catch (error) {
      // applyMigration throws only before any move, and then removes the backup unless it holds the only copy of a file
      // or cannot be removed: the JSON and the text name the folder whenever it is still there (`backupLeft`).
      process.exitCode = 1;
      if (json) return finish('failed', { message: error.message, moved: [], backup: error.backupLeft ?? null }, plan);
      console.error(chalk.red(`\n  migrate failed before moving any file: ${error.message}`));
      if (error.backupKept) console.error(chalk.dim(`  The backup folder ${plan.backup}/ holds the original.`));
      else if (error.backupLeft)
        console.error(
          chalk.dim(`  The backup folder ${plan.backup}/ could not be removed: nothing was moved into it, so you can delete it.`),
        );
      return;
    }
    if (result.failed) {
      process.exitCode = 1;
      if (json) return finish('failed', { moved: result.moved, failed: result.failed, checks: result.checks }, plan);
      console.error(chalk.red(`\n  migrate stopped at ${result.failed.path}: ${result.failed.error}`));
      console.error(
        chalk.dim(
          `  ${result.moved.length} entries moved into ${plan.backup}/${result.failed.path.endsWith(REPORT_FILE) ? '' : ` (its ${REPORT_FILE} lists them)`}; nothing was deleted. Fix the cause and run migrate again.`,
        ),
      );
      return;
    }

    const failedChecks = Object.entries(result.checks).filter(([key, value]) => key !== 'ide_leftovers' && value === false);
    if (failedChecks.length > 0) process.exitCode = 1;
    if (json) return finish('migrated', { moved: result.moved, effective: result.effective, checks: result.checks }, plan);
    say(chalk.green(`Done: ${result.moved.length} entries moved into ${plan.backup ?? '(no backup needed)'}${plan.backup ? '/' : ''}.`));
    if (plan.restores.length > 0)
      say(chalk.green(`${restoredLine(plan.restores)} in ${plan.configFile}, read back through resolve_config.py.`));
    for (const [key] of failedChecks) say(chalk.yellow(`Check failed: ${key.replaceAll('_', ' ')}`));
    if (result.checks.preflight_config_ok === false)
      say(chalk.yellow(`  ${result.checks.preflight.code ?? result.checks.preflight.status}: ${result.checks.preflight.error}`));
    for (const leftover of result.checks.ide_leftovers) say(chalk.yellow(`  still there: ${leftover}`));
    say(chalk.dim(`The backup folder is yours to keep or delete. Next: ${brand.amber('/skf-init-forge')} checks the forge.`));
    say('');
  },
};
