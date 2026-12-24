/**
 * Tests for the version places, tools/stamp-bmod.js and tools/stamp-install-tag.js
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
 *   usage error exits 2;
 * - the install commands users copy (`npx skills add ...#v<version>`): in
 *   this repository each one names the package.json version or, at a
 *   prerelease, the newest stable release of CHANGELOG.md, and no tracked
 *   file outside tools/stamp-install-tag.js's list holds one but the history
 *   (CHANGELOG.md, changes/, release-audits/, memory/) and the tests, and
 *   docs/_internal/RELEASING.md's table lists the same files; on
 *   throwaway checkouts a stable version is written into each of them and
 *   into nothing else, twice over with the same result, a prerelease writes
 *   nothing, and a place that lost or gained a command, or is gone, stops the
 *   run before any file is written.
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

const installTag = require('../tools/stamp-install-tag.js');
const stampBmod = require('../tools/stamp-bmod.js');

const REPO = path.join(__dirname, '..');
const TOOL = path.join(REPO, 'tools', 'stamp-bmod.js');
const INSTALL_TOOL = path.join(REPO, 'tools', 'stamp-install-tag.js');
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

test('every install command users copy names the newest stable release', () => {
  const expected = installTag.installVersion(REPO, installTag.packageVersion(REPO));
  const problems = installTag.installTagDrift(REPO, expected);
  assert.ok(problems.length === 0, `\n  ${problems.join('\n  ')}\n  Run node tools/stamp-install-tag.js --version ${expected}`);
});

// The history names the release each text was written for, and the tests hold fixtures; no release moves those.
const NOT_STAMPED = [':!CHANGELOG.md', ':!changes', ':!release-audits', ':!memory', ':!test', ':!tests'];

test('no file outside the list holds an install command with a release tag', () => {
  const grep = spawnSync(
    'git',
    ['grep', '-lIE', String.raw`bmad-module-skill-forge[^[:space:]]*#v[0-9]+\.[0-9]+\.[0-9]+`, '--', '.', ...NOT_STAMPED],
    {
      cwd: REPO,
      encoding: 'utf8',
    },
  );
  assert.strictEqual(grep.status, 0, `git grep: ${grep.stderr}`);
  assert.deepStrictEqual(
    grep.stdout.trim().split('\n').sort(),
    installTag.INSTALL_PLACES.map((place) => place.file).sort(),
    'add the file to INSTALL_PLACES in tools/stamp-install-tag.js and to the git add of release.yaml, so each release moves its command',
  );
});

test("RELEASING.md's table lists each file with its number of install commands", () => {
  const releasing = fs.readFileSync(path.join(REPO, 'docs', '_internal', 'RELEASING.md'), 'utf8');
  const rows = [
    ...releasing.matchAll(
      /^\| `([^`]+)` +\| (\d+) install commands? \(stable only\) +\| `Move the install commands to the new tag` +\|$/gm,
    ),
  ];
  assert.deepStrictEqual(
    rows.map(([, file, commands]) => ({ file, commands: Number(commands) })),
    installTag.INSTALL_PLACES.map(({ file, commands }) => ({ file, commands })),
  );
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

// --- The install commands, on throwaway checkouts ---

const ADD = 'npx skills add armelhbobdad/bmad-module-skill-forge#v';
// What no release moves: BMAD's own tag, a placeholder, the x.y form, BMAD v6's @ pin and a fork's tag.
const UNMOVED = [
  'npx skills add bmad-code-org/BMAD-METHOD/skills/core-tools#v7.2.1 --skill "*"',
  `\`${ADD}<version> --skill "*"\` or \`${ADD}14.x.y\``,
  '--custom-source https://github.com/armelhbobdad/bmad-module-skill-forge@v12.0.1',
  'npx skills add someone/bmad-module-skill-forge#v13.0.0',
].join('\n');

/** A checkout at package version `version` whose CHANGELOG.md's newest stable release is `stable`, and whose docs install `tag`. */
function makeDocs(version, stable, tag = stable) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'skf-install-tag-'));
  tmpRoots.push(root);
  writeFile(root, 'package.json', json({ name: 'toy', version }));
  writeFile(
    root,
    'CHANGELOG.md',
    `# Changelog\n\n## [Unreleased]\n\n## [${stable}](x) (2026-12-18)\n\n${ADD}13.0.0\n\n## [13.0.0](x) (2026-12-12)\n`,
  );
  for (const { file, commands } of installTag.INSTALL_PLACES) {
    // The first command quotes its source, as the docs do; the second is in the form BMAD's installer takes, at the end of a sentence.
    const lines = [
      `npx skills@~1.12.2 add "armelhbobdad/bmad-module-skill-forge#v${tag}" --skill "*"`,
      `Or \`npx bmad-method install -m armelhbobdad/bmad-module-skill-forge/skills#v${tag}\`.`,
    ];
    writeFile(root, file, `${UNMOVED}\r\n${lines.slice(0, commands).join('\n')}\n`);
  }
  return root;
}

function runInstall(root, ...args) {
  const result = spawnSync(process.execPath, [INSTALL_TOOL, ...args, '--root', root], { encoding: 'utf8' });
  return { status: result.status, out: `${result.stdout}${result.stderr}` };
}

/** Every file of a makeDocs checkout, by name. */
const docsOf = (root) =>
  Object.fromEntries(
    ['package.json', 'CHANGELOG.md', ...installTag.INSTALL_PLACES.map((place) => place.file)].map((file) => [
      file,
      fs.readFileSync(path.join(root, file), 'utf8'),
    ]),
  );

