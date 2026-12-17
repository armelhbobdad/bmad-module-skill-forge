/**
 * SKF Pin Command
 * Prints the skills CLI command that moves a Skill Forge install pinned to a
 * release tag, a prerelease tag or a commit to the newest stable release of
 * its major, and runs it only with --yes. The skills CLI keeps such an
 * install on its commit (`npx skills update` moves only an install from a
 * branch), so each 14.x release means adding Skill Forge again at its tag.
 *
 * The installed version is the record's `[bmod] version`, or the lock's tag
 * when the record names none; its major is the one the command stays in,
 * so it never moves an install across a major.
 * The project's skills-lock.json, where the skills CLI records each skill's
 * source and ref, says how the install is pinned. `npx skills update`
 * resolves a ref as a branch, then as a tag, so it moves an install from the
 * default branch or another branch, and keeps one on a tag (a prerelease tag
 * included) or a commit on that same commit: only adding Skill Forge again at
 * a release tag moves those. So a release tag, a prerelease tag and a commit
 * are pins to move; the default branch, another ref and another source are
 * not. The versions come from the npm registry, which this package reads for
 * its update notice too: the release workflow pushes each release's tag
 * before it publishes the version, so a version npm has is a tag the skills
 * CLI can install. A deprecated version and a prerelease are never picked,
 * so an install on a prerelease tag moves to the newest stable release of
 * its major once that release is newer than the prerelease.
 */

const path = require('node:path');
const { spawnSync } = require('node:child_process');
const chalk = require('chalk');
const fs = require('fs-extra');
const { readProjectState } = require('../lib/project-state');
const { commands, compareReleases } = require('../lib/steps');
const { RECORD_FOLDER, REPOSITORY } = require('../lib/v13-defaults');
const { fetchReleases } = require('../lib/version-check');

const brand = { gold: chalk.hex('#FBBF24') };
const LOCK_FILE = 'skills-lock.json';
const STABLE = /^(\d+)\.\d+\.\d+$/;
// A release or prerelease tag (v14.1.0, v14.1.0-rc.1), and a full commit SHA as the skills CLI takes one.
const TAG = /^v\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$/;
const COMMIT = /^[0-9a-f]{40}$/i;

/** The command that adds Skill Forge at `version`, with -g for an install in the home folder. */
function addCommand(version, global = false) {
  return `npx skills add ${REPOSITORY}#v${version} --skill "*"${global ? ' -g' : ''}`;
}

/** The major of an x.y.z version (a prerelease included), or null. */
function majorOf(version) {
  const match = /^v?(\d+)\.\d+\.\d+(?:[-+]\S*)?$/.exec(String(version ?? '').trim());
  return match ? Number(match[1]) : null;
}

/** The newest stable, undeprecated version of `major` in `versions` ({ version, deprecated }), or null. */
function newestInMajor(versions, major) {
  let newest = null;
  for (const { version, deprecated } of versions) {
    const match = STABLE.exec(version);
    if (!match || deprecated || (major !== null && Number(match[1]) !== major)) continue;
    if (newest === null || compareReleases(version, newest) > 0) newest = version;
  }
  return newest;
}

/**
 * How the project's skills-lock.json records Skill Forge's record: `{ tag }`
 * for a release or prerelease tag (`v14.0.2`, `v14.1.0-rc.1`), `{ commit }`
 * for a full commit SHA, `{ ref }` for another ref (a branch), `{ branch:
 * true }` for the default branch (no ref), `{ source }` for another source (a
 * folder, a fork), or null when it has no entry for the record.
 */
