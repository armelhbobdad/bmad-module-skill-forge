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
 *   too, and never the claim that the skills CLI's update moves it (it
 *   resolves a tag or a commit to the same commit again); a branch lock is
 *   told to run that update
 * - The command names the scope of the install: -p in the project, -g in the
 *   home folder, neither when the project is the home folder itself; the
 *   update steps' command to add Skill Forge again does the same
 * - --yes runs the exact line printed (a stub npx on PATH) and exits 1 when
 *   the skills CLI fails. When it exits 0, pin reads the lock and the records
 *   again: moved, or not (the person said No), or installed in the home
 *   folder instead, or already there before the run, which a Yes and a No
 *   leave alike
 * - Every skills CLI command pin gives to run comes with the note on the
 *   security review that install and update print
 * - No command printed or run carries a flag that answers the skills CLI's
 *   security review, and no line pin --yes prints around the run names one
 * - In a shell skills 1.12.2 takes for a coding agent's, by the signals it
 *   reads, the printed command comes with the advice to run it in a terminal
 *   no agent opened, and what to read first in a hosted shell; on a Node older
 *   than the skills CLI needs, one line says so. With --yes, which runs it at
 *   once, pin says after the run what happened instead: no security question
 *   was asked in such a shell, or this Node is not supported; when the run
 *   failed in such a shell, both pieces of advice and the skills.sh pages
 * - In a BMAD v6 project, whatever is installed, pin gives the lines update
 *   gives there and no skills CLI command, reads no registry, and runs nothing
 *   with --yes: exit 0, and 1 still when nothing is installed. When _bmad/skf/
 *   or its scripts/ cannot be read there, those lines say what to fix first,
 *   and name pin itself, not update, as the command to run again
 * - Every skills CLI command in tools/cli is built from the one constant in
 *   lib/skills-cli.js
 * - The update notice names pin for a project install pinned to a tag and for
 *   one only in the home folder, else update
 *
 * Usage: node test/test-cli-pin.js
 */

const path = require('node:path');
const os = require('node:os');
const { spawnSync } = require('node:child_process');
const fs = require('fs-extra');

const { newestInMajor, readLockPin } = require('../tools/cli/commands/pin');
const { SKILLS_CLI, SKILLS_CLI_NODE, runByAgent, skillsCli } = require('../tools/cli/lib/skills-cli');
const { FINDINGS_PAGES, addAgainCommand, commands, nodeNote, reviewNote } = require('../tools/cli/lib/steps');
const { RELEASES_URL } = require('../tools/cli/lib/version-check');

