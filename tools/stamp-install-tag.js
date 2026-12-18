/**
 * Stamp the Release Tag into the Install Commands
 *
 * The install commands users copy are pinned to a release tag
 * (`npx skills add armelhbobdad/bmad-module-skill-forge#v<version>`), since
 * the skills CLI installs from a tag. A stable release moves them to its own
 * tag, in the release commit: before 14.1.1 no step did, and the README and
 * the docs site still installed 14.0.0 three releases later.
 *
 * INSTALL_PLACES lists each file that holds such a command and how many it
 * holds. Only a full release tag on this repository counts as one
 * (`#v14.1.0`, also after `/skills`, the form BMAD's installer takes). These
 * never match, so no release moves them: `#v<version>`, `#v14.x.y`, BMAD v6's
 * `@v12.0.1`, and another repository's tag. CHANGELOG.md and changes/ name
 * the release they were written for, and are not in the list.
 *
 * - A stable version is written into every command of every place. When a
 *   place does not hold exactly the commands the list gives, or cannot be
 *   read, nothing is written anywhere and the run fails.
 * - A prerelease writes nothing: the commands stay on the newest stable
 *   release, the newest release heading of CHANGELOG.md, which a prerelease
 *   never adds to. The run fails when a command names another release.
 * - A second run with the same version changes nothing.
 *
 * `--check` without a version fails when a command names another release than
 * package.json's version or, when that is a prerelease, than the newest
 * stable one. test/test-version-sync.js runs it on this repository, and also
 * fails on a command in a file the list leaves out.
 *
 * To name an old release on purpose in a listed file, such as in an upgrade
 * note, add its version to that place's `keeps`.
 *
 * Usage:
 *   node tools/stamp-install-tag.js --version <version>           # Write v<version> into the install commands
 *   node tools/stamp-install-tag.js --version <version> --check   # The same checks, nothing written
 *   node tools/stamp-install-tag.js --check                       # Every install command names the newest stable release
 *   ... --root <dir>                                              # Work on another checkout (the tests use this)
 *
 * Exit codes: 0 stamped, would stamp, left alone for a prerelease, or in
 * step; 1 refused; 2 usage error.
 *
 * This is a maintainer tool: it is not in the npm package (.npmignore blocks
 * tools/*.js).
 */

const fs = require('node:fs');
const path = require('node:path');
const { parseArgs } = require('node:util');

const { StampError, versionProblem } = require('./stamp-bmod.js');

/** Each file with an install command, how many it holds, and the old releases it names on purpose (`keeps`). */
const INSTALL_PLACES = [
  { file: 'README.md', commands: 1 },
  { file: 'CONTRIBUTING.md', commands: 1 },
  { file: 'docs/index.md', commands: 1 },
  { file: 'docs/getting-started.md', commands: 2 },
  { file: 'docs/upgrading-to-13.md', commands: 2 },
  { file: 'docs/_internal/STABILITY.md', commands: 1 },
];