async function readLockPin(root) {
  let data;
  try {
    data = JSON.parse(await fs.readFile(path.join(root, LOCK_FILE), 'utf8'));
  } catch {
    return null;
  }
  const entry = data?.skills?.[RECORD_FOLDER];
  if (!entry || typeof entry !== 'object') return null;
  const source = String(entry.source ?? '')
    .replace(/^https?:\/\/github\.com\//i, '')
    .replace(/\.git$/i, '');
  if (entry.sourceType !== 'github' || source.toLowerCase() !== REPOSITORY.toLowerCase()) {
    return { source: String(entry.source || 'an unknown source') };
  }
  if (typeof entry.ref !== 'string' || entry.ref === '') return { branch: true };
  if (TAG.test(entry.ref)) return { tag: entry.ref };
  return COMMIT.test(entry.ref) ? { commit: entry.ref.toLowerCase() } : { ref: entry.ref };
}

/**
 * What pin does for a project: `{ lines, exitCode }`, plus `command` when
 * there is a newer release to move to. `fetch` reads the registry once the
 * installed version is known: for an install pinned to a tag or a commit,
 * and for one the project's lock does not describe (no entry, or an
 * install in the home folder). It never runs for an install from a branch,
 * another ref or another source.
 */
async function pinPlan(state, lock, version, fetch = fetchReleases) {
  const record = state.records[0];
  if (!record) {
    return {
      exitCode: 1,
      lines: [
        'No Skill Forge 13 or later installed through the skills CLI was found here, in the project or the home folder.',
        `${commands(version).helperInstall} prints the steps that install it.`,
      ],
    };
  }
  const global = record.scope === 'global';
  // A lock entry describes the project's install only.
  const pin = global ? null : lock;
  const where = `installed through the skills CLI (${record.path})`;
  if (pin?.source) {
    return {
      exitCode: 0,
      lines: [`Skill Forge is ${where} from ${pin.source}, not from a release tag of ${REPOSITORY}: there is no pin to move.`],
    };
  }
  if (pin?.branch || pin?.ref) {
    const follows = pin.ref ? `the ref ${pin.ref}` : 'the default branch';
    return {
      exitCode: 0,
      lines: [
        `Skill Forge is ${where} from ${follows}, not a release tag (${LOCK_FILE}): there is no pin to move.`,
        `${brand.gold(commands(version).skillsUpdate)} updates it, then ask your agent to run ${brand.gold('bmad setup')}.`,
      ],
    };
  }
  const installed = record.version ?? (pin?.tag ? pin.tag.slice(1) : null);
  const major = majorOf(installed);
  if (major === null) {
    return {
      exitCode: 1,
      lines: [`Skill Forge is ${where}, but its record names no release version, so the major to stay in is not known.`],
    };
  }
  const pinned = pin?.tag ? `, pinned to ${pin.tag}` : pin?.commit ? `, pinned to the commit ${pin.commit.slice(0, 12)}` : '';
  // The skills CLI resolves a commit to itself, so `npx skills update` never moves this install.
  const keeps = pin?.commit
    ? [`${commands(version).skillsUpdate} keeps it on that commit: adding Skill Forge again at a release tag is what moves it.`]
    : [];
  const result = await fetch();
  if (result.error) {
    return {
      exitCode: 1,
      lines: [
        `Skill Forge ${installed} is ${where}${pinned}.`,
        ...keeps,
        `The npm registry could not be read (${result.error}), so the newest ${major}.x release is not known.`,
        `Check the network and run this again, or take the newest v${major}.x.y tag from https://github.com/${REPOSITORY}/releases and run, from the project folder:`,
        `    ${brand.gold(addCommand(`${major}.x.y`, global))}`,
      ],
    };
  }
  const newest = newestInMajor(result.versions, major);
  const newestOverall = newestInMajor(result.versions, null);
  const newerMajor =
    newestOverall && majorOf(newestOverall) > major
      ? [
          chalk.dim(
            `Skill Forge ${newestOverall}, a newer major, is out too. This command stays on ${major}.x: to move to ${majorOf(newestOverall)}, read its release notes, then run npx bmad-module-skill-forge@${majorOf(newestOverall)} update.`,
          ),
        ]
      : [];
  const order = newest ? compareReleases(installed, newest) : null;
  if (order === null || order >= 0) {
    const why = newest
      ? order === 0
        ? `the newest ${major}.x release`
        : `newer than ${newest}, the newest ${major}.x release npm has`
      : `npm has no stable ${major}.x release`;
    return {
      exitCode: 0,
      lines: [`Skill Forge ${installed} is ${where}${pinned}: ${why}, so there is nothing to move.`, ...keeps, ...newerMajor],
    };
  }
  const command = addCommand(newest, global);
  return {
    exitCode: 0,
    command,
    lines: [
      `Skill Forge ${installed} is ${where}${pinned}.`,
      ...keeps,
      `The newest ${major}.x release is ${newest}. To move to it, run from the project folder:`,
      `    ${brand.gold(command)}`,
      `Then ask your agent to run ${brand.gold('bmad setup')} ${chalk.dim('(Claude Code: /bmad setup)')}: it installs ${newest}'s scripts and offers any migration it brings.`,
      ...newerMajor,
    ],
  };
}

module.exports = {
  command: 'pin',
  description:
    'Print the skills CLI command that moves a Skill Forge install pinned to a tag or a commit to the newest stable release of its major (never another major); --yes runs it',
  options: [['--yes', 'run the skills CLI command instead of only printing it']],
  addCommand,
  newestInMajor,
  pinPlan,
  readLockPin,
  // Returns rather than exiting, so skf-cli.js prints the update notice after it.
  action: async (options = {}) => {
    const version = require('../../../package.json').version;
    const root = process.cwd();
    const state = await readProjectState(root);
    const plan = await pinPlan(state, await readLockPin(root), version);
    console.log('');
    console.log(chalk.hex('#F59E0B').bold('  Skill Forge: Pin'));
    console.log('');
    for (const line of plan.lines) console.log(line);
    console.log('');
    if (plan.command && options.yes) {
      console.log(chalk.dim(`  Running: ${plan.command}`));
      console.log('');
      // The exact line printed above, through the shell that would run it: npx is a .cmd shim on Windows.
      const run = spawnSync(plan.command, { cwd: root, shell: true, stdio: 'inherit' });
      console.log('');
      if (run.status === 0) {
        console.log(chalk.dim('  The skills CLI finished. bmad setup, above, is the step left.'));
      } else {
        const how = run.error ? run.error.message : run.signal ? `signal ${run.signal}` : `exit code ${run.status}`;
        console.log(chalk.dim(`  The skills CLI did not finish (${how}).`));
        process.exitCode = 1;
      }
    } else {
      const hint = plan.command ? ' Add --yes to run the skills CLI command.' : '';
      console.log(chalk.dim(`  This command changed nothing.${hint}`));
      process.exitCode = plan.exitCode;
    }
    console.log('');
  },
};
