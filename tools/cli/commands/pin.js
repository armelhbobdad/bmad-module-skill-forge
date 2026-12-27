/**
 * SKF Pin Command
 * Prints the skills CLI command that moves a Skill Forge install pinned to a
 * release tag, a prerelease tag or a commit to the newest stable release of
 * its major, and runs it only with --yes. The skills CLI keeps such an
 * install on its commit (its update command moves only an install from a
 * branch), so each 14.x release means adding Skill Forge again at its tag.
 *
 * The installed version is the record's `[bmod] version`, or the lock's tag
 * when the record names none; its major is the one the command stays in,
 * so it never moves an install across a major.
 * The project's skills-lock.json, where the skills CLI records each skill's
 * source and ref, says how the install is pinned. The skills CLI's update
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
 *
 * A BMAD v6 project stays on Skill Forge 12, so there pin gives update's
 * lines (updateLines) instead of a command, and --yes runs nothing.
 *
 * With --yes the skills CLI shows its security review and asks, so the
 * command never carries a flag that answers for the person. In a terminal the
 * skills CLI exits 0 on a No too, so the lock and the records are read again
 * after it, and pin says whether the install moved. What to know before
 * running the command is printed with it; --yes leaves out what no longer
 * applies (the advice to run it elsewhere, or on another Node), and says
 * after the run what happened instead: that the skills CLI took the shell for
 * an agent's and asked no security question, or that it ran on a Node the
 * skills CLI does not support.
 */

const { spawnSync } = require('node:child_process');
const chalk = require('chalk');
const { LOCK_FILE, readLockPin } = require('../lib/lock-pin');
const { readProjectState } = require('../lib/project-state');
const { SKILLS_CLI_NODE, runByAgent } = require('../lib/skills-cli');
const { FINDINGS_PAGES, addAgainCommand, commands, compareReleases, nodeNote, reviewNote } = require('../lib/steps');
const { REPOSITORY } = require('../lib/v13-defaults');
const { fetchReleases } = require('../lib/version-check');
const { updateLines } = require('./update');

const brand = { gold: chalk.hex('#FBBF24') };
const STABLE = /^(\d+)\.\d+\.\d+$/;
/** What a person does instead in a shell the skills CLI takes for an agent's, where it asks no security question. */
const RUN_IT_YOURSELF = 'run the skills CLI command yourself, in a terminal that no coding agent opened, to see the security review';
/** What to do first in a hosted shell, which can have no other terminal. */
const HOSTED_SHELL = "A hosted shell can count as an agent's too: before you run the command there, read the skills' pages on skills.sh.";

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

/** How a lock's pin reads in a sentence: `v14.0.2`, `the commit 3c3e2b4890d2`, or null for no pin. */
function pinName(pin) {
  if (pin?.tag) return pin.tag;
  return pin?.commit ? `the commit ${pin.commit.slice(0, 12)}` : null;
}

/**
 * What pin does for a project: `{ lines, exitCode }`, plus, when there is a
 * newer release to move to, `command` and `move`, what moveResult compares
 * with once the command ran. `fetch` reads the registry once the
 * installed version is known: for an install pinned to a tag or a commit,
 * and for one the project's lock does not describe (no entry, or an
 * install in the home folder). It never runs for an install from a branch,
 * another ref or another source. The notes on the skills CLI follow each
 * command it gives to run; `agent` (the skills CLI takes this shell for an
 * agent's, whoever types in it) adds the advice to run it in another terminal,
 * and what to read first in a hosted shell, which can have no other. `yes`
 * (the command to move runs next) keeps only the note on the review, for the
 * person about to answer it. A BMAD v6 project gets what update prints there
 * (what to fix before running pin again when _bmad/skf/ or its scripts/ cannot
 * be read, else how to stay on 12), and no command.
 */
async function pinPlan(state, lock, version, { fetch = fetchReleases, agent = false, yes = false } = {}) {
  const record = state.records[0];
  const v6Lines = state.v6Only ? updateLines(state, version, commands(version).helperPin) : null;
  if (!record) {
    return {
      exitCode: 1,
      lines: [
        'No Skill Forge 13 or later installed through the skills CLI was found here, in the project or the home folder.',
        ...(v6Lines ? ['', ...v6Lines] : [`${commands(version).helperInstall} prints the steps that install it.`]),
      ],
    };
  }
  // Before the rest, as in update: whatever is installed, and wherever, a BMAD v6 project cannot use a later release.
  if (v6Lines) return { exitCode: 0, lines: v6Lines };
  // A lock entry describes the project's install only.
  const pin = record.scope === 'global' ? null : lock;
  const where = `installed through the skills CLI (${record.path})`;
  // Under each skills CLI command given to run.
  const notes = [
    ...reviewNote(),
    ...(agent ? [`The skills CLI takes this shell for an agent's: ${RUN_IT_YOURSELF}.`, HOSTED_SHELL] : []),
    ...nodeNote(),
  ];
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
        ...notes,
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
  const pinned = pinName(pin) ? `, pinned to ${pinName(pin)}` : '';
  // The skills CLI resolves a commit to itself, so its update never moves this install.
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
        `    ${brand.gold(addAgainCommand(`${major}.x.y`, state.installScope))}`,
        ...notes,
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
  const command = addAgainCommand(newest, state.installScope);
  return {
    exitCode: 0,
    command,
    move: { newest, installed, record, pin, before: state.records },
    lines: [
      `Skill Forge ${installed} is ${where}${pinned}.`,
      ...keeps,
      `The newest ${major}.x release is ${newest}. To move to it, run from the project folder:`,
      `    ${brand.gold(command)}`,
      `Then ask your agent to run ${brand.gold('bmad setup')} ${chalk.dim('(Claude Code: /bmad setup)')}: it installs ${newest}'s scripts and offers any migration it brings.`,
      ...newerMajor,
      ...(yes ? (agent ? [] : reviewNote()) : notes),
    ],
  };
}

