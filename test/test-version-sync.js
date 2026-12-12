/**
 * Tests for the version places and tools/stamp-bmod.js
 *
 * A release writes its version into five files, and they must stay equal:
 * package.json, package-lock.json (its `version` and `packages[""].version`),
 * .claude-plugin/marketplace.json (`plugins[0].version`),
 * docs/_data/pinned.yaml (`skf_version`) and skills/bmod-skf/bmod.toml
 * (`[bmod] version`, the module record BMAD's update check reads on main).
 * These tests pin:
 * - this repository: package-lock.json, pinned.yaml and bmod.toml hold the
 *   package.json version (test/test-bmod-record.js holds marketplace.json to
 *   it), the list of places names those five files, and the record can be
 *   stamped;
 * - the stamp rule, ported from BMAD's stamp_release.py (`stamp_text` and
 *   `version_problem` in validate_manifests.py): only the `version` line of
 *   the `[bmod]` table changes, byte for byte, its comment, line ending and
 *   any other table's `version` kept; a file with no `[bmod]` header or two,
 *   no `version` line in it or two (one inside a multi-line string
 *   counts), a version only in a sub-table, a single-quoted version or
 *   invalid TOML is refused; a version that is not SemVer, carries build
 *   metadata or `-dev` is refused;
 * - the command on throwaway checkouts: `--version` writes, `--version
 *   --check` writes nothing, a refused stamp leaves the file as it was,
 *   `--check` alone passes when the five agree and names each place that
 *   differs, cannot be read, or a record that cannot be stamped, and a
 *   usage error exits 2.
 *
 * `npm run test:changes-tool` runs this file after test/test-release-state.js,
 * so the required em-dash job runs it on every pull request.
 *
 * Usage: node test/test-version-sync.js
 */

const assert = require('node:assert');
const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const stampBmod = require('../tools/stamp-bmod.js');

const REPO = path.join(__dirname, '..');
const TOOL = path.join(REPO, 'tools', 'stamp-bmod.js');
const RECORD = stampBmod.RECORD_FILE;

let passed = 0;
let failed = 0;
const tmpRoots = [];

function test(name, fn) {
  try {
    fn();
    passed += 1;
    console.log(`\u001B[32m✓\u001B[0m ${name}`);
  } catch (error) {
    failed += 1;
    console.log(`\u001B[31m✗\u001B[0m ${name}`);
    console.log(`  ${error.message}`);
  }
}

function refuses(fn, pattern) {
  assert.throws(fn, (error) => error instanceof stampBmod.StampError && pattern.test(error.message));
}

// --- This repository ---

test('package-lock.json, pinned.yaml and bmod.toml hold the package.json version', () => {
  const versions = stampBmod.readVersions(REPO);
  const { version } = JSON.parse(fs.readFileSync(path.join(REPO, 'package.json'), 'utf8'));
  // marketplace.json is held to package.json by test/test-bmod-record.js.
  for (const place of versions.filter((candidate) => candidate.file !== '.claude-plugin/marketplace.json')) {
    assert.strictEqual(place.error, null, `${place.file} ${place.field}: ${place.error}`);
    assert.strictEqual(place.version, version, `${place.file} ${place.field}`);
  }
});

test('the version places are the five files a release writes, package.json first', () => {
  assert.deepStrictEqual(
    [...new Set(stampBmod.VERSION_PLACES.map((place) => place.file))],
    ['package.json', 'package-lock.json', '.claude-plugin/marketplace.json', 'docs/_data/pinned.yaml', 'skills/bmod-skf/bmod.toml'],
  );
});

test("this repository's bmod.toml can be stamped", () => {
  const text = fs.readFileSync(path.join(REPO, RECORD), 'utf8');
  const stamped = stampBmod.stampText(text, stampBmod.STAMP_PROBE);
  assert.notStrictEqual(stamped, text);
  assert.strictEqual(stamped.split('\n').length, text.split('\n').length);
});

// --- The stamp rule ---

const RECORD_TEXT = [
  '# The whole module.',
  '',
  '[bmod]',
  'code = "toy"',
  'version = "1.2.3"   # stamped by the release',
  'update_source = "github:owner/repo/skills"',
  'skills = [',
  '  "toy-a",',
  ']',
  '',
  '[bmod.config_defaults]',
  'version = "not the record version"',
  '',
  '[[bmod.config_questions]]',
  'key = "folder"',
  '',
].join('\n');

test('only the version line of [bmod] changes, its comment kept, a sub-table version left alone', () => {
  const stamped = stampBmod.stampText(RECORD_TEXT, '13.0.0-rc.0');
  assert.strictEqual(stamped, RECORD_TEXT.replace('version = "1.2.3"', 'version = "13.0.0-rc.0"'));
  assert.ok(stamped.includes('version = "not the record version"'));
});

