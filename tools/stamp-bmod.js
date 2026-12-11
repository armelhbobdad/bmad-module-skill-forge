/**
 * Stamp the Module Record's Version
 *
 * A release writes its version into five places, and they must stay equal:
 *
 *   package.json                      version (npm version)
 *   package-lock.json                 version and packages[""].version (npm version)
 *   .claude-plugin/marketplace.json   plugins[0].version
 *   docs/_data/pinned.yaml            skf_version
 *   skills/bmod-skf/bmod.toml         [bmod] version
 *
 * The last one is the version of the BMAD v7 module record. `bmad setup`
 * installs it, and BMAD's update check compares an installed SKF with the
 * bmod.toml on main of `update_source` (raw.githubusercontent.com/<repo>/main),
 * so main's record version is the one every installed SKF 13 is told about.
 *
 * This tool writes it with the rule of BMAD's own stamper
 * (`stamp_release.py`, whose `stamp_text` and `version_problem` live in
 * `validate_manifests.py`):
 * - the version is SemVer (MAJOR.MINOR.PATCH, an optional prerelease), with
 *   no build metadata (setup.py ignores it when ordering, so the release
 *   would compare equal to the one before) and no `-dev` (setup.py cannot
 *   order it);
 * - the file has exactly one `[bmod]` table header line, and exactly one
 *   `version = "..."` line inside that table (up to the next table header);
 *   anything else is refused, never guessed;
 * - only that line is rewritten, as text, so every other byte stays; the
 *   stamped file is parsed and must equal the original with only
 *   `[bmod] version` changed, or nothing is written.
 *
 * `--check` without a version reads all five places and fails when any one
 * differs from package.json, or when bmod.toml could not be stamped. The
 * release runs it after the last writer, so the release commit never
 * carries two versions; tools/validate-docs-drift.js and
 * test/test-version-sync.js read the same places through readVersions.
 *
 * Usage:
 *   node tools/stamp-bmod.js --version <version>           # Write <version> into bmod.toml
 *   node tools/stamp-bmod.js --version <version> --check   # The same checks, nothing written
 *   node tools/stamp-bmod.js --check                       # Every version place equals package.json
 *   ... --root <dir>                                       # Work on another checkout (the tests use this)
 *
 * Exit codes: 0 stamped, would stamp, or in step; 1 refused (a bad version,
 * a bmod.toml that cannot be stamped, a version place that differs or
 * cannot be read); 2 usage error.
 *
 * This is a maintainer tool: it is not in the npm package (.npmignore blocks
 * tools/*.js).
 */

const fs = require('node:fs');
const path = require('node:path');
const { isDeepStrictEqual } = require('node:util');

const { parseToml, TomlError } = require('./layout.js');

const RECORD_FILE = 'skills/bmod-skf/bmod.toml';

