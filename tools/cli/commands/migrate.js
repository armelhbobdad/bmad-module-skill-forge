/**
 * SKF Migrate Command
 * Converts a Skill Forge 12 install once Skill Forge 13 is installed and set
 * up (see lib/migrate.js for the steps). --dry-run prints the plan and
 * changes nothing; --yes applies it without asking; --json prints one JSON
 * object instead of text. Without --yes, a terminal asks before anything
 * changes, and a run with no terminal changes nothing and exits 1.
 *
 * Exit codes: 0 when the plan is applied, printed (--dry-run), declined or
 * empty; 1 when migrate refuses (SKF 13 not set up, no Python 3.11, a config
 * layer that does not parse), cannot apply without --yes, or fails.
 */

const path = require('node:path');
const chalk = require('chalk');
const { MigrateRefusal, applyMigration, planMigration } = require('../lib/migrate');
const { describe } = require('../lib/python');
const { commands } = require('../lib/steps');

const brand = { amber: chalk.hex('#F59E0B'), gold: chalk.hex('#FBBF24') };

/** The plan as text lines. */
function planLines(plan) {
  const lines = [];
  if (plan.nothingToDo) {
    lines.push(chalk.green('Nothing to do: no Skill Forge 12 files or settings are left in this project.'));
    return lines;
  }
  if (plan.backup)
    lines.push(`Backup folder: ${brand.gold(`${plan.backup}/`)} ${chalk.dim('(holds a .gitignore of *, so git ignores it)')}`);
  if (plan.restores.length > 0) {
    lines.push('', `Restore these Skill Forge 12 settings under [modules.skf] in ${plan.configFile}:`);
    for (const restore of plan.restores) {
      lines.push(
        `  ${restore.key} = ${JSON.stringify(restore.value)}  ${chalk.dim(`(now ${JSON.stringify(restore.effective)}, the default)`)}`,
      );
    }
  }
  if (plan.moves.length > 0) {
    lines.push('', `Move into ${plan.backup}/ (same path inside it):`);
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

/** The warnings for IDEs that are left with no Skill Forge 13 skills. */
function agentLines(plan, version) {
  if (plan.agentsLeft.length === 0) return [];
  const c = commands(version);
  return [
    chalk.yellow('These IDEs had Skill Forge 12 and have no Skill Forge 13 skills in their skills folder:'),
    ...plan.agentsLeft.map((agent) => chalk.yellow(`  ${agent.name} (${agent.folder}/)`)),
    chalk.dim(`Install Skill Forge 13 for them with ${c.skf} and pick those agents.`),
  ];
}

/** The plan and result as the JSON object --json prints. */
function planJson(plan, extra) {
  return {
    status: extra.status,
    project_root: plan?.projectDir ?? null,
    backup: plan?.backup ?? null,
    config_file: plan?.configFile ?? null,
    restores: plan?.restores ?? [],
    moves: plan?.moves.map((move) => ({ path: move.path, kind: move.kind, type: move.type })) ?? [],
    kept: plan?.kept ?? [],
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
  const answer = await confirm({ message: 'Apply this migration?', initialValue: false });
  return !isCancel(answer) && answer === true;
}

module.exports = {
  command: 'migrate',
  description: 'Move a Skill Forge 12 install into a backup and restore its settings, once Skill Forge 13 is set up',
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
    for (const line of planLines(plan)) say(line);
    if (!plan.nothingToDo) for (const line of agentLines(plan, version)) say(line);
    say('');

    if (plan.nothingToDo) return finish('nothing-to-do', {}, plan);
    if (options.dryRun) {
      say(chalk.dim('Dry run: nothing was changed. Run again with --yes to apply this plan.'));
      say('');
      return finish('planned', { dry_run: true }, plan);
    }
    if (!options.yes) {
      if (json || !process.stdin.isTTY) {
        process.exitCode = 1;
        say(chalk.yellow('Nothing was changed: run again with --yes to apply this plan.'));
        say('');
        return finish('needs-yes', {}, plan);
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
      process.exitCode = 1;
      if (json) return finish('failed', { message: error.message }, plan);
      console.error(chalk.red(`\n  migrate failed before moving any file: ${error.message}`));
      if (plan.backup) console.error(chalk.dim(`  The backup folder ${plan.backup}/ holds what was set aside so far.`));
      return;
    }
    if (result.failed) {
      process.exitCode = 1;
      if (json) return finish('failed', { moved: result.moved, failed: result.failed, checks: result.checks }, plan);
      console.error(chalk.red(`\n  migrate stopped at ${result.failed.path}: ${result.failed.error}`));
      console.error(
        chalk.dim(`  ${result.moved.length} entries moved into ${plan.backup}/; nothing was deleted. Fix the cause and run migrate again.`),
      );
      return;
    }

    if (json) return finish('migrated', { moved: result.moved, effective: result.effective, checks: result.checks }, plan);
    say(chalk.green(`Done: ${result.moved.length} entries moved into ${plan.backup ?? '(no backup needed)'}${plan.backup ? '/' : ''}.`));
    if (plan.restores.length > 0)
      say(chalk.green(`${plan.restores.length} settings restored in ${plan.configFile} and read back through resolve_config.py.`));
    const failedChecks = Object.entries(result.checks).filter(([key, value]) => key !== 'ide_leftovers' && value === false);
    for (const [key] of failedChecks) say(chalk.yellow(`Check failed: ${key.replaceAll('_', ' ')}`));
    for (const leftover of result.checks.ide_leftovers) say(chalk.yellow(`  still there: ${leftover}`));
    say(chalk.dim(`The backup folder is yours to keep or delete. Next: ${brand.amber('/skf-init-forge')} checks the forge.`));
    say('');
  },
};