test('CRLF line endings and odd spacing around the key are kept', () => {
  const text = '[ bmod ]  # the record\r\n  version  =  "1.0.0"\r\ncode = "toy"\r\n';
  assert.strictEqual(stampBmod.stampText(text, '2.0.0'), '[ bmod ]  # the record\r\n  version  =  "2.0.0"\r\ncode = "toy"\r\n');
});

test('a last line with no newline is stamped', () => {
  assert.strictEqual(stampBmod.stampText('[bmod]\nversion = "1.0.0"', '1.0.1'), '[bmod]\nversion = "1.0.1"');
});

test('no [bmod] header, or two, is refused', () => {
  refuses(() => stampBmod.stampText('[other]\nversion = "1.0.0"\n', '2.0.0'), /exactly one '\[bmod\]' table header line, found 0/);
  refuses(() => stampBmod.stampText('[bmod]\nversion = "1.0.0"\n[bmod]\n', '2.0.0'), /exactly one '\[bmod\]' table header line, found 2/);
});

test('no version line inside [bmod], or one only in a sub-table, is refused', () => {
  refuses(() => stampBmod.stampText('[bmod]\ncode = "toy"\n', '2.0.0'), /exactly one 'version = "\.\.\."' line inside \[bmod\], found 0/);
  refuses(() => stampBmod.stampText('[bmod]\ncode = "toy"\n[bmod.sub]\nversion = "1.0.0"\n', '2.0.0'), /line inside \[bmod\], found 0/);
  refuses(() => stampBmod.stampText('[other]\nversion = "9"\n[bmod]\ncode = "toy"\n', '2.0.0'), /line inside \[bmod\], found 0/);
});

test('a single-quoted version is refused: the rule rewrites only a basic string', () => {
  refuses(() => stampBmod.stampText("[bmod]\nversion = '1.0.0'\n", '2.0.0'), /found 0/);
});

test('a version-like line inside a multi-line string counts, so the file is refused', () => {
  const text = '[bmod]\nnote = """\nversion = "2"\n"""\nversion = "1.0.0"\n';
  refuses(() => stampBmod.stampText(text, '2.0.0'), /inside \[bmod\], found 2/);
});

test('a file that is not valid TOML is refused', () => {
  refuses(() => stampBmod.stampText('[bmod]\nversion = "1.0.0"\ncode = \n', '2.0.0'), /not valid TOML/);
});

test('the version rule: SemVer with an optional prerelease, no build metadata, no -dev', () => {
  for (const good of ['13.0.0', '13.0.0-rc.0', '13.0.0-alpha.1', '0.0.0-stamp-check', '1.0.0-x-y.0']) {
    assert.strictEqual(stampBmod.versionProblem(good), null, good);
  }
  const bad = {
    'v13.0.0': /must be SemVer/,
    '13.0': /must be SemVer/,
    '01.0.0': /must be SemVer/,
    '13.0.0-01': /must be SemVer/,
    '': /must be SemVer/,
    '13.0.0+build.1': /ignores build metadata.*compares equal to "13\.0\.0"/,
    '13.0.0-dev.1': /cannot order "-dev"/,
    '13.0.0-rc.0-DEV': /cannot order "-dev"/,
  };
  for (const [version, pattern] of Object.entries(bad)) {
    const problem = stampBmod.versionProblem(version);
    assert.ok(problem && pattern.test(problem), `${version}: ${problem}`);
  }
});

// --- The command, on throwaway checkouts ---

function writeFile(root, rel, body) {
  const full = path.join(root, ...rel.split('/'));
  fs.mkdirSync(path.dirname(full), { recursive: true });
  fs.writeFileSync(full, body);
}

const json = (data) => `${JSON.stringify(data, null, 2)}\n`;

/** A checkout holding the five version places, each at `version` unless `at` names another for one file. */
function makeTree(version, at = {}) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'skf-version-sync-'));
  tmpRoots.push(root);
  const v = (file) => at[file] || version;
  writeFile(root, 'package.json', json({ name: 'toy', version: v('package.json') }));
  writeFile(
    root,
    'package-lock.json',
    json({ name: 'toy', version: v('package-lock.json'), lockfileVersion: 3, packages: { '': { name: 'toy', version: v('lock-root') } } }),
  );
  writeFile(root, '.claude-plugin/marketplace.json', json({ plugins: [{ name: 'toy', version: v('.claude-plugin/marketplace.json') }] }));
  writeFile(root, 'docs/_data/pinned.yaml', `# anchors\nskf_version: "${v('docs/_data/pinned.yaml')}"\noh_my_skills_path: "../x"\n`);
  writeFile(root, RECORD, RECORD_TEXT.replace('1.2.3', v(RECORD)));
  return root;
}

function runStamp(root, ...args) {
  const result = spawnSync(process.execPath, [TOOL, ...args, '--root', root], { encoding: 'utf8' });
  return { status: result.status, out: `${result.stdout}${result.stderr}` };
}

const recordOf = (root) => fs.readFileSync(path.join(root, ...RECORD.split('/')), 'utf8');