// The patterns of validate_manifests.py and bmod_utils.py (BMAD v7.2.1),
// each matched against one whole line, its line ending included.
const TABLE_HEADER = /^[ \t]*\[\[?[^[\]\n]+\]\]?[ \t]*(?:#[^\n]*)?\r?\n?$/;
const BMOD_HEADER = /^[ \t]*\[[ \t]*bmod[ \t]*\][ \t]*(?:#[^\n]*)?\r?\n?$/;
const VERSION_LINE = /^(?<head>[ \t]*version[ \t]*=[ \t]*)"[^"\n]*"(?<tail>[ \t]*(?:#[^\n]*)?\r?\n?)$/;
const PRERELEASE_ID = String.raw`(?:0|[1-9][0-9]*|[0-9A-Za-z-]*[A-Za-z-][0-9A-Za-z-]*)`;
const SEMVER = new RegExp(
  String.raw`^(?<major>0|[1-9][0-9]*)\.(?<minor>0|[1-9][0-9]*)\.(?<patch>0|[1-9][0-9]*)` +
    String.raw`(?:-(?<prerelease>${PRERELEASE_ID}(?:\.${PRERELEASE_ID})*))?` +
    String.raw`(?:\+(?<build>[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?$`,
);
// What `--check` stamps to prove the file can be stamped (STAMP_PROBE upstream).
const STAMP_PROBE = '0.0.0-stamp-check';

class StampError extends Error {
  constructor(message, exitCode = 1) {
    super(message);
    this.exitCode = exitCode;
  }
}

/** Why the record could not carry this version, or null (version_problem upstream). */
function versionProblem(version) {
  const match = SEMVER.exec(String(version));
  if (!match) {
    return `invalid version ${JSON.stringify(version)}: must be SemVer (MAJOR.MINOR.PATCH, optional prerelease), e.g. 13.0.0`;
  }
  if (String(version).toLowerCase().includes('-dev')) {
    return `invalid version ${JSON.stringify(version)}: setup.py cannot order "-dev" versions, so an installed module would never compare as current; pick a different prerelease label`;
  }
  if (match.groups.build !== undefined) {
    const base = String(version).split('+')[0];
    return (
      `invalid version ${JSON.stringify(version)}: setup.py ignores build metadata when ordering, so this compares equal to ` +
      `${JSON.stringify(base)} and an installed module would never see the release; change the major, minor, patch or prerelease part`
    );
  }
  return null;
}

/** The lines of a text, each with its line ending (str.splitlines(keepends=True) for \n and \r\n). */
function linesOf(text) {
  return text.match(/[^\n]*\n|[^\n]+$/g) || [];
}

function parse(text, what) {
  try {
    return parseToml(text);
  } catch (error) {
    if (error instanceof TomlError) throw new StampError(`${what} is not valid TOML: ${error.message}`);
    throw error;
  }
}

/** The data with [bmod] version set (with_version upstream). */
function withVersion(data, version) {
  const expected = structuredClone(data);
  expected.bmod.version = version;
  return expected;
}

/**
 * The text with only the `version` line inside [bmod] rewritten (stamp_text
 * upstream). Throws a StampError when that cannot be done.
 *
 * @param {string} original - The bmod.toml text
 * @param {string} version - The version to write
 * @returns {string} the stamped text
 */
function stampText(original, version) {
  const lines = linesOf(original);
  const headers = lines.flatMap((line, index) => (BMOD_HEADER.test(line) ? [index] : []));
  if (headers.length !== 1) throw new StampError(`expected exactly one '[bmod]' table header line, found ${headers.length}`);
  const start = headers[0] + 1;
  // Only the [bmod] table itself: a table further down may have a `version` of its own.
  let end = lines.length;
  for (let index = start; index < lines.length; index += 1) {
    if (TABLE_HEADER.test(lines[index])) {
      end = index;
      break;
    }
  }
  const matches = [];
  for (let index = start; index < end; index += 1) if (VERSION_LINE.test(lines[index])) matches.push(index);
  if (matches.length !== 1) {
    throw new StampError(`expected exactly one 'version = "..."' line inside [bmod], found ${matches.length}`);
  }
  const { head, tail } = VERSION_LINE.exec(lines[matches[0]]).groups;
  lines[matches[0]] = `${head}"${version}"${tail}`;
  const stamped = lines.join('');
  const before = parse(original, 'the file');
  if (!isDeepStrictEqual(parse(stamped, 'the stamped file'), withVersion(before, version))) {
    throw new StampError('rewriting the version line would change something other than [bmod] version');
  }
  return stamped;
}

/** The record's text, its byte-order mark dropped as upstream reads it (utf-8-sig). */
function readRecord(root) {
  const file = path.join(root, RECORD_FILE);
  let text;
  try {
    text = fs.readFileSync(file, 'utf8');
  } catch (error) {
    throw new StampError(`${RECORD_FILE}: cannot read: ${error.message}`);
  }
  return text.replace(/^\uFEFF/, '');
}

// --- The five version places ---

function readJson(root, file) {
  return JSON.parse(fs.readFileSync(path.join(root, file), 'utf8'));
}

// The line release.yaml's "Update docs/_data/pinned.yaml skf_version" step rewrites, and only that form.
const SKF_VERSION_LINE = /^skf_version: "([^"]*)"$/m;

/**
 * Every place a release writes its version, in the order of the list above.
 * Each `read` returns the version string, or throws when the place is
 * missing or unreadable.
 */
const VERSION_PLACES = [
  { file: 'package.json', field: 'version', read: (root) => readJson(root, 'package.json').version },
  { file: 'package-lock.json', field: 'version', read: (root) => readJson(root, 'package-lock.json').version },
  { file: 'package-lock.json', field: 'packages[""].version', read: (root) => readJson(root, 'package-lock.json').packages[''].version },
  {
    file: '.claude-plugin/marketplace.json',
    field: 'plugins[0].version',
    read: (root) => readJson(root, '.claude-plugin/marketplace.json').plugins[0].version,
  },
  {
    file: 'docs/_data/pinned.yaml',
    field: 'skf_version',
    read: (root) => {
      const match = SKF_VERSION_LINE.exec(fs.readFileSync(path.join(root, 'docs/_data/pinned.yaml'), 'utf8'));
      if (!match) throw new Error('no top-level `skf_version: "<version>"` line');
      return match[1];
    },
  },
  { file: RECORD_FILE, field: '[bmod] version', read: (root) => parseToml(readRecord(root)).bmod.version },
];

/**
 * The version each place holds: [{file, field, version, error}], `version`
 * a string or null, and `error` set when the place could not be read.
 */