// The whole tag, a prerelease part included, so a rewrite never leaves half of one behind.
const INSTALL_TAG =
  /(armelhbobdad\/bmad-module-skill-forge(?:\.git)?(?:\/[\w./-]+)?#v)(\d+\.\d+\.\d+(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?)/g;
// A release heading of CHANGELOG.md, as tools/changes.js writes it. Only a stable release adds one.
const STABLE_HEADING = /^## \[(\d+\.\d+\.\d+)\]/m;

const isPrerelease = (version) => version.includes('-');

/** The install commands of a text that follow each release: [{line, version}], without the versions in `keeps`. */
function installCommands(text, keeps = []) {
  return [...text.matchAll(INSTALL_TAG)]
    .filter((match) => !keeps.includes(match[2]))
    .map((match) => ({ line: text.slice(0, match.index).split('\n').length, version: match[2] }));
}

/** The text with v<version> in each of its install commands. */
function stampText(text, version, keeps = []) {
  return text.replaceAll(INSTALL_TAG, (match, head, was) => (keeps.includes(was) ? match : `${head}${version}`));
}

/** Every place with its text and commands, and one line for each that cannot be read or does not hold its commands. */
function readPlaces(root, places) {
  const problems = [];
  const read = places.map(({ file, commands, keeps = [] }) => {
    let text = null;
    try {
      text = fs.readFileSync(path.join(root, file), 'utf8');
    } catch (error) {
      problems.push(`${file}: cannot read: ${error.message}`);
      return { file, keeps, text, found: [] };
    }
    const found = installCommands(text, keeps);
    if (found.length !== commands) {
      const where = found.length > 0 ? ` (${found.map(({ line, version }) => `line ${line}: v${version}`).join(', ')})` : '';
      problems.push(
        `${file}: expected ${commands} install command(s) with a release tag (#vX.Y.Z), found ${found.length}${where}; ` +
          'fix the file, or its entry in INSTALL_PLACES (tools/stamp-install-tag.js)',
      );
    }
    return { file, keeps, text, found };
  });
  return { read, problems };
}

/** The release the install commands name at this package version: itself, or the newest stable one for a prerelease. */
function installVersion(root, version) {
  if (!isPrerelease(version)) return version;
  let changelog;
  try {
    changelog = fs.readFileSync(path.join(root, 'CHANGELOG.md'), 'utf8');
  } catch (error) {
    throw new StampError(`CHANGELOG.md: cannot read: ${error.message}`);
  }
  const heading = STABLE_HEADING.exec(changelog);
  if (!heading) throw new StampError('CHANGELOG.md has no "## [X.Y.Z]" heading, so the newest stable release is unknown');
  return heading[1];
}

/** One line per problem: a place out of step with the list, or a command that names another release than `version`. */
function installTagDrift(root, version, places = INSTALL_PLACES) {
  const { read, problems } = readPlaces(root, places);
  for (const { file, found } of read) {
    for (const command of found) {
      if (command.version !== version) {
        problems.push(`${file}:${command.line} installs v${command.version}, but the newest stable release is v${version}`);
      }
    }
  }
  return problems;
}

function packageVersion(root) {
  let version;
  try {
    ({ version } = JSON.parse(fs.readFileSync(path.join(root, 'package.json'), 'utf8')));
  } catch (error) {
    throw new StampError(`package.json: cannot read: ${error.message}`);
  }
  const problem = versionProblem(version);
  if (problem) throw new StampError(`package.json: ${problem}`);
  return version;
}

// --- Commands ---

const list = (problems) => problems.map((problem) => `  - ${problem}`).join('\n');

function check(root, version) {
  const expected = installVersion(root, version);
  const problems = installTagDrift(root, expected);
  if (problems.length > 0) throw new StampError(`the install commands are out of step:\n${list(problems)}`);
  return expected;
}

function stamp(root, version, write) {
  const problem = versionProblem(version);
  if (problem) throw new StampError(problem);
  if (isPrerelease(version)) {
    const stable = check(root, version);
    console.log(`${version} is a prerelease: every install command stays on v${stable}, the newest stable release. Nothing was written.`);
    return 0;
  }
  const { read, problems } = readPlaces(root, INSTALL_PLACES);
  if (problems.length > 0) throw new StampError(`nothing was written:\n${list(problems)}`);
  for (const { file, keeps, text, found } of read) {
    if (write) fs.writeFileSync(path.join(root, file), stampText(text, version, keeps), 'utf8');
    for (const { line, version: was } of found) console.log(`${file}:${line}  v${was} -> v${version}`);
  }
  const commands = read.reduce((sum, { found }) => sum + found.length, 0);
  const what = `v${version} into ${commands} install commands in ${read.length} files`;
  console.log(write ? `Stamped ${what}.` : `Would stamp ${what}. Nothing was written.`);
  return 0;
}

const USAGE = `Usage: node tools/stamp-install-tag.js --version <version> [--check] [--root <dir>]
       node tools/stamp-install-tag.js --check [--root <dir>]

  --version <version>   write v<version> into every install command of the
                        docs; a prerelease leaves them on the newest stable
                        release
  --check               with --version: the same checks, nothing written;
                        alone: every install command names the newest stable
                        release
  --root <dir>          work on another checkout`;

function main(argv = process.argv.slice(2)) {
  let options;
  try {
    options = parseArgs({
      args: argv,
      options: {
        version: { type: 'string' },
        check: { type: 'boolean', default: false },
        root: { type: 'string', default: path.join(__dirname, '..') },
        help: { type: 'boolean', short: 'h', default: false },
      },
    }).values;
    if (!options.help && options.version === undefined && !options.check) throw new Error('Give --version, --check or both.');
  } catch (error) {
    console.error(`${error.message}\n\n${USAGE}`);
    return 2;
  }
  if (options.help) {
    console.log(USAGE);
    return 0;
  }
  const root = path.resolve(options.root);
  try {
    if (options.version !== undefined) return stamp(root, options.version, !options.check);
    console.log(`Every install command names v${check(root, packageVersion(root))}, the newest stable release.`);
    return 0;
  } catch (error) {
    if (!(error instanceof StampError)) throw error;
    console.error(`error: ${error.message}`);
    return 1;
  }
}

if (require.main === module) {
  process.exitCode = main();
}

module.exports = { INSTALL_PLACES, INSTALL_TAG, installCommands, installTagDrift, installVersion, main, packageVersion, stampText };
