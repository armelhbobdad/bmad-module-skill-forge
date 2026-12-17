/**
 * CLI Pin Tests - `npx bmad-module-skill-forge pin`
 *
 * pin prints the skills CLI command that moves a Skill Forge install pinned
 * to a release tag to the newest stable release of its major, and runs it
 * only with --yes. Every run answers the npm registry from a fake version
 * list (a --require preload replaces https.get), never the live registry,
 * and runs with HOME and USERPROFILE set to a temp folder. Covers:
 * - newestInMajor: stays in the major, skips prereleases, build metadata and
 *   deprecated versions, and compares by semver (14.10.0 after 14.9.0)
 * - readLockPin: a release tag, a prerelease tag, a commit, another ref,
 *   the default branch, a local folder or a fork, a GitHub URL source, no
 *   lock or no entry
 * - A project pinned to v14.0.2 is told the exact line for the newest 14.x
 *   and never a 15.x one, with a note on the newer major; the run changes
 *   nothing; an install at the newest, or past it, has nothing to move
 * - The registry cannot be read (a network error, HTTP 500, no answer, an
 *   answer that is not JSON): exit 1 and a message naming the releases page,
 *   and with --yes nothing runs
 * - No install, an install from the default branch or a local folder: no
 *   registry read; a record with no version and no lock entry: exit 1
 * - A lock on a prerelease tag moves to the newest stable release of its
 *   major, never to another prerelease; a lock on a commit gets the add line
 *   too, and never the claim that npx skills update moves it (the skills CLI
 *   resolves a tag or a commit to the same commit again); a branch lock is
 *   told npx skills update
 * - An install in the home folder only gets -g
 * - --yes runs the exact line printed (a stub npx on PATH) and exits 1 when
 *   the skills CLI fails
 *
 * Usage: node test/test-cli-pin.js
 */

const path = require('node:path');
const os = require('node:os');
const { spawnSync } = require('node:child_process');
const fs = require('fs-extra');

const { newestInMajor, readLockPin } = require('../tools/cli/commands/pin');
const { RELEASES_URL } = require('../tools/cli/lib/version-check');