/**
 * What to say once the skills CLI exited 0, from the project's state and lock
 * read again: `{ moved, lines }`. It exits 0 when the person answers No or
 * stops it at a question too. The install moved when a record of its scope
 * (project or home folder) is newly at the release, or the lock newly records
 * its tag: a record that names no version shows only there. Anything else
 * says that nothing moved, or, when the release went to the other scope, where
 * the skills CLI put it instead. A copy that was at the release before the run
 * is named: a Yes that installs it again leaves the same files as a No, so
 * the lines then say neither. In a shell the skills CLI takes for an agent's
 * (`agent`) it asked nothing, so there is no line on a No either.
 */
function moveResult({ newest, installed, record, pin, before }, state, lock, agent = false) {
  const had = new Set(before.filter((entry) => entry.version === newest).map((entry) => entry.path));
  const there = state.records.filter((entry) => entry.version === newest);
  const added = there.filter((entry) => !had.has(entry.path));
  const tag = `v${newest}`;
  const lockMoved = record.scope !== 'global' && lock?.tag === tag && pin?.tag !== tag;
  if (lockMoved || added.some((entry) => entry.scope === record.scope)) {
    return { moved: true, lines: ['The skills CLI finished. bmad setup, above, is the step left.'] };
  }
  const still = pinName(pin) && pinName(lock) === pinName(pin) ? `, and ${LOCK_FILE} still records ${pinName(pin)}` : '';
  const stays = `Skill Forge is still ${installed} (${record.path})${still}.`;
  if (added.length > 0) {
    return {
      moved: false,
      lines: [`This install did not move: ${stays}`, `The skills CLI installed ${newest} at ${added[0].path} instead.`],
    };
  }
  const lines = [`Nothing moved: ${stays}`];
  if (there.length > 0) lines.push(`${newest} was already at ${there.map((entry) => entry.path).join(' and ')} before this run.`);
  else if (!agent) lines.push('The skills CLI ends this way when you answer No to one of its questions, or stop it.');
  return { moved: false, lines };
}

/**
 * What else to say once the skills CLI ran: what it left unread in a shell it
 * takes for an agent's (`agent`), worded for the shell, since a person may
 * have typed the command, and that this Node is older than it supports. After
 * a run that failed (`finished` false), the same two as advice for the next
 * one, with the skills.sh pages, which no note before the run gave.
 */
function runNotes({ finished, agent, node = process.versions.node }) {
  if (!finished) {
    return [
      ...(agent
        ? [
            `The skills CLI takes this shell for an agent's, so it stops when it could fetch a critical rating: ${RUN_IT_YOURSELF}.`,
            `${HOSTED_SHELL} They are ${FINDINGS_PAGES}.`,
          ]
        : []),
      ...nodeNote(node),
    ];
  }
  return [
    ...(agent
      ? [
          `The skills CLI took this shell for an agent's, so it asked no security question. Read the findings on these skills yourself: ${FINDINGS_PAGES}.`,
        ]
      : []),
    ...(nodeNote(node).length > 0
      ? [`The skills CLI ran on Node.js ${node}, which it does not support: it needs Node.js ${SKILLS_CLI_NODE} or later.`]
      : []),
  ];
}

module.exports = {
  command: 'pin',
  description:
    'Print the skills CLI command that moves a Skill Forge install pinned to a tag or a commit to the newest stable release of its major (never another major); --yes runs it',
  options: [['--yes', 'run the skills CLI command instead of only printing it']],
  moveResult,
  newestInMajor,
  pinPlan,
  readLockPin,
  // Returns rather than exiting, so skf-cli.js prints the update notice after it.
  action: async (options = {}) => {
    const version = require('../../../package.json').version;
    const root = process.cwd();
    const state = await readProjectState(root);
    const agent = runByAgent();
    const plan = await pinPlan(state, await readLockPin(root), version, { agent, yes: Boolean(options.yes) });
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
        const { moved, lines } = moveResult(plan.move, await readProjectState(root), await readLockPin(root), agent);
        for (const line of lines) console.log(moved ? chalk.dim(`  ${line}`) : chalk.yellow(`  ${line}`));
      } else {
        const how = run.error ? run.error.message : run.signal ? `signal ${run.signal}` : `exit code ${run.status}`;
        console.log(chalk.dim(`  The skills CLI did not finish (${how}).`));
        process.exitCode = 1;
      }
      for (const line of runNotes({ finished: run.status === 0, agent })) console.log(chalk.yellow(`  ${line}`));
    } else {
      const hint = plan.command ? ' Add --yes to run the skills CLI command.' : '';
      console.log(chalk.dim(`  This command changed nothing.${hint}`));
      process.exitCode = plan.exitCode;
    }
    console.log('');
  },
};