function readVersions(root) {
  return VERSION_PLACES.map(({ file, field, read }) => {
    try {
      const version = read(root);
      if (typeof version !== 'string' || version === '') return { file, field, version: null, error: 'no version string' };
      return { file, field, version, error: null };
    } catch (error) {
      return { file, field, version: null, error: error.message };
    }
  });
}

/** One line per place that cannot be read or differs from package.json; empty when all five agree. */
function versionDrift(root) {
  const versions = readVersions(root);
  const [pkg] = versions;
  const problems = versions.filter((place) => place.error).map((place) => `${place.file} ${place.field}: cannot read: ${place.error}`);
  if (pkg.error) return problems;
  for (const place of versions.slice(1)) {
    if (!place.error && place.version !== pkg.version) {
      problems.push(`${place.file} ${place.field} is "${place.version}", but package.json version is "${pkg.version}"`);
    }
  }
  return problems;
}

// --- Commands ---

function stamp(root, version, write) {
  const problem = versionProblem(version);
  if (problem) throw new StampError(problem);
  const original = readRecord(root);
  let stamped;
  try {
    stamped = stampText(original, version);
  } catch (error) {
    if (error instanceof StampError) throw new StampError(`${RECORD_FILE}: ${error.message}`);
    throw error;
  }
  const was = parseToml(original).bmod.version;
  if (!write) {
    console.log(`Would stamp ${version} into ${RECORD_FILE} ([bmod] version is "${was}"). Nothing was written.`);
    return 0;
  }
  fs.writeFileSync(path.join(root, RECORD_FILE), stamped, 'utf8');
  // Read back what was written, as the upstream stamper does.
  const written = parseToml(readRecord(root)).bmod.version;
  if (written !== version) throw new StampError(`${RECORD_FILE}: wrote ${version}, but [bmod] version reads "${written}"`);
  console.log(`Stamped ${version} into ${RECORD_FILE} (was "${was}").`);
  return 0;
}

function check(root) {
  const problems = versionDrift(root);
  try {
    stampText(readRecord(root), STAMP_PROBE);
  } catch (error) {
    if (!(error instanceof StampError)) throw error;
    problems.push(`${RECORD_FILE}: cannot be stamped: ${error.message}`);
  }
  if (problems.length > 0) {
    console.error(`The version places are out of step:\n${problems.map((problem) => `  - ${problem}`).join('\n')}`);
    return 1;
  }
  const { version } = readVersions(root)[0];
  console.log(
    `All ${VERSION_PLACES.length} version fields in ${new Set(VERSION_PLACES.map((place) => place.file)).size} files hold ${version}.`,
  );
  return 0;
}

const USAGE = `Usage: node tools/stamp-bmod.js --version <version> [--check] [--root <dir>]
       node tools/stamp-bmod.js --check [--root <dir>]

  --version <version>   write <version> into ${RECORD_FILE} ([bmod] version)
  --check               with --version: the same checks, nothing written;
                        alone: every version place equals package.json, and
                        ${RECORD_FILE} can be stamped
  --root <dir>          work on another checkout`;

function parseArgs(argv) {
  const options = { version: null, check: false, root: path.join(__dirname, '..') };
  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index];
    switch (arg) {
      case '--check': {
        options.check = true;
        break;
      }
      case '--version':
      case '--root': {
        const value = argv[index + 1];
        if (value === undefined || value.startsWith('--')) throw new StampError(`${arg} needs a value.\n\n${USAGE}`, 2);
        options[arg.slice(2)] = value;
        index += 1;
        break;
      }
      case '--help':
      case '-h': {
        options.help = true;
        break;
      }
      default: {
        throw new StampError(`Unknown argument: ${arg}\n\n${USAGE}`, 2);
      }
    }
  }
  if (!options.help && options.version === null && !options.check) throw new StampError(`Give --version, --check or both.\n\n${USAGE}`, 2);
  return options;
}

function main(argv = process.argv.slice(2)) {
  try {
    const options = parseArgs(argv);
    if (options.help) {
      console.log(USAGE);
      return 0;
    }
    const root = path.resolve(options.root);
    if (options.version !== null) return stamp(root, options.version, !options.check);
    return check(root);
  } catch (error) {
    if (!(error instanceof StampError)) throw error;
    console.error(error.exitCode === 2 ? error.message : `error: ${error.message}`);
    return error.exitCode;
  }
}

if (require.main === module) {
  process.exitCode = main();
}

module.exports = {
  RECORD_FILE,
  STAMP_PROBE,
  StampError,
  VERSION_PLACES,
  main,
  readVersions,
  stampText,
  versionDrift,
  versionProblem,
};