const colors = { reset: '\u001B[0m', green: '\u001B[32m', red: '\u001B[31m', yellow: '\u001B[33m', dim: '\u001B[2m' };
// eslint-disable-next-line no-control-regex -- the output is colored with chalk
const TERMINAL_ESCAPES = /\u001B\[[\d;?]*[A-Za-z]/g;
const IS_WINDOWS = process.platform === 'win32';
const REPOSITORY = 'armelhbobdad/bmad-module-skill-forge';
const CLI_FOLDER = path.join(__dirname, '..', 'tools', 'cli');
const CLI = path.join(CLI_FOLDER, 'skf-cli.js');
// The variables skills 1.12.2 tells an agent by: every run starts with none, whatever runs these tests.
const AGENT_SIGNALS = [
  'AI_AGENT',
  'CURSOR_TRACE_ID',
  'CURSOR_AGENT',
  'CURSOR_EXTENSION_HOST_ROLE',
  'GEMINI_CLI',
  'CODEX_SANDBOX',
  'CODEX_CI',
  'CODEX_THREAD_ID',
  'ANTIGRAVITY_AGENT',
  'AUGMENT_AGENT',
  'OPENCODE',
  'OPENCODE_CLIENT',
  'CLAUDECODE',
  'CLAUDE_CODE',
  'REPL_ID',
  'COPILOT_MODEL',
  'COPILOT_ALLOW_ALL',
  'COPILOT_GITHUB_TOKEN',
];
// The flags that answer the skills CLI's questions, or skip its review: -y in a group of short flags too.
const ANSWERS_THE_REVIEW = /(?:^|\s)(?:-[A-Za-z]*y[A-Za-z]*|--yes|--all|--bypass-audit)(?=[\s=]|$)/;
// The same flags named in a sentence, with a quote, a backtick or a stop beside them, and the name of the skills CLI's stop,
// whose own message gives them. A word or a path that only holds "-y" or "--all" is neither.
const NAMES_A_WAY_PAST = /bypass|SKILLS_AUDIT|--yes|(?<![\w/-])(?:-[A-Za-z]*y[A-Za-z]*|--all)(?![\w/-])/;

/** The line that adds Skill Forge again at `version`, as pin prints it: with -p for a project's install. */
const addLine = (version, flag = ' -p') => `npx ${SKILLS_CLI} add "${REPOSITORY}#v${version}" --skill "*"${flag}`;
/** The note on the security review, as it prints. */
const NOTE = reviewNote().join('\n').replaceAll(TERMINAL_ESCAPES, '');
/** How many times a run printed the note, and its last line, whole. */
const noted = (run) => run.output.split(NOTE).length - 1;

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
// { raw }); the update notice's request gets SKF_TEST_LATEST, or an old
// version, so no notice prints. Each URL requested is appended to
// SKF_TEST_HTTP_LOG. SKF_TEST_NODE is the Node version the run reports,
// SKF_TEST_FAIL_READDIR the folder of the project it has no permission to list,
// and SKF_TEST_FAIL_STAT the one it has no permission to reach a file in.
const PRELOAD = [
  "const fs = require('node:fs');",
  `const fsExtra = require(${JSON.stringify(require.resolve('fs-extra'))});`,
  'const readdir = fsExtra.readdir;',
  'fsExtra.readdir = async (target, ...rest) => {',
  '  const locked = process.env.SKF_TEST_FAIL_READDIR;',
  "  if (locked && String(target).replaceAll(String.fromCodePoint(92), '/').endsWith(`/${locked}`))",
  "    throw Object.assign(new Error('EACCES: injected by the test'), { code: 'EACCES' });",
  '  return readdir.call(fsExtra, target, ...rest);',
  '};',
  "for (const name of ['stat', 'lstat']) {",
  '  const look = fsExtra[name];',
  '  fsExtra[name] = async (target, ...rest) => {',
  '    const locked = process.env.SKF_TEST_FAIL_STAT;',
  "    if (locked && String(target).replaceAll(String.fromCodePoint(92), '/').includes(`/${locked}/`))",
  "      throw Object.assign(new Error('EACCES: injected by the test'), { code: 'EACCES' });",
  '    return look.call(fsExtra, target, ...rest);',
  '  };',
  '}',
  "const https = require('node:https');",
  "const { EventEmitter } = require('node:events');",
  'if (process.env.SKF_TEST_NODE)',
  "  Object.defineProperty(process, 'versions', { value: { ...process.versions, node: process.env.SKF_TEST_NODE } });",
  "const latestVersion = process.env.SKF_TEST_LATEST || '0.0.1';",
  'https.get = (url, options, callback) => {',
  String.raw`  fs.appendFileSync(process.env.SKF_TEST_HTTP_LOG, String(url) + '\n');`,
  '  const request = new EventEmitter();',
  '  request.destroy = () => {};',
  "  const latest = String(url).endsWith('/latest');",
  '  const answer = latest',
  '    ? { status: 200, body: { version: latestVersion } }',
  "    : JSON.parse(fs.readFileSync(process.env.SKF_TEST_REGISTRY, 'utf8'));",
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

/** Run pin (or `command`) in `cwd` with the registry answering `answer`; returns status, output and the URLs requested. */
async function runPin(cwd, answer, { args = [], home, env = {}, command = 'pin' } = {}) {
  const tag = ++counter;
  const registryFile = path.join(root, `registry-${tag}.json`);
  const httpLog = path.join(root, `http-${tag}.log`);
  await fs.writeFile(registryFile, JSON.stringify(answer ?? { error: 'UNUSED' }));
  await fs.writeFile(httpLog, '');
  const homeDir = home ?? path.join(root, 'empty-home');
  await fs.ensureDir(homeDir);
  const inherited = Object.fromEntries(Object.entries(process.env).filter(([name]) => !AGENT_SIGNALS.includes(name)));
  const run = spawnSync(process.execPath, ['--require', path.join(root, 'preload.js'), CLI, command, ...args], {
    cwd,
    env: { ...inherited, HOME: homeDir, USERPROFILE: homeDir, SKF_TEST_REGISTRY: registryFile, SKF_TEST_HTTP_LOG: httpLog, ...env },
    encoding: 'utf8',
    timeout: 60_000,
  });
  const output = `${run.stdout || ''}${run.stderr || ''}`.replaceAll(TERMINAL_ESCAPES, '');
  const urls = (await fs.readFile(httpLog, 'utf8')).split('\n').filter(Boolean);
  return { status: run.status, error: run.error, output, fetched: urls.includes(RELEASES_URL) };
}

/** The skills CLI add lines an output names, whatever runs the CLI and at whatever version, to the end of the line. */
function addLines(output) {
  return [...output.matchAll(/npx \S*skills\S* add [^\n]*/g)].map((match) => match[0].trimEnd());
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
    JSON.stringify(addLines(run.output)) === JSON.stringify([addLine('14.1.0')]),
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
  // pin is where the update notice sends an install pinned to a tag, so it says what update says of the review.
  assert(
    NOTE.includes('Before you answer the skills CLI:') && NOTE.includes(FINDINGS_PAGES) && noted(run) === 1,
    'it says once how to read the security review, with both skills.sh pages',
    run.output,
  );
  assert(
    run.output.indexOf(NOTE) > run.output.indexOf('Then ask your agent to run bmad setup'),
    'and says it after the last step',
    run.output,
  );

  const noLock = await runPin(await project(), FAKE);
  assert(addLines(noLock.output)[0] === addLine('14.1.0'), 'with no skills-lock.json it reads the record version');

  const newest = await runPin(await project({ version: '14.1.0', lock: tagged('v14.1.0') }), FAKE);
  assert(newest.status === 0 && addLines(newest.output).length === 0, 'at the newest 14.x there is nothing to move');
  assert(newest.output.includes('nothing to move') && noted(newest) === 0, 'and it says so, with no note on a review', newest.output);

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
  assert(addLines(thirteen.output)[0] === addLine('13.0.1'), 'a 13.0.0 install moves to 13.0.1, not to 14');
}

async function testPrereleaseAndCommitLocks() {
  console.log(`\n${colors.yellow}A lock on a prerelease tag or a commit${colors.reset}`);
  const rc = await runPin(await project({ version: '14.1.0-rc.1', lock: tagged('v14.1.0-rc.1') }), FAKE);
  assert(
    rc.status === 0 && JSON.stringify(addLines(rc.output)) === JSON.stringify([addLine('14.1.0')]),
    'a v14.1.0-rc.1 lock moves to 14.1.0, the newest stable 14.x, not to 14.2.0-rc.1',
    rc.output,
  );
  assert(rc.fetched && rc.output.includes('pinned to v14.1.0-rc.1'), 'it reads the registry and names the prerelease pin', rc.output);
  assert(!/skills\S* update/.test(rc.output), "it never says the skills CLI's update moves a tag", rc.output);

  const ahead = await runPin(await project({ version: '14.2.0-rc.1', lock: tagged('v14.2.0-rc.1') }), FAKE);
  assert(
    ahead.status === 0 && addLines(ahead.output).length === 0 && ahead.output.includes('newer than 14.1.0'),
    'a prerelease lock past the newest stable of its major has nothing to move',
    ahead.output,
  );

  const rcNoVersion = await runPin(await project({ recordText: '[bmod]\ncode = "skf"\n', lock: tagged('v14.1.0-rc.1') }), FAKE);
  assert(addLines(rcNoVersion.output)[0] === addLine('14.1.0'), 'a record with no version takes the prerelease tag', rcNoVersion.output);

  const commit = await runPin(await project({ version: '14.0.2', lock: tagged(COMMIT) }), FAKE);
  assert(
    commit.status === 0 && JSON.stringify(addLines(commit.output)) === JSON.stringify([addLine('14.1.0')]),
    'a commit lock gets the line that adds the newest 14.x at its tag',
    commit.output,
  );
  assert(commit.output.includes(`the commit ${COMMIT.slice(0, 12)}`), 'it names the commit', commit.output);
  assert(
    commit.output.includes(`npx ${SKILLS_CLI} update keeps`) && !commit.output.includes('updates it'),
    "it says the skills CLI's update keeps the commit, never that it updates it",
    commit.output,
  );

  const commitAtNewest = await runPin(await project({ version: '14.1.0', lock: tagged(COMMIT) }), FAKE);
  assert(
    commitAtNewest.status === 0 && addLines(commitAtNewest.output).length === 0 && commitAtNewest.output.includes('nothing to move'),
    'a commit lock at the newest 14.x has nothing to move',
    commitAtNewest.output,
  );
  assert(
    commitAtNewest.output.includes(`npx ${SKILLS_CLI} update keeps`) && commitAtNewest.output.includes('at a release tag'),
    'and it says what moves a commit',
    commitAtNewest.output,
  );

  const commitOffline = await runPin(await project({ version: '14.0.2', lock: tagged(COMMIT) }), { error: 'ENOTFOUND' });
  assert(
    commitOffline.status === 1 && commitOffline.output.includes('ENOTFOUND') && commitOffline.output.includes(addLine('14.x.y')),
    'a commit lock offline: exit 1, the reason and the line to fill in',
    commitOffline.output,
  );
  assert(
    commitOffline.output.includes(`the commit ${COMMIT.slice(0, 12)}`) && commitOffline.output.includes(`npx ${SKILLS_CLI} update keeps`),
    "offline too, it names the commit and says the skills CLI's update keeps it there",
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
      run.output.includes(`https://github.com/${REPOSITORY}/releases`) && run.output.includes(addLine('14.x.y')),
      `${label}: it names the releases page and the line to fill in`,
    );
    assert(noted(run) === 1, `${label}: the note on the review under that line`, run.output);
    assert(!(await fs.pathExists(stub.log)), `${label}: --yes runs nothing`);
  }
}

async function testNothingToRead() {
  console.log(`\n${colors.yellow}Installs with no pin to move${colors.reset}`);
  const none = await runPin(await project({ version: null }), FAKE);
  assert(none.status === 1 && none.output.includes('was found here'), 'no install: exit 1', none.output);
  assert(!none.fetched && noted(none) === 0, 'no install: the registry is not read, and there is no review to note');

  const branch = await runPin(await project({ lock: { source: REPOSITORY, sourceType: 'github' } }), FAKE);
  assert(
    branch.status === 0 && branch.output.includes('the default branch') && branch.output.includes(`npx ${SKILLS_CLI} update updates it`),
    "the default branch: the skills CLI's update",
    branch.output,
  );
  assert(!branch.fetched && addLines(branch.output).length === 0, 'the default branch: no registry read and no add line');
  assert(noted(branch) === 1, 'the default branch: the note on the review under the update command', branch.output);

  const ref = await runPin(await project({ lock: tagged('next/v15') }), FAKE);
  assert(ref.status === 0 && ref.output.includes('the ref next/v15'), 'another ref: named, nothing to move', ref.output);
  assert(
    ref.output.includes(`npx ${SKILLS_CLI} update updates it`) && !ref.fetched && addLines(ref.output).length === 0,
    "a branch ref: the skills CLI's update, no registry read and no add line",
    ref.output,
  );

  const local = await runPin(await project({ lock: { source: '../skf/skills', sourceType: 'local' } }), FAKE);
  assert(
    local.status === 0 && local.output.includes('from ../skf/skills') && !local.fetched && noted(local) === 0,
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
  assert(addLines(fromLock.output)[0] === addLine('14.1.0'), 'a record with no version takes the lock tag', fromLock.output);
}

async function testGlobalInstall() {
  console.log(`\n${colors.yellow}An install in the home folder${colors.reset}`);
  const home = path.join(root, 'global-home');
  await fs.outputFile(path.join(home, '.agents', 'skills', 'bmod-skf', 'bmod.toml'), '[bmod]\ncode = "skf"\nversion = "14.0.0"\n');
  // A lock in the project folder describes a project install, not this one.
  const dir = await project({ version: null, lock: { source: '../elsewhere', sourceType: 'local' } });
  const run = await runPin(dir, FAKE, { home });
  assert(JSON.stringify(addLines(run.output)) === JSON.stringify([addLine('14.1.0', ' -g')]), 'the line adds -g', run.output);
  assert(noted(run) === 1, 'and the note on the review comes under it', run.output);

  // Run in the home folder, both scopes share its skills folders: the skills CLI asks which one the install is.
  const inHome = await runPin(home, FAKE, { home });
  assert(
    JSON.stringify(addLines(inHome.output)) === JSON.stringify([addLine('14.1.0', '')]),
    'run in the home folder: no scope',
    inHome.output,
  );

  // The update steps add Skill Forge again at this package's version, in the same place. An install set up here, so they are update's.
  const setUp = async (options) => {
    const made = await project(options);
    await fs.outputFile(path.join(made, '_bmad', 'config.toml'), '[modules.skf]\nskills_output_folder = "{project-root}/skills"\n');
    await fs.outputFile(path.join(made, '_bmad', 'skf', 'scripts', 'skf-preflight.py'), '');
    return made;
  };
  const { version } = require('../package.json');
  for (const command of ['install', 'update']) {
    for (const [label, cwd, flag] of [
      ['a project install', await setUp({ version: '14.0.2' }), ' -p'],
      ['a home folder install', await setUp({ version: null }), ' -g'],
      ['both: the project install comes first', await setUp({ version: '14.0.2', folder: '.claude/skills' }), ' -p'],
    ]) {
      const steps = await runPin(cwd, FAKE, { home, command });
      assert(
        steps.output.includes('1. Add Skill Forge again at this version: ') &&
          JSON.stringify(addLines(steps.output)) === JSON.stringify([addLine(version, flag)]),
        `${command}, ${label}: the command to add it again has${flag}`,
        steps.output,
      );
    }
  }
  const fresh = await runPin(await project({ version: null }), FAKE, { command: 'install' });
  assert(
    addLines(fresh.output).length === 2 && addLines(fresh.output).every((line) => !/ -[pg]\b/.test(line)),
    'a first install names no scope: the skills CLI asks',
    fresh.output,
  );
}

/**
 * A stub npx on a PATH of its own that logs its arguments, writes `files`
 * (each path with its text, from the folder it runs in unless absolute), as
 * the skills CLI does when the person says Yes, and exits `code`.
 */
async function npxStub(code, files = {}) {
  const dir = path.join(root, `npx-${++counter}`);
  const log = path.join(dir, 'npx.log');
  await fs.ensureDir(dir);
  const copies = [];
  for (const [index, [file, text]] of Object.entries(files).entries()) {
    const from = path.join(dir, `file-${index}`);
    const to = path.normalize(file);
    await fs.writeFile(from, text);
    copies.push(
      IS_WINDOWS
        ? `if not exist "${path.dirname(to)}" mkdir "${path.dirname(to)}"\r\ncopy /y "${from}" "${to}" >nul\r\n`
        : `mkdir -p '${path.dirname(to)}'\ncp '${from}' '${to}'\n`,
    );
  }
  if (IS_WINDOWS) {
    await fs.writeFile(path.join(dir, 'npx.cmd'), `@echo off\r\necho %*> "${log}"\r\n${copies.join('')}exit /b ${code}\r\n`);
  } else {
    const script = `#!/bin/sh\nprintf '%s\\n' "$@" > '${log}'\n${copies.join('')}exit ${code}\n`;
    await fs.writeFile(path.join(dir, 'npx'), script, { mode: 0o755 });
  }
  const system = IS_WINDOWS ? [path.join(process.env.SystemRoot || String.raw`C:\Windows`, 'System32')] : ['/usr/bin', '/bin'];
  const PATH = [dir, path.dirname(process.execPath), ...system].join(path.delimiter);
  // Windows keeps the variable as Path: set both, so whichever the child reads is this one.
  return { dir, log, env: IS_WINDOWS ? { PATH, Path: PATH } : { PATH } };
}

/** What the stub npx logged: its arguments one per line, or, on Windows, as cmd.exe passes them on. */
async function loggedArgs(stub) {
  return (await fs.pathExists(stub.log)) ? (await fs.readFile(stub.log, 'utf8')).trim() : '';
}

const record = (version) => `[bmod]\ncode = "skf"\nversion = "${version}"\n`;
const RECORD = '.agents/skills/bmod-skf/bmod.toml';
const lockText = (ref) => JSON.stringify({ version: 2, skills: { 'bmod-skf': tagged(ref) } });

async function testYesRunsTheLine() {
  console.log(`\n${colors.yellow}--yes runs the line${colors.reset}`);
  const ok = await npxStub(0, { [RECORD]: record('14.1.0'), 'skills-lock.json': lockText('v14.1.0') });
  const run = await runPin(await project({ lock: tagged('v14.0.2') }), FAKE, { args: ['--yes'], env: ok.env });
  assert(run.status === 0, '--yes: pin exits 0 when the skills CLI does', `${run.status}\n${run.output}`);
  const logged = await loggedArgs(ok);
  const expected = IS_WINDOWS
    ? `${SKILLS_CLI} add "${REPOSITORY}#v14.1.0" --skill "*" -p`
    : [SKILLS_CLI, 'add', `${REPOSITORY}#v14.1.0`, '--skill', '*', '-p'].join('\n');
  assert(logged === expected, '--yes: npx gets the exact line printed', JSON.stringify(logged));
  assert(
    noted(run) === 1 && run.output.indexOf(NOTE) < run.output.indexOf('Running: '),
    '--yes: the note on the review comes before the run, for the person about to answer',
    run.output,
  );

  const fails = await npxStub(3);
  const failing = await runPin(await project({ lock: tagged('v14.0.2') }), FAKE, { args: ['--yes'], env: fails.env });
  assert(
    failing.status === 1 && failing.output.includes('did not finish (exit code 3)') && !failing.output.includes('Nothing moved'),
    '--yes: pin exits 1 when the skills CLI fails, and says nothing of what moved',
    failing.output,
  );

  const idle = await npxStub(0);
  const upToDate = await runPin(await project({ version: '14.1.0', lock: tagged('v14.1.0') }), FAKE, { args: ['--yes'], env: idle.env });
  assert(upToDate.status === 0 && !(await fs.pathExists(idle.log)), '--yes with nothing to move runs nothing');
}

// In a terminal skills 1.12.2 exits 0 when the person answers No, so the exit code alone does not say that Skill Forge
// moved: pin reads the lock and the records again.
async function testYesSaysWhetherItMoved() {
  console.log(`\n${colors.yellow}--yes says whether the install moved${colors.reset}`);
  const FINISHED = 'The skills CLI finished. bmad setup, above, is the step left.';
  const yes = async (dir, files, options = {}) => {
    const stub = await npxStub(0, files);
    const run = await runPin(dir, FAKE, { ...options, args: ['--yes'], env: stub.env });
    return { ...run, ran: (await loggedArgs(stub)).includes(`${REPOSITORY}#v14.1.0`) };
  };
  const pinned = () => project({ lock: tagged('v14.0.2') });

  for (const [label, files] of [
    ['the record and the lock are at the release', { [RECORD]: record('14.1.0'), 'skills-lock.json': lockText('v14.1.0') }],
    ['the lock alone is', { 'skills-lock.json': lockText('v14.1.0') }],
    ['the record alone is (the skills CLI set to write no lock)', { [RECORD]: record('14.1.0') }],
    ['a record in another folder is', { '.claude/skills/bmod-skf/bmod.toml': record('14.1.0') }],
  ]) {
    const run = await yes(await pinned(), files);
    assert(
      run.status === 0 && run.ran && run.output.includes(FINISHED) && !run.output.includes('moved'),
      `${label}: it says the skills CLI finished`,
      run.output,
    );
  }

  const ends = 'The skills CLI ends this way when you answer No to one of its questions, or stop it.';
  for (const [label, dir, still] of [
    ['a tag pin', await pinned(), `(${RECORD}), and skills-lock.json still records v14.0.2.`],
    ['a commit pin', await project({ lock: tagged(COMMIT) }), `(${RECORD}), and skills-lock.json still records the commit 3c3e2b4890d2.`],
    ['no lock', await project(), `(${RECORD}).\n`],
    // Files older than the lock, as after a pull without a restore: the lock was at the release before the run.
    ['a lock already at the release', await project({ lock: tagged('v14.1.0') }), 'and skills-lock.json still records v14.1.0.'],
  ]) {
    const before = await snapshot(dir);
    const run = await yes(dir, {});
    assert(run.status === 0 && run.ran, `answered No, ${label}: pin still exits 0`, `${run.status}\n${run.output}`);
    assert(
      run.output.includes('Nothing moved: Skill Forge is still 14.0.2 ') &&
        run.output.includes(still) &&
        run.output.includes(ends) &&
        !run.output.includes('finished') &&
        !NAMES_A_WAY_PAST.test(run.output),
      `answered No, ${label}: it says nothing moved, and what the install still is, and names no flag that skips the review`,
      run.output,
    );
    assert((await snapshot(dir)) === before, `answered No, ${label}: nothing changed`);
  }

  // A copy that was at the release before the run: a Yes that installs it again and a No leave the same files, so pin
  // names the copy and does not say that the person answered No.
  const COPY = '.cursor/skills/bmod-skf/bmod.toml';
  const atRelease = path.join(root, 'release-home');
  await fs.outputFile(path.join(atRelease, RECORD), record('14.1.0'));
  const two = await pinned();
  await fs.outputFile(path.join(two, COPY), record('14.1.0'));
  for (const [label, dir, files, options, where] of [
    ['answered No beside a copy already at the release', two, {}, {}, COPY],
    ['answered Yes for that copy', two, { [COPY]: record('14.1.0') }, {}, COPY],
    ['the release already in the home folder', await pinned(), {}, { home: atRelease }, `~/${RECORD}`],
    [
      'the release installed again in the home folder',
      await pinned(),
      { [path.join(atRelease, RECORD)]: record('14.1.0') },
      { home: atRelease },
      `~/${RECORD}`,
    ],
    ['the release already in both', two, {}, { home: atRelease }, `${COPY} and ~/${RECORD}`],
  ]) {
    const run = await yes(dir, files, options);
    assert(
      run.status === 0 &&
        run.ran &&
        run.output.includes('Nothing moved: Skill Forge is still 14.0.2 ') &&
        run.output.includes(`14.1.0 was already at ${where} before this run.\n`) &&
        !run.output.includes('answer No') &&
        !run.output.includes('finished') &&
        !NAMES_A_WAY_PAST.test(run.output),
      `${label}: it says nothing moved and names where the release was, not that the answer was No, nor a flag that skips the review`,
      run.output,
    );
  }

  // The release in the home folder instead of the project, new there: -p rules it out, so this is for a skills CLI that asks anyway.
  const home = path.join(root, 'scope-home');
  const elsewhere = await yes(await pinned(), { [path.join(home, '.agents/skills/bmod-skf/bmod.toml')]: record('14.1.0') }, { home });
  assert(
    elsewhere.status === 0 &&
      elsewhere.output.includes('This install did not move: Skill Forge is still 14.0.2 ') &&
      elsewhere.output.includes('The skills CLI installed 14.1.0 at ~/.agents/skills/bmod-skf/bmod.toml instead.') &&
      !elsewhere.output.includes('Nothing moved') &&
      !elsewhere.output.includes('finished') &&
      !NAMES_A_WAY_PAST.test(elsewhere.output),
    'a project install whose release went to the home folder: it says the project did not move, and where the release went',
    elsewhere.output,
  );

  // An install in the home folder: the project's lock says nothing about it, whatever it records.
  const globalHome = async () => {
    const dir = path.join(root, `home-${++counter}`);
    await fs.outputFile(path.join(dir, RECORD), record('14.0.0'));
    return dir;
  };
  const declinedHome = await globalHome();
  const declined = await yes(
    await project({ version: null }),
    { 'skills-lock.json': lockText('v14.1.0') },
    {
      home: declinedHome,
    },
  );
  assert(
    declined.status === 0 &&
      declined.output.includes(`Nothing moved: Skill Forge is still 14.0.0 (~/${RECORD}).\n`) &&
      !declined.output.includes('finished'),
    'a home folder install, answered No: it says nothing moved, by the record',
    declined.output,
  );
  const movedHome = await globalHome();
  const moved = await yes(await project({ version: null }), { [path.join(movedHome, RECORD)]: record('14.1.0') }, { home: movedHome });
  assert(moved.status === 0 && moved.output.includes(FINISHED), 'a home folder install at the release: it says finished', moved.output);
}

// The person answers the review: no command pin prints or runs may answer it for them, nor may any other the helper gives.
async function testNoCommandAnswersTheReview() {
  console.log(`\n${colors.yellow}No command answers the security review${colors.reset}`);
  for (const flag of ['-y', '-gy', '--yes', '--all', '--bypass-audit', '--yes=true'])
    assert(ANSWERS_THE_REVIEW.test(`${addLine('14.1.0')} ${flag}`), `the check sees ${flag}`);
  const given = [...Object.values(commands('14.1.0')), ...['project', 'global'].map((scope) => addAgainCommand('14.1.0', scope))];
  const skills = given.filter((command) => /\bskills@/.test(command));
  assert(
    skills.length === 6 && skills.every((command) => !ANSWERS_THE_REVIEW.test(command)),
    'none of the six skills CLI commands the helper builds carries such a flag',
    skills.join('\n'),
  );
  for (const [label, dir, home] of [
    ['a project install', await project({ lock: tagged('v14.0.2') }), undefined],
    ['a home folder install', await project({ version: null }), path.join(root, 'global-home')],
  ]) {
    const stub = await npxStub(0);
    const run = await runPin(dir, FAKE, { args: ['--yes'], home, env: { ...stub.env, CLAUDECODE: '1' } });
    const logged = await loggedArgs(stub);
    assert(
      logged.includes(REPOSITORY) &&
        !ANSWERS_THE_REVIEW.test(logged) &&
        !addLines(run.output).some((line) => ANSWERS_THE_REVIEW.test(line)),
      `${label}: pin --yes passes the skills CLI none, run by an agent or not`,
      `${logged}\n${run.output}`,
    );
    assert(!NAMES_A_WAY_PAST.test(run.output), `${label}: and its output names none`, run.output);
  }
  assert(!NAMES_A_WAY_PAST.test(NOTE), 'nor does the note on the review', NOTE);
  for (const text of [
    'Or add -y to the command.',
    'Or add `-y`.',
    "Or add '-gy', then",
    'Or add -yg.',
    'Or add --all to the command.',
    'Or add `--all`.',
    'Or add --yes.',
    'Or run it with --bypass-audit.',
    'It stops with SKILLS_AUDIT_BLOCKED.',
  ])
    assert(NAMES_A_WAY_PAST.test(text), `the check of an output sees: ${text}`);
  for (const text of [
    'Read /srv/my-yard/skills, ~/x/-y and -y/skills.',
    'A key-y, a well-y-shaped word and pre--all.',
    'The --allow-scripts, --all-agents and --yarn options.',
    'With -p or -g, in 14.x-y.',
  ])
    assert(!NAMES_A_WAY_PAST.test(text), `and leaves alone: ${text}`);
}

async function testRunByAgent() {
  console.log(`\n${colors.yellow}Run by a coding agent${colors.reset}`);
  const none = () => false;
  for (const [env, expected] of [
    [{}, false],
    [{ AI_AGENT: 'claude-code' }, true],
    [{ AI_AGENT: '  ' }, false],
    // Cursor: its trace id alone, which a person's terminal in Cursor can have, is no agent, and ends the search.
    [{ CURSOR_TRACE_ID: 'x' }, false],
    [{ CURSOR_TRACE_ID: 'x', CLAUDECODE: '1' }, false],
    [{ CURSOR_TRACE_ID: 'x', CURSOR_AGENT: '1' }, true],
    [{ CURSOR_AGENT: '1' }, true],
    [{ CURSOR_AGENT: ' ' }, false],
    [{ CURSOR_EXTENSION_HOST_ROLE: 'agent-exec' }, true],
    [{ CURSOR_EXTENSION_HOST_ROLE: 'user' }, false],
    [{ AI_AGENT: 'cursor' }, false],
    [{ AI_AGENT: 'cursor-cli', CURSOR_AGENT: '1' }, true],
    [{ OPENCODE: '1' }, true],
    [{ OPENCODE: '0' }, false],
    ...AGENT_SIGNALS.filter((name) => !/^(?:AI_AGENT|CURSOR_.*|OPENCODE)$/.test(name)).flatMap((name) => [
      [{ [name]: '1' }, true],
      [{ [name]: '' }, false],
    ]),
  ])
    assert(runByAgent(env, none) === expected, `${JSON.stringify(env)}: ${expected ? 'an agent' : 'a person'}`);
  assert(
    runByAgent({}, (file) => file === '/opt/.devin'),
    'a Devin machine: an agent',
  );

  const ADVICE = 'run the skills CLI command yourself, in a terminal that no coding agent opened, to see the security review';
  // Every line is worded for the shell: a person may have typed the command in one that carries an agent's variables.
  const TAKEN = `The skills CLI takes this shell for an agent's: ${ADVICE}.`;
  const HOSTED = "A hosted shell can count as an agent's too: before you run the command there, read the skills' pages on skills.sh.";
  const advised = (run) => run.output.split('\n').filter((line) => line.includes(ADVICE) || line.includes(HOSTED)).length;
  const agent = { CLAUDECODE: '1' };
  const dir = await project({ lock: tagged('v14.0.2') });
  const byAgent = await runPin(dir, FAKE, { env: agent });
  const lines = byAgent.output.split('\n');
  assert(
    byAgent.status === 0 &&
      advised(byAgent) === 2 &&
      lines.indexOf(TAKEN) > lines.indexOf(`    ${addLine('14.1.0')}`) &&
      lines[lines.indexOf(TAKEN) + 1] === HOSTED,
    'an agent runs pin: under the command, to run it in a terminal no agent opened, and what to read first in a hosted shell',
    byAgent.output,
  );
  const replit = await runPin(dir, FAKE, { env: { REPL_ID: 'x' } });
  assert(replit.output === byAgent.output, 'a person types it in a hosted shell: the same lines', replit.output);
  assert(advised(await runPin(dir, FAKE)) === 0, 'a person runs pin: no such line');
  assert(advised(await runPin(dir, FAKE, { env: { CURSOR_TRACE_ID: 'x' } })) === 0, 'CURSOR_TRACE_ID alone: no such line');
  assert(advised(await runPin(dir, { error: 'ENOTFOUND' }, { env: agent })) === 2, 'offline, with the line to fill in: the advice too');
  const branch = await project({ lock: { source: REPOSITORY, sourceType: 'github' } });
  assert(advised(await runPin(branch, FAKE, { env: agent })) === 2, 'an install from a branch, with the update command: the advice too');
  const newest = await runPin(await project({ version: '14.1.0', lock: tagged('v14.1.0') }), FAKE, { env: agent });
  assert(advised(newest) === 0, 'nothing to move: no command, so no advice');
  assert(noted(byAgent) === 1, 'and the note on the review stays', byAgent.output);

  // --yes runs the command at once: no advice before it, then what the run left unread.
  const UNASKED = `The skills CLI took this shell for an agent's, so it asked no security question. Read the findings on these skills yourself: ${FINDINGS_PAGES}.`;
  const release = { [RECORD]: record('14.1.0'), 'skills-lock.json': lockText('v14.1.0') };
  const yes = async (code, files, extra) => {
    const stub = await npxStub(code, files);
    const run = await runPin(await project({ lock: tagged('v14.0.2') }), FAKE, { args: ['--yes'], env: { ...stub.env, ...extra } });
    return { ...run, ran: (await loggedArgs(stub)) !== '' };
  };
  const after = (run, text) => run.output.lastIndexOf(text) > run.output.indexOf('Running: ') && run.output.split(text).length === 2;
  const run = await yes(0, release, agent);
  assert(
    run.status === 0 && run.ran && run.output.includes('The skills CLI finished.') && after(run, UNASKED),
    'an agent runs pin --yes: it runs as it always did, then says that no question was asked, with both skills.sh pages',
    run.output,
  );
  assert(advised(run) === 0 && noted(run) === 0, 'and gives no advice that the run contradicts', run.output);
  const still = await yes(0, {}, agent);
  assert(
    still.status === 0 && still.output.includes('Nothing moved: ') && after(still, UNASKED) && !still.output.includes('answer No'),
    'an agent runs pin --yes and nothing moves: no word of an answer nobody gave',
    still.output,
  );
  const stopped = await yes(1, {}, agent);
  assert(
    stopped.status === 1 &&
      after(stopped, `The skills CLI takes this shell for an agent's, so it stops when it could fetch a critical rating: ${ADVICE}.`) &&
      !stopped.output.includes(UNASKED),
    'an agent runs pin --yes and the skills CLI stops: the advice to run it in your own terminal',
    stopped.output,
  );
  assert(
    after(stopped, `${HOSTED} They are ${FINDINGS_PAGES}.`) && stopped.output.indexOf(HOSTED) > stopped.output.indexOf(ADVICE),
    'and under it what to read first in a hosted shell, with both skills.sh pages',
    stopped.output,
  );
  assert(!NAMES_A_WAY_PAST.test(stopped.output), 'and no flag that skips the review', stopped.output);
  const person = await yes(0, release, {});
  assert(
    !person.output.includes('this shell') && noted(person) === 1 && !NAMES_A_WAY_PAST.test(person.output),
    'a person runs pin --yes: the note, nothing on agents, and no flag that skips the review',
    person.output,
  );
  const failing = await yes(1, {}, {});
  assert(
    failing.status === 1 && advised(failing) === 0 && !NAMES_A_WAY_PAST.test(failing.output),
    'a person runs pin --yes and it fails: nothing on agents, and no flag that skips the review',
    failing.output,
  );
}

async function testNodeNote() {
  console.log(`\n${colors.yellow}The Node version the skills CLI needs${colors.reset}`);
  assert(/^\d+\.\d+\.\d+$/.test(SKILLS_CLI_NODE), 'the oldest Node is a full version', SKILLS_CLI_NODE);
  for (const [node, noted] of [
    ['22.19.9', true],
    ['22.0.0', true],
    ['22.20.0', false],
    ['22.21.1', false],
    ['24.0.0', false],
  ])
    assert(nodeNote(node).length === (noted ? 1 : 0), `Node ${node}: ${noted ? 'one line' : 'no line'}`);

  const NEEDS = `The skills CLI needs Node.js ${SKILLS_CLI_NODE} or later, and this is Node.js 22.12.0: update Node.js before you run its commands.`;
  const count = (run) => run.output.split('\n').filter((line) => line.trim() === NEEDS).length;
  const pinned = await project({ lock: tagged('v14.0.2') });
  await fs.outputFile(path.join(pinned, '_bmad', 'config.toml'), '[modules.skf]\nskills_output_folder = "{project-root}/skills"\n');
  await fs.outputFile(path.join(pinned, '_bmad', 'skf', 'scripts', 'skf-preflight.py'), '');
  const empty = await project({ version: null });
  const branch = await project({ lock: { source: REPOSITORY, sourceType: 'github' } });
  for (const [command, dir, where] of [
    ['install', empty, 'an empty folder'],
    ['update', empty, 'an empty folder'],
    ['update', pinned, 'a project pinned to a tag'],
    ['pin', pinned, 'a project pinned to a tag'],
    ['pin', branch, 'a project on the default branch'],
    ['uninstall', pinned, 'a project pinned to a tag'],
  ]) {
    const label = `${command} in ${where}`;
    const old = await runPin(dir, FAKE, { command, env: { SKF_TEST_NODE: '22.12.0' } });
    const current = await runPin(dir, FAKE, { command, env: { SKF_TEST_NODE: SKILLS_CLI_NODE } });
    assert(old.status === 0 && count(old) === 1, `${label}: an older Node gets one line`, old.output);
    assert(
      current.status === 0 && current.output === old.output.replace(`${NEEDS}\n`, '') && !current.output.includes(NEEDS),
      `${label}: and nothing else differs`,
      `${old.output}\n${current.output}`,
    );
  }

  // --yes runs the command on this Node whatever it is: it says so afterwards, and advises another Node only when the run failed.
  const RAN = `The skills CLI ran on Node.js 22.12.0, which it does not support: it needs Node.js ${SKILLS_CLI_NODE} or later.`;
  const yes = async (code, node) => {
    const stub = await npxStub(code, code === 0 ? { [RECORD]: record('14.1.0') } : {});
    const run = await runPin(await project({ lock: tagged('v14.0.2') }), FAKE, {
      args: ['--yes'],
      env: { ...stub.env, SKF_TEST_NODE: node },
    });
    return { ...run, before: run.output.split('Running: ')[0], after: run.output.split('Running: ')[1] ?? '' };
  };
  const ran = await yes(0, '22.12.0');
  assert(
    ran.status === 0 &&
      ran.after.includes('The skills CLI finished.') &&
      ran.after.includes(RAN) &&
      !ran.output.includes(NEEDS) &&
      !NAMES_A_WAY_PAST.test(ran.output),
    'pin --yes on an older Node: it says after the run that this Node is not supported, and names no flag that skips the review',
    ran.output,
  );
  const broke = await yes(3, '22.12.0');
  assert(
    broke.status === 1 &&
      broke.after.includes(NEEDS) &&
      !broke.before.includes(NEEDS) &&
      !broke.output.includes(RAN) &&
      !NAMES_A_WAY_PAST.test(broke.output),
    'pin --yes on an older Node, and the skills CLI fails: it says which Node to use, and names no flag that skips the review',
    broke.output,
  );
  const fine = await yes(0, SKILLS_CLI_NODE);
  assert(!/Node\.js/.test(fine.output), 'pin --yes on a Node that will do: no word of it', fine.output);
}

/** Every .js file under `folder`. */
function sources(folder) {
  return fs
    .readdirSync(folder, { withFileTypes: true })
    .flatMap((entry) =>
      entry.isDirectory() ? sources(path.join(folder, entry.name)) : entry.name.endsWith('.js') ? [path.join(folder, entry.name)] : [],
    );
}

// The version of the skills CLI is written once, in lib/skills-cli.js: a command that spells it itself, or none, would
// miss the next change of it.
function testOneSkillsCliVersion() {
  console.log(`\n${colors.yellow}One skills CLI version${colors.reset}`);
  assert(/^skills@~\d+\.\d+\.\d+$/.test(SKILLS_CLI), 'the constant is a patch range of one version', SKILLS_CLI);
  assert(skillsCli('update') === `npx ${SKILLS_CLI} update`, 'skillsCli() runs that version through npx');

  // A package runner before the skills CLI, in one string or as a list of arguments, by its name or its .cmd on Windows,
  // with options of its own or none, each with a value or none (-y, -q and -- take none); the spec; or npx before a value.
  // It does not see a runner held in a variable, `spawn(runner, ['skills', ...])`, an option between the two words of a runner,
  // `spawn('pnpm', ['--silent', 'dlx', 'skills'])`, or an option's value that holds a comma, `['--cache', join(a, b), 'skills']`,
  // or one that holds a space, or a command joined from strings, `'npx ' + 'skills ...'`.
  const GAP = /[\s"'`,[]+/.source;
  const EXE = /(?:\.cmd|\.exe)?/.source;
  const RUNNER = `(?:(?:p?npx|bunx)${EXE}|bun${EXE}${GAP}x|(?:pnpm|yarn)${EXE}${GAP}dlx|p?npm${EXE}${GAP}(?:exec|x))`;
  const ALONE = /(?:-y|--yes|-q|--quiet|--)(?=[\s"'`,\]])/.source;
  const VALUE = `${GAP}${/(?!skills\b)[^\s"'`,[\]-][^\s"'`,\]]*/.source}`;
  const OPTION = `${GAP}(?:${ALONE}|(?!${ALONE})${/-[^\s"'`,\]]*/.source}(?:${VALUE})?)`;
  const SPELLED = new RegExp(
    `\\b${RUNNER}(?:${OPTION})*${GAP}skills(?![\\w.])|\\bskills@|\\bnpx \\$\\{(?!SKILLS_CLI\\} \\$\\{args\\})`,
    'g',
  );
  const spelled = (text) => [...text.matchAll(SPELLED)].map((match) => match[0]);
  for (const text of [
    'npx skills update',
    'npx -y skills add x',
    'bunx skills add x',
    'pnpm dlx skills add x',
    'npx skills@1.12.2 add',
    "spawn('npx', ['skills', 'add'])",
    "spawnSync('npx', ['-y', 'skills', 'add', 'o/r'])",
    "spawn('npx', ['--yes', '--', 'skills', 'add'])",
    'npm exec -- skills add x',
    '`npx ${spec} add`',
    // Windows, an option with a value, and a runner of two words as a list of arguments.
    "spawnSync('npx.cmd', ['skills', 'add', 'o/r'])",
    "spawnSync('pnpm.cmd', ['dlx', 'skills', 'add', 'o/r'])",
    "spawnSync('npx', ['--cache', '/tmp/c', 'skills', 'add', 'o/r'])",
    "spawnSync('npx', ['--cache', '/tmp/c', '--registry=https://r.example', '-y', 'skills', 'add', 'o/r'])",
    'npx --cache /tmp/c skills add o/r',
    "spawnSync('pnpm', ['dlx', 'skills', 'add', 'o/r'])",
    "spawnSync('yarn', ['dlx', 'skills', 'add', 'o/r'])",
    "spawnSync('bun', ['x', 'skills', 'add', 'o/r'])",
    "spawnSync('npm', ['exec', '--', 'skills', 'add'])",
    "spawnSync('npm', ['x', '--yes', '--', 'skills', 'add'])",
    'pnpm exec skills add o/r',
  ])
    assert(spelled(text).length > 0, `the check sees ${text}`);
  for (const text of [
    'npx bmad-method@7 install, the skills CLI and https://skills.sh',
    "spawn('npx', ['-y', 'bmad-method', 'skills'])",
    "spawn('npx.cmd', ['--quiet', '--', 'bmad-method', 'skills'])",
    "spawnSync('npm', ['install', 'skills'])",
    "path.join('.claude', 'skills', 'bmod-skf')",
  ])
    assert(spelled(text).length === 0, `and leaves alone ${text}`);

  const files = sources(CLI_FOLDER);
  const found = files.flatMap((file) =>
    spelled(fs.readFileSync(file, 'utf8')).map((text) => `${path.relative(CLI_FOLDER, file).split(path.sep).join('/')}: ${text}`),
  );
  assert(files.length > 10 && files.includes(CLI), 'the check reads every file of the helper', `${files.length}`);
  assert(
    JSON.stringify(found) === JSON.stringify(['lib/skills-cli.js: skills@']),
    'no file of the helper but lib/skills-cli.js names the skills CLI by itself',
    found.join('\n'),
  );
}

/** `dir` as a project BMAD v6 installed, with the manifest's `modules` and none of BMAD v7's files. */
async function v6(dir, modules = 'modules: []\n') {
  const text = `installation:\n  version: 6.12.4\n${modules}ides:\n  - claude-code\n`;
  await fs.outputFile(path.join(dir, '_bmad', '_config', 'manifest.yaml'), text);
  return dir;
}

// Skill Forge 13 or later does not run on BMAD v6, so pin gives no command that moves the install, as migrate refuses there.
async function testBmadV6Project() {
  console.log(`\n${colors.yellow}A BMAD v6 project${colors.reset}`);
  const home = path.join(root, 'global-home');
  const custom =
    'modules:\n  - name: core\n  - name: skf\n    source: custom\n' + `    repoUrl: https://github.com/${REPOSITORY}\n    version: main\n`;
  const SKF_12 = path.join('_bmad', '_config', 'skf-manifest.yaml');
  const withSkf12 = await v6(await project({ lock: tagged('v14.0.2') }));
  await fs.outputFile(path.join(withSkf12, SKF_12), 'version: 12.0.1\n');
  // What a command prints between its title and its last line, `This command changed nothing.`
  const body = (run) => run.output.split('\n').slice(3, -4).join('\n');
  const STAY = 'This project uses BMAD v6 (_bmad/_config/manifest.yaml, and no BMAD v7 core tools).';
  // update's first rule: whether Skill Forge 12 is there is not known, so neither is the step that is left.
  const fixFirst = (folder) => `${folder} could not be read (EACCES), so what it holds is not known. Fix its permissions`;
  const FIX_FIRST = fixFirst('_bmad/skf/');
  const FIX_SCRIPTS = fixFirst('_bmad/skf/scripts/');
  const { version } = require('../package.json');
  // The one difference between the two: each names itself as the command to run again once that is fixed.
  const again = (command) => `, then run npx bmad-module-skill-forge@${version} ${command} again.`;
  const LOCKED = { env: { SKF_TEST_FAIL_READDIR: '_bmad/skf' } };
  const SCRIPTS_LOCKED = { env: { SKF_TEST_FAIL_STAT: '_bmad/skf/scripts' } };
  const locked = async (options) => {
    const dir = await v6(await project(options));
    await fs.outputFile(path.join(dir, '_bmad', 'skf', 'config.yaml'), 'skills_output_folder: "{project-root}/skills"\n');
    await fs.ensureDir(path.join(dir, '_bmad', 'skf', 'scripts'));
    return dir;
  };
  const none = 'No Skill Forge 13 or later installed through the skills CLI was found here, in the project or the home folder.\n\n';
  for (const [label, dir, stays, options = {}, status = 0] of [
    ['an install pinned to a tag', await v6(await project({ lock: tagged('v14.0.2') })), '@12 install'],
    ['an install pinned to a tag, and Skill Forge 12', withSkf12, '@12 update'],
    ['an install only in the home folder', await v6(await project({ version: null })), '@12 install', { home }],
    ['an install on a commit', await v6(await project({ lock: tagged(COMMIT) })), '@12 install'],
    ['an install from the default branch', await v6(await project({ lock: { source: REPOSITORY, sourceType: 'github' } })), '@12 install'],
    ['an install at the newest release', await v6(await project({ version: '14.1.0', lock: tagged('v14.1.0') })), '@12 install'],
    ['a record with no version', await v6(await project({ recordText: '[bmod]\ncode = "skf"\n' })), '@12 install'],
    [
      "Skill Forge 12 as a custom module of BMAD v6's installer",
      await v6(await project(), custom),
      'bmad-method@6 install --custom-source',
    ],
    ['no install', await v6(await project({ version: null })), '@12 install', {}, 1],
    ['an install pinned to a tag, _bmad/skf/ out of reach', await locked({ lock: tagged('v14.0.2') }), FIX_FIRST, LOCKED],
    ['an install only in the home folder, _bmad/skf/ out of reach', await locked({ version: null }), FIX_FIRST, { home, ...LOCKED }],
    ['no install, _bmad/skf/ out of reach', await locked({ version: null }), FIX_FIRST, LOCKED, 1],
    ['an install pinned to a tag, its scripts/ alone out of reach', await locked({ lock: tagged('v14.0.2') }), FIX_SCRIPTS, SCRIPTS_LOCKED],
  ]) {
    const unread = stays === FIX_FIRST || stays === FIX_SCRIPTS;
    const first = unread ? stays : STAY;
    const before = await snapshot(dir);
    const update = await runPin(dir, FAKE, { ...options, command: 'update' });
    const run = await runPin(dir, FAKE, options);
    const parts = body(update).split(again('update'));
    const expected = `${status === 1 ? none : ''}${parts.join(again('pin'))}`;
    assert(
      body(update).startsWith(first) && body(update).includes(stays) && body(run) === expected,
      `${label}: pin says what update says there`,
      run.output,
    );
    assert(
      parts.length === (unread ? 2 : 1) && !run.output.includes(`${version} update`),
      `${label}: and names itself, not update, as the command to run again`,
      run.output,
    );
    assert(run.status === status && !run.fetched, `${label}: exit ${status}, and no registry read`, `${run.status} ${run.fetched}`);
    assert(!/npx \S*skills@/.test(run.output) && noted(run) === 0, `${label}: no skills CLI command, and no review to note`, run.output);
    // An agent's shell, an old Node and a registry that cannot be read change nothing of it.
    const env = { ...options.env, CLAUDECODE: '1', SKF_TEST_NODE: '22.12.0' };
    const same = await runPin(dir, { error: 'ENOTFOUND' }, { ...options, env });
    assert(same.status === status && same.output === run.output, `${label}: the same offline, for an agent, on an old Node`, same.output);
    const stub = await npxStub(0, { [RECORD]: record('14.1.0') });
    const yes = await runPin(dir, FAKE, { ...options, args: ['--yes'], env: { ...options.env, ...stub.env } });
    assert(
      yes.status === status && yes.output === run.output && !(await fs.pathExists(stub.log)) && (await snapshot(dir)) === before,
      `${label}: --yes says the same and runs nothing`,
      yes.output,
    );
  }

  // Once BMAD v7's core tools are there, the project is no BMAD v6 one, whatever its old manifest.
  const moved = await v6(await project({ lock: tagged('v14.0.2') }));
  await fs.outputFile(path.join(moved, '.agents', 'skills', 'bmod-core-tools', 'bmod.toml'), '[bmod]\ncode = "bmad"\nversion = "7.2.1"\n');
  const run = await runPin(moved, FAKE);
  assert(
    run.status === 0 && addLines(run.output)[0] === addLine('14.1.0'),
    'a BMAD v6 manifest and the v7 core tools: the command',
    run.output,
  );
  // In any other project pin does not look at that folder, and still gives its command.
  await fs.ensureDir(path.join(moved, '_bmad', 'skf'));
  const beside = await runPin(moved, FAKE, LOCKED);
  assert(beside.status === 0 && beside.output === run.output, 'the same with _bmad/skf/ out of reach: the command still', beside.output);
}

async function testUpdateNotice() {
  console.log(`\n${colors.yellow}The update notice${colors.reset}`);
  const home = path.join(root, 'global-home');
  for (const [label, dir, subcommand, options] of [
    ['a project install pinned to a tag', await project({ lock: tagged('v14.0.2') }), 'pin'],
    // pin adds it again with -g; the project's lock, a tag or none, says nothing about it.
    ['an install only in the home folder', await project({ version: null }), 'pin', { home }],
    ['an install only in the home folder, a tag in the lock', await project({ version: null, lock: tagged('v14.0.2') }), 'pin', { home }],
    ['installs in the project, with no lock, and in the home folder', await project(), 'update', { home }],
    // Such a project stays on Skill Forge 12, as update says above the notice, whatever is installed.
    ['a BMAD v6 project, an install only in the home folder', await v6(await project({ version: null })), 'update', { home }],
    ['a BMAD v6 project, an install pinned to a tag', await v6(await project({ lock: tagged('v14.0.2') })), 'update'],
    ['an install from the default branch', await project({ lock: { source: REPOSITORY, sourceType: 'github' } }), 'update'],
    ['an install with no lock', await project(), 'update'],
    ['a fork at a tag', await project({ lock: { ...tagged('v14.0.2'), source: 'someone/fork' } }), 'update'],
    ['no install', await project({ version: null }), 'update'],
    // pin would find nothing to move: the skills are not there yet.
    ['a tag in the lock and no install', await project({ version: null, lock: tagged('v14.0.2') }), 'update'],
  ]) {
    const run = await runPin(dir, FAKE, { ...options, command: 'update', env: { SKF_TEST_LATEST: '99.0.0' } });
    const named = [...run.output.matchAll(/Run: npx bmad-module-skill-forge@latest (\S+)/g)].map((match) => match[1]);
    assert(
      run.output.includes('Update available') && JSON.stringify(named) === JSON.stringify([subcommand]),
      `${label}: the notice names ${subcommand}`,
      run.output.slice(-400),
    );
  }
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
    await testYesSaysWhetherItMoved();
    await testNoCommandAnswersTheReview();
    await testRunByAgent();
    await testNodeNote();
    testOneSkillsCliVersion();
    await testBmadV6Project();
    await testUpdateNotice();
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