const colors = { reset: '\u001B[0m', green: '\u001B[32m', red: '\u001B[31m', yellow: '\u001B[33m', dim: '\u001B[2m' };
// eslint-disable-next-line no-control-regex -- the output is colored with chalk
const TERMINAL_ESCAPES = /\u001B\[[\d;?]*[A-Za-z]/g;
const IS_WINDOWS = process.platform === 'win32';
const REPOSITORY = 'armelhbobdad/bmad-module-skill-forge';
const CLI = path.join(__dirname, '..', 'tools', 'cli', 'skf-cli.js');

let passed = 0;
let failed = 0;

function assert(condition, testName, errorMessage = '') {
  if (condition) {
    console.log(`${colors.green}✓${colors.reset} ${testName}`);
    passed++;
  } else {
    console.log(`${colors.red}✗${colors.reset} ${testName}`);
    if (errorMessage) console.log(`  ${colors.dim}${errorMessage}${colors.reset}`);
    failed++;
  }
}

// The fake registry: SKF_TEST_REGISTRY names a JSON file holding the answer
// to the releases request ({ status, body }, { error }, { hang: true } or
// { raw }); the update notice's request gets an old version, so no notice
// prints. Each URL requested is appended to SKF_TEST_HTTP_LOG.
const PRELOAD = [
  "const fs = require('node:fs');",
  "const https = require('node:https');",
  "const { EventEmitter } = require('node:events');",
  'https.get = (url, options, callback) => {',
  String.raw`  fs.appendFileSync(process.env.SKF_TEST_HTTP_LOG, String(url) + '\n');`,
  '  const request = new EventEmitter();',
  '  request.destroy = () => {};',
  "  const latest = String(url).endsWith('/latest');",
  "  const answer = latest ? { status: 200, body: { version: '0.0.1' } } : JSON.parse(fs.readFileSync(process.env.SKF_TEST_REGISTRY, 'utf8'));",
  '  process.nextTick(() => {',
  "    if (answer.error) return request.emit('error', Object.assign(new Error('fake'), { code: answer.error }));",
  "    if (answer.hang) return request.emit('timeout');",
  '    const response = new EventEmitter();',
  '    response.statusCode = answer.status;',
  '    response.resume = () => {};',
  '    callback(response);',
  "    response.emit('data', answer.raw === undefined ? JSON.stringify(answer.body) : answer.raw);",
  "    response.emit('end');",
  '  });',
  '  return request;',
  '};',
  '',
].join('\n');

/** An abbreviated registry document listing `versions`, those in `deprecated` deprecated. */
function registry(versions, deprecated = []) {
  const doc = { name: 'bmad-module-skill-forge', 'dist-tags': {}, versions: {} };
  for (const version of versions) {
    doc.versions[version] = { name: 'bmad-module-skill-forge', version };
    if (deprecated.includes(version)) doc.versions[version].deprecated = 'Pulled - use a newer release';
  }
  return { status: 200, body: doc };
}

const VERSIONS = ['13.0.0', '13.0.1', '14.0.0', '14.0.1', '14.0.2', '14.1.0', '14.1.1', '14.2.0-rc.1', '15.0.0', '15.1.0-beta.0'];
// 14.1.1 is deprecated, so 14.1.0 is the newest 14.x to move to.
const FAKE = registry(VERSIONS, ['14.1.1']);

let root;
let counter = 0;

/** A project folder with the record at `version` (none when null) and, when given, a skills-lock.json entry. */
async function project({ version = '14.0.2', lock, folder = '.agents/skills', recordText } = {}) {
  const dir = path.join(root, `project-${++counter}`);
  await fs.ensureDir(dir);
  if (version !== null) {
    const text = recordText ?? `[bmod]\ncode = "skf"\nversion = "${version}"\n`;
    await fs.outputFile(path.join(dir, folder, 'bmod-skf', 'bmod.toml'), text);
  }
  if (lock !== undefined) {
    await fs.outputFile(path.join(dir, 'skills-lock.json'), JSON.stringify({ version: 2, skills: { 'bmod-skf': lock } }, null, 2));
  }
  return dir;
}

const COMMIT = '3c3e2b4890d2f6a8b1c5e7f9a0b2c4d6e8f0a1b2';

const tagged = (ref) => ({ source: REPOSITORY, sourceType: 'github', ref, skillPath: 'skills/bmod-skf/SKILL.md' });

/** Every file under `dir` with its text, for a "changes nothing" check. */
async function snapshot(dir) {
  const out = {};
  const walk = async (rel) => {
    for (const entry of await fs.readdir(path.join(dir, rel), { withFileTypes: true })) {
      const next = rel ? `${rel}/${entry.name}` : entry.name;
      if (entry.isDirectory()) await walk(next);
      else out[next] = await fs.readFile(path.join(dir, next), 'utf8');
    }
  };
  await walk('');
  return JSON.stringify(out);
}

/** Run pin in `cwd` with the registry answering `answer`; returns status, output and the URLs requested. */
async function runPin(cwd, answer, { args = [], home, env = {} } = {}) {
  const tag = ++counter;
  const registryFile = path.join(root, `registry-${tag}.json`);
  const httpLog = path.join(root, `http-${tag}.log`);
  await fs.writeFile(registryFile, JSON.stringify(answer ?? { error: 'UNUSED' }));
  await fs.writeFile(httpLog, '');
  const homeDir = home ?? path.join(root, 'empty-home');
  await fs.ensureDir(homeDir);
  const run = spawnSync(process.execPath, ['--require', path.join(root, 'preload.js'), CLI, 'pin', ...args], {
    cwd,
    env: { ...process.env, HOME: homeDir, USERPROFILE: homeDir, SKF_TEST_REGISTRY: registryFile, SKF_TEST_HTTP_LOG: httpLog, ...env },
    encoding: 'utf8',
    timeout: 60_000,
  });
  const output = `${run.stdout || ''}${run.stderr || ''}`.replaceAll(TERMINAL_ESCAPES, '');
  const urls = (await fs.readFile(httpLog, 'utf8')).split('\n').filter(Boolean);
  return { status: run.status, error: run.error, output, fetched: urls.includes(RELEASES_URL) };
}

/** The `npx skills add` lines an output names. */
function addLines(output) {
  return [...output.matchAll(/npx skills add \S+ --skill "\*"(?: -g)?/g)].map((match) => match[0]);
}

function testNewestInMajor() {
  console.log(`${colors.yellow}newestInMajor${colors.reset}`);
  const list = (versions, deprecated = []) =>
    versions.map((version) => ({ version, deprecated: deprecated.includes(version) ? 'x' : null }));
  assert(newestInMajor(list(VERSIONS, ['14.1.1']), 14) === '14.1.0', 'skips a deprecated version and a prerelease, stays in 14');
  assert(newestInMajor(list(VERSIONS), 14) === '14.1.1', 'takes the newest stable 14.x when none is deprecated');
  assert(newestInMajor(list(['14.9.0', '14.10.0', '14.2.0']), 14) === '14.10.0', 'compares by semver, not as text');
  assert(newestInMajor(list(['14.0.2', '14.3.0+build.1', 'v14.4.0', '14.5']), 14) === '14.0.2', 'takes only a plain x.y.z');
  assert(newestInMajor(list(['15.0.0-rc.1', '14.0.2']), 15) === null, 'null when the major has no stable release');
  assert(newestInMajor(list(VERSIONS), null) === '15.0.0', 'any major when none is given');
}

async function testReadLockPin() {
  console.log(`\n${colors.yellow}readLockPin${colors.reset}`);
  const read = async (lock) => readLockPin(await project({ lock }));
  assert(JSON.stringify(await read(tagged('v14.0.2'))) === '{"tag":"v14.0.2"}', 'a release tag');
  assert(JSON.stringify(await read(tagged('main'))) === '{"ref":"main"}', 'another ref');
  assert(JSON.stringify(await read(tagged('next/v15'))) === '{"ref":"next/v15"}', 'a branch is another ref');
  assert(JSON.stringify(await read(tagged('v14.1.0-rc.1'))) === '{"tag":"v14.1.0-rc.1"}', 'a prerelease tag is a tag pin');
  assert(JSON.stringify(await read(tagged(COMMIT))) === `{"commit":"${COMMIT}"}`, 'a 40-hex ref is a commit');
  assert(JSON.stringify(await read(tagged(COMMIT.slice(0, 12)))) === `{"ref":"${COMMIT.slice(0, 12)}"}`, 'a short hex ref is another ref');
  assert(JSON.stringify(await read({ source: REPOSITORY, sourceType: 'github' })) === '{"branch":true}', 'no ref: the default branch');
  assert(
    JSON.stringify(await read({ ...tagged('v14.0.2'), source: `https://github.com/${REPOSITORY}.git` })) === '{"tag":"v14.0.2"}',
    'a GitHub URL source',
  );
  assert(
    JSON.stringify(await read({ source: '../skf/skills', sourceType: 'local' })) === '{"source":"../skf/skills"}',
    'a local folder is another source',
  );
  assert((await read({ ...tagged('v14.0.2'), source: 'someone/fork' })).source === 'someone/fork', 'a fork is another source');
  assert((await readLockPin(await project())) === null, 'null with no skills-lock.json');
  const other = await project();
  await fs.writeFile(path.join(other, 'skills-lock.json'), '{"version":2,"skills":{"bmad":{}}}');
  assert((await readLockPin(other)) === null, 'null with no entry for bmod-skf');
  await fs.writeFile(path.join(other, 'skills-lock.json'), '{not json');
  assert((await readLockPin(other)) === null, 'null when the lock is not JSON');
}

async function testPinnedProject() {
  console.log(`\n${colors.yellow}A project pinned to a tag${colors.reset}`);
  const dir = await project({ lock: tagged('v14.0.2') });
  const before = await snapshot(dir);
  const run = await runPin(dir, FAKE);
  assert(run.status === 0, 'pin exits 0', `${run.status} ${run.error || ''}\n${run.output}`);
  assert(
    JSON.stringify(addLines(run.output)) === JSON.stringify([`npx skills add ${REPOSITORY}#v14.1.0 --skill "*"`]),
    'it prints the one line for the newest stable, undeprecated 14.x',
    addLines(run.output).join('\n'),
  );
  assert(!/#v15/.test(run.output), 'it never names a 15.x tag');
  assert(run.output.includes('pinned to v14.0.2'), 'it names the pin from skills-lock.json');
  assert(
    run.output.includes('Skill Forge 15.0.0, a newer major') && run.output.includes('bmad-module-skill-forge@15 update'),
    'it notes the newer major',
  );
  assert(run.output.includes('bmad setup'), 'it names bmad setup as the next step');
  assert(run.output.includes('Add --yes'), 'it says --yes runs the line');
  assert(!run.output.includes('\u2014'), 'it prints no em dash');
  assert((await snapshot(dir)) === before, 'it changes nothing');

  const noLock = await runPin(await project(), FAKE);
  assert(
    addLines(noLock.output)[0] === `npx skills add ${REPOSITORY}#v14.1.0 --skill "*"`,
    'with no skills-lock.json it reads the record version',
  );

  const newest = await runPin(await project({ version: '14.1.0', lock: tagged('v14.1.0') }), FAKE);
  assert(newest.status === 0 && addLines(newest.output).length === 0, 'at the newest 14.x there is nothing to move');
  assert(newest.output.includes('nothing to move'), 'and it says so', newest.output);

  const past = await runPin(await project({ version: '14.1.1', lock: tagged('v14.1.1') }), FAKE);
  assert(
    past.status === 0 && past.output.includes('newer than 14.1.0'),
    'past the newest undeprecated 14.x there is nothing to move',
    past.output,
  );

  const rc = await runPin(await project({ version: '15.1.0-beta.0' }), FAKE);
  assert(
    rc.status === 0 && addLines(rc.output).length === 0,
    'a prerelease past the newest stable of its major has nothing to move',
    rc.output,
  );

  const thirteen = await runPin(await project({ version: '13.0.0', lock: tagged('v13.0.0') }), FAKE);
  assert(
    addLines(thirteen.output)[0] === `npx skills add ${REPOSITORY}#v13.0.1 --skill "*"`,
    'a 13.0.0 install moves to 13.0.1, not to 14',
  );
}

async function testPrereleaseAndCommitLocks() {
  console.log(`\n${colors.yellow}A lock on a prerelease tag or a commit${colors.reset}`);
  const rc = await runPin(await project({ version: '14.1.0-rc.1', lock: tagged('v14.1.0-rc.1') }), FAKE);
  assert(
    rc.status === 0 && JSON.stringify(addLines(rc.output)) === JSON.stringify([`npx skills add ${REPOSITORY}#v14.1.0 --skill "*"`]),
    'a v14.1.0-rc.1 lock moves to 14.1.0, the newest stable 14.x, not to 14.2.0-rc.1',
    rc.output,
  );
  assert(rc.fetched && rc.output.includes('pinned to v14.1.0-rc.1'), 'it reads the registry and names the prerelease pin', rc.output);
  assert(!rc.output.includes('npx skills update'), 'it never says npx skills update moves a tag', rc.output);

  const ahead = await runPin(await project({ version: '14.2.0-rc.1', lock: tagged('v14.2.0-rc.1') }), FAKE);
  assert(
    ahead.status === 0 && addLines(ahead.output).length === 0 && ahead.output.includes('newer than 14.1.0'),
    'a prerelease lock past the newest stable of its major has nothing to move',
    ahead.output,
  );

  const rcNoVersion = await runPin(await project({ recordText: '[bmod]\ncode = "skf"\n', lock: tagged('v14.1.0-rc.1') }), FAKE);
  assert(
    addLines(rcNoVersion.output)[0] === `npx skills add ${REPOSITORY}#v14.1.0 --skill "*"`,
    'a record with no version takes the prerelease tag',
    rcNoVersion.output,
  );

  const commit = await runPin(await project({ version: '14.0.2', lock: tagged(COMMIT) }), FAKE);
  assert(
    commit.status === 0 && JSON.stringify(addLines(commit.output)) === JSON.stringify([`npx skills add ${REPOSITORY}#v14.1.0 --skill "*"`]),
    'a commit lock gets the line that adds the newest 14.x at its tag',
    commit.output,
  );
  assert(commit.output.includes(`the commit ${COMMIT.slice(0, 12)}`), 'it names the commit', commit.output);
  assert(
    commit.output.includes('npx skills update keeps') && !commit.output.includes('updates it'),
    'it says npx skills update keeps the commit, never that it updates it',
    commit.output,
  );

  const commitAtNewest = await runPin(await project({ version: '14.1.0', lock: tagged(COMMIT) }), FAKE);
  assert(
    commitAtNewest.status === 0 && addLines(commitAtNewest.output).length === 0 && commitAtNewest.output.includes('nothing to move'),
    'a commit lock at the newest 14.x has nothing to move',
    commitAtNewest.output,
  );
  assert(
    commitAtNewest.output.includes('npx skills update keeps') && commitAtNewest.output.includes('at a release tag'),
    'and it says what moves a commit',
    commitAtNewest.output,
  );

  const commitOffline = await runPin(await project({ version: '14.0.2', lock: tagged(COMMIT) }), { error: 'ENOTFOUND' });
  assert(
    commitOffline.status === 1 && commitOffline.output.includes('ENOTFOUND') && commitOffline.output.includes(`#v14.x.y --skill "*"`),
    'a commit lock offline: exit 1, the reason and the line to fill in',
    commitOffline.output,
  );
  assert(
    commitOffline.output.includes(`the commit ${COMMIT.slice(0, 12)}`) && commitOffline.output.includes('npx skills update keeps'),
    'offline too, it names the commit and says npx skills update keeps it there',
    commitOffline.output,
  );

  const commitNoVersion = await runPin(await project({ recordText: '[bmod]\ncode = "skf"\n', lock: tagged(COMMIT) }), FAKE);
  assert(
    commitNoVersion.status === 1 && commitNoVersion.output.includes('names no release version') && !commitNoVersion.fetched,
    'a commit lock whose record names no version: exit 1, no registry read',
    commitNoVersion.output,
  );

  const newMajorRc = await runPin(await project({ version: '16.0.0-rc.1', lock: tagged('v16.0.0-rc.1') }), FAKE);
  assert(
    newMajorRc.status === 0 && addLines(newMajorRc.output).length === 0 && newMajorRc.output.includes('npm has no stable 16.x release'),
    'a release candidate of a major with no stable release: exit 0, nothing to move',
    newMajorRc.output,
  );

  const stub = await npxStub(0);
  const yes = await runPin(await project({ version: '14.0.2', lock: tagged(COMMIT) }), FAKE, { args: ['--yes'], env: stub.env });
  const logged = (await fs.pathExists(stub.log)) ? (await fs.readFile(stub.log, 'utf8')).trim() : '';
  assert(
    yes.status === 0 && logged.includes(`${REPOSITORY}#v14.1.0`),
    '--yes on a commit lock runs the add line',
    `${logged}\n${yes.output}`,
  );
}

async function testRegistryUnreadable() {
  console.log(`\n${colors.yellow}The registry cannot be read${colors.reset}`);
  const stub = await npxStub(0);
  for (const [label, answer, reason] of [
    ['a network error', { error: 'ENOTFOUND' }, 'ENOTFOUND'],
    ['HTTP 500', { status: 500, body: {} }, 'HTTP 500'],
    ['no answer', { hang: true }, 'no answer within'],
    ['an answer that is not JSON', { status: 200, raw: '<html>' }, 'not JSON'],
    ['an answer with no versions', { status: 200, body: { name: 'x' } }, 'lists no versions'],
  ]) {
    const dir = await project({ lock: tagged('v14.0.2') });
    const run = await runPin(dir, answer, { args: ['--yes'], env: stub.env });
    assert(run.status === 1, `${label}: pin exits 1`, `${run.status}\n${run.output}`);
    assert(run.output.includes(reason), `${label}: the message gives the reason`, run.output);
    assert(
      run.output.includes(`https://github.com/${REPOSITORY}/releases`) && run.output.includes(`#v14.x.y --skill "*"`),
      `${label}: it names the releases page and the line to fill in`,
    );
    assert(!(await fs.pathExists(stub.log)), `${label}: --yes runs nothing`);
  }
}

async function testNothingToRead() {
  console.log(`\n${colors.yellow}Installs with no pin to move${colors.reset}`);
  const none = await runPin(await project({ version: null }), FAKE);
  assert(none.status === 1 && none.output.includes('was found here'), 'no install: exit 1', none.output);
  assert(!none.fetched, 'no install: the registry is not read');

  const branch = await runPin(await project({ lock: { source: REPOSITORY, sourceType: 'github' } }), FAKE);
  assert(
    branch.status === 0 && branch.output.includes('the default branch') && branch.output.includes('npx skills update'),
    'the default branch: npx skills update',
    branch.output,
  );
  assert(!branch.fetched && addLines(branch.output).length === 0, 'the default branch: no registry read and no add line');

  const ref = await runPin(await project({ lock: tagged('next/v15') }), FAKE);
  assert(ref.status === 0 && ref.output.includes('the ref next/v15'), 'another ref: named, nothing to move', ref.output);
  assert(
    ref.output.includes('npx skills update') && !ref.fetched && addLines(ref.output).length === 0,
    'a branch ref: npx skills update, no registry read and no add line',
    ref.output,
  );

  const local = await runPin(await project({ lock: { source: '../skf/skills', sourceType: 'local' } }), FAKE);
  assert(
    local.status === 0 && local.output.includes('from ../skf/skills') && !local.fetched,
    'a local folder: nothing to move, no registry read',
    local.output,
  );

  const unversioned = await runPin(await project({ recordText: '[bmod]\ncode = "skf"\n' }), FAKE);
  assert(
    unversioned.status === 1 && unversioned.output.includes('names no release version'),
    'a record with no version and no lock: exit 1',
    unversioned.output,
  );

  const fromLock = await runPin(await project({ recordText: '[bmod]\ncode = "skf"\n', lock: tagged('v14.0.1') }), FAKE);
  assert(
    addLines(fromLock.output)[0] === `npx skills add ${REPOSITORY}#v14.1.0 --skill "*"`,
    'a record with no version takes the lock tag',
    fromLock.output,
  );
}

async function testGlobalInstall() {
  console.log(`\n${colors.yellow}An install in the home folder${colors.reset}`);
  const home = path.join(root, 'global-home');
  await fs.outputFile(path.join(home, '.agents', 'skills', 'bmod-skf', 'bmod.toml'), '[bmod]\ncode = "skf"\nversion = "14.0.0"\n');
  // A lock in the project folder describes a project install, not this one.
  const dir = await project({ version: null, lock: { source: '../elsewhere', sourceType: 'local' } });
  const run = await runPin(dir, FAKE, { home });
  assert(
    JSON.stringify(addLines(run.output)) === JSON.stringify([`npx skills add ${REPOSITORY}#v14.1.0 --skill "*" -g`]),
    'the line adds -g',
    run.output,
  );
}

/** A stub npx on a PATH of its own that logs its arguments and exits `code`. */
async function npxStub(code) {
  const dir = path.join(root, `npx-${++counter}`);
  const log = path.join(dir, 'npx.log');
  await fs.ensureDir(dir);
  if (IS_WINDOWS) {
    await fs.writeFile(path.join(dir, 'npx.cmd'), `@echo off\r\necho %*> "${log}"\r\nexit /b ${code}\r\n`);
  } else {
    await fs.writeFile(path.join(dir, 'npx'), `#!/bin/sh\nprintf '%s\\n' "$@" > '${log}'\nexit ${code}\n`, { mode: 0o755 });
  }
  const system = IS_WINDOWS ? [path.join(process.env.SystemRoot || String.raw`C:\Windows`, 'System32')] : ['/usr/bin', '/bin'];
  const PATH = [dir, path.dirname(process.execPath), ...system].join(path.delimiter);
  // Windows keeps the variable as Path: set both, so whichever the child reads is this one.
  return { dir, log, env: IS_WINDOWS ? { PATH, Path: PATH } : { PATH } };
}

async function testYesRunsTheLine() {
  console.log(`\n${colors.yellow}--yes runs the line${colors.reset}`);
  const ok = await npxStub(0);
  const run = await runPin(await project({ lock: tagged('v14.0.2') }), FAKE, { args: ['--yes'], env: ok.env });
  assert(run.status === 0, '--yes: pin exits 0 when the skills CLI does', `${run.status}\n${run.output}`);
  const logged = (await fs.pathExists(ok.log)) ? (await fs.readFile(ok.log, 'utf8')).trim() : '';
  const expected = IS_WINDOWS
    ? `skills add ${REPOSITORY}#v14.1.0 --skill "*"`
    : ['skills', 'add', `${REPOSITORY}#v14.1.0`, '--skill', '*'].join('\n');
  assert(logged === expected, '--yes: npx gets the exact line printed', JSON.stringify(logged));

  const fails = await npxStub(3);
  const failing = await runPin(await project({ lock: tagged('v14.0.2') }), FAKE, { args: ['--yes'], env: fails.env });
  assert(failing.status === 1 && failing.output.includes('did not finish'), '--yes: pin exits 1 when the skills CLI fails', failing.output);

  const idle = await npxStub(0);
  const upToDate = await runPin(await project({ version: '14.1.0', lock: tagged('v14.1.0') }), FAKE, { args: ['--yes'], env: idle.env });
  assert(upToDate.status === 0 && !(await fs.pathExists(idle.log)), '--yes with nothing to move runs nothing');
}

async function main() {
  root = path.join(os.tmpdir(), `skf-test-pin-${process.pid}-${Date.now()}`);
  await fs.ensureDir(root);
  await fs.writeFile(path.join(root, 'preload.js'), PRELOAD);
  try {
    testNewestInMajor();
    await testReadLockPin();
    await testPinnedProject();
    await testPrereleaseAndCommitLocks();
    await testRegistryUnreadable();
    await testNothingToRead();
    await testGlobalInstall();
    await testYesRunsTheLine();
  } finally {
    await fs.remove(root);
  }
  console.log(`\n  Passed: ${passed}\n  Failed: ${failed}\n`);
  process.exit(failed === 0 ? 0 : 1);
}

main().catch((error) => {
  console.error(error.stack || error.message);
  process.exit(1);
});