test('a stable version goes into every install command and nothing else, and a second run changes nothing', () => {
  for (const [was, version] of [
    ['14.1.0', '14.1.1'],
    ['14.1.0', '14.2.0'],
    ['14.9.0', '15.0.0'],
    ['14.0.0-rc.1', '14.0.0'],
  ]) {
    const root = makeDocs(version, '14.1.0', was);
    const result = runInstall(root, '--version', version);
    assert.strictEqual(result.status, 0, result.out);
    assert.ok(result.out.includes(`docs/getting-started.md:6  v${was} -> v${version}`), result.out);
    assert.ok(result.out.includes(`Stamped v${version} into 7 install commands in 6 files.`), result.out);
    const after = docsOf(root);
    assert.deepStrictEqual(after, docsOf(makeDocs(version, '14.1.0', version)), version);
    assert.strictEqual(runInstall(root, '--version', version).status, 0);
    assert.deepStrictEqual(docsOf(root), after, 'the second run');
    assert.strictEqual(runInstall(root, '--check').status, 0);
  }
});

test('a prerelease leaves the install commands on the newest stable release', () => {
  for (const version of ['14.2.0-rc.0', '14.1.1-alpha.0', '15.0.0-beta.3']) {
    const root = makeDocs(version, '14.1.0');
    const before = docsOf(root);
    const result = runInstall(root, '--version', version);
    assert.strictEqual(result.status, 0, result.out);
    assert.ok(result.out.includes(`${version} is a prerelease: every install command stays on v14.1.0`), result.out);
    assert.deepStrictEqual(docsOf(root), before);
    const check = runInstall(root, '--check');
    assert.strictEqual(check.status, 0, check.out);
    assert.ok(check.out.includes('Every install command names v14.1.0'), check.out);
    // A prerelease whose docs already name it, or an older release, is refused.
    for (const tag of [version, '14.0.0']) {
      const wrong = runInstall(makeDocs(version, '14.1.0', tag), '--version', version);
      assert.strictEqual(wrong.status, 1, wrong.out);
      assert.ok(wrong.out.includes(`README.md:5 installs v${tag}, but the newest stable release is v14.1.0`), wrong.out);
    }
  }
});

test('--check names each install command that another release left behind', () => {
  const result = runInstall(makeDocs('14.1.0', '14.1.0', '14.0.0'), '--check');
  assert.strictEqual(result.status, 1, result.out);
  assert.strictEqual(result.out.match(/ installs v14\.0\.0, but the newest stable release is v14\.1\.0/g).length, 7, result.out);
});

test('--version with --check writes no install command', () => {
  const root = makeDocs('14.1.1', '14.1.0');
  const before = docsOf(root);
  const result = runInstall(root, '--version', '14.1.1', '--check');
  assert.strictEqual(result.status, 0, result.out);
  assert.ok(result.out.includes('Would stamp v14.1.1 into 7 install commands in 6 files. Nothing was written.'), result.out);
  assert.deepStrictEqual(docsOf(root), before);
});

test('a place that lost or gained an install command, or is gone, stops the stamp before any file is written', () => {
  const last = installTag.INSTALL_PLACES.at(-1).file;
  const breaks = {
    'found 0': (root) => writeFile(root, last, 'npx skills add armelhbobdad/bmad-module-skill-forge --skill "*"\n'),
    'found 2 (line 5: v14.1.0, line 6: v13.0.0)': (root) => fs.appendFileSync(path.join(root, last), `${ADD}13.0.0\n`),
    'cannot read': (root) => fs.rmSync(path.join(root, last)),
  };
  for (const [says, spoil] of Object.entries(breaks)) {
    const root = makeDocs('14.1.1', '14.1.0');
    const first = fs.readFileSync(path.join(root, 'README.md'), 'utf8');
    spoil(root);
    for (const args of [['--version', '14.1.1'], ['--check']]) {
      const result = runInstall(root, ...args);
      assert.strictEqual(result.status, 1, result.out);
      assert.ok(result.out.includes(`${last}: `) && result.out.includes(says), result.out);
      assert.strictEqual(fs.readFileSync(path.join(root, 'README.md'), 'utf8'), first, says);
    }
  }
});

test('an old release a place keeps on purpose neither moves nor counts', () => {
  const text = `${ADD}13.0.1 rolls back\n${ADD}14.1.0 installs\n`;
  assert.deepStrictEqual(installTag.installCommands(text, ['13.0.1']), [{ line: 2, version: '14.1.0' }]);
  assert.strictEqual(installTag.stampText(text, '14.1.1', ['13.0.1']), text.replace('14.1.0', '14.1.1'));
});

test('a bad version, a prerelease with no stable release behind it and usage errors stop the install stamp', () => {
  const root = makeDocs('14.1.0', '14.1.0');
  for (const version of ['v14.1.1', '14.1', '14.1.1+build.1'])
    assert.strictEqual(runInstall(root, '--version', version).status, 1, version);
  writeFile(root, 'CHANGELOG.md', '# Changelog\n\n## [Unreleased]\n\n## [1.0.0-rc.1](x) (2026-04-21)\n');
  const unknown = runInstall(root, '--version', '14.2.0-rc.0');
  assert.strictEqual(unknown.status, 1, unknown.out);
  assert.ok(unknown.out.includes('CHANGELOG.md has no "## [X.Y.Z]" heading'), unknown.out);
  for (const args of [[], ['--version'], ['--bogus'], ['extra', '--check']]) {
    assert.strictEqual(runInstall(root, ...args).status, 2, args.join(' '));
  }
});

for (const root of tmpRoots) fs.rmSync(root, { recursive: true, force: true });

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