test('--version writes the record and says what it was', () => {
  const root = makeTree('12.0.1');
  const result = runStamp(root, '--version', '13.0.0-rc.0');
  assert.strictEqual(result.status, 0, result.out);
  assert.ok(result.out.includes(`Stamped 13.0.0-rc.0 into ${RECORD} (was "12.0.1").`), result.out);
  assert.strictEqual(recordOf(root), RECORD_TEXT.replace('1.2.3', '13.0.0-rc.0'));
});

test('a byte-order mark is dropped, as the upstream stamper reads and writes the file', () => {
  const root = makeTree('12.0.1');
  writeFile(root, RECORD, `\uFEFF${RECORD_TEXT}`);
  assert.strictEqual(runStamp(root, '--version', '13.0.0').status, 0);
  assert.strictEqual(recordOf(root), RECORD_TEXT.replace('1.2.3', '13.0.0'));
});

test('--version with --check writes nothing', () => {
  const root = makeTree('12.0.1');
  const before = recordOf(root);
  const result = runStamp(root, '--version', '13.0.0-rc.0', '--check');
  assert.strictEqual(result.status, 0, result.out);
  assert.ok(result.out.includes(`Would stamp 13.0.0-rc.0 into ${RECORD} ([bmod] version is "12.0.1"). Nothing was written.`), result.out);
  assert.strictEqual(recordOf(root), before);
});

test('a refused version or record leaves the file as it was, exit 1', () => {
  const root = makeTree('12.0.1');
  const before = recordOf(root);
  const plus = runStamp(root, '--version', '13.0.0+1');
  assert.strictEqual(plus.status, 1, plus.out);
  assert.ok(plus.out.includes('ignores build metadata'), plus.out);
  writeFile(root, RECORD, `${before}\n[bmod]\n`);
  const twice = runStamp(root, '--version', '13.0.0');
  assert.strictEqual(twice.status, 1, twice.out);
  assert.ok(twice.out.includes(`error: ${RECORD}: expected exactly one '[bmod]' table header line, found 2`), twice.out);
  assert.strictEqual(recordOf(root), `${before}\n[bmod]\n`);
});

test('--check passes when the five files agree', () => {
  const result = runStamp(makeTree('13.0.0-rc.1'), '--check');
  assert.strictEqual(result.status, 0, result.out);
  assert.ok(result.out.includes('All 6 version fields in 5 files hold 13.0.0-rc.1.'), result.out);
});

test('--check names every place that differs from package.json', () => {
  for (const [file, label] of [
    [RECORD, `${RECORD} [bmod] version`],
    ['package-lock.json', 'package-lock.json version'],
    ['lock-root', 'package-lock.json packages[""].version'],
    ['.claude-plugin/marketplace.json', '.claude-plugin/marketplace.json plugins[0].version'],
    ['docs/_data/pinned.yaml', 'docs/_data/pinned.yaml skf_version'],
  ]) {
    const result = runStamp(makeTree('13.0.0', { [file]: '12.0.1' }), '--check');
    assert.strictEqual(result.status, 1, `${file}: ${result.out}`);
    assert.ok(result.out.includes(`${label} is "12.0.1", but package.json version is "13.0.0"`), result.out);
    assert.strictEqual(result.out.match(/ is "12\.0\.1"/g).length, 1, result.out);
  }
});

test('--check names a place it cannot read, and a record it cannot stamp', () => {
  const missing = makeTree('13.0.0');
  fs.rmSync(path.join(missing, 'docs', '_data', 'pinned.yaml'));
  const gone = runStamp(missing, '--check');
  assert.strictEqual(gone.status, 1, gone.out);
  assert.ok(gone.out.includes('docs/_data/pinned.yaml skf_version: cannot read:'), gone.out);
  const unquoted = makeTree('13.0.0');
  writeFile(unquoted, 'docs/_data/pinned.yaml', 'skf_version: 13.0.0\n');
  assert.ok(runStamp(unquoted, '--check').out.includes('no top-level `skf_version: "<version>"` line'));
  const twoLines = makeTree('13.0.0');
  writeFile(
    twoLines,
    RECORD,
    RECORD_TEXT.replace('1.2.3', '13.0.0').replace('code = "toy"', 'code = "toy"\nnote = """\nversion = "x"\n"""'),
  );
  const result = runStamp(twoLines, '--check');
  assert.strictEqual(result.status, 1, result.out);
  assert.ok(
    result.out.includes(`${RECORD}: cannot be stamped: expected exactly one 'version = "..."' line inside [bmod], found 2`),
    result.out,
  );
});

test('usage errors exit 2', () => {
  const root = makeTree('13.0.0');
  for (const args of [[], ['--version'], ['--version', '--check'], ['--bogus']]) {
    assert.strictEqual(runStamp(root, ...args).status, 2, args.join(' '));
  }
});

for (const root of tmpRoots) fs.rmSync(root, { recursive: true, force: true });

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
