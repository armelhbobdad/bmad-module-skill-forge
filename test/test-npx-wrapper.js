/**
 * Tests for the npx wrapper (tools/skf-npx-wrapper.js)
 *
 * Run from an npx folder (a path holding `_npx` or `.npm`), the wrapper starts
 * the CLI as a child process. It must hand every argument over as it was
 * given, with no shell between: `bmad migrate skf` runs
 * `npx bmad-module-skill-forge@<version> migrate --project-root "{project-root}"`,
 * so a project path with a space has to arrive as one argument, and a `;`,
 * `$(...)`, a backtick or a quote in an argument must never reach a shell.
 *
 * Each test copies the wrapper beside a stub `cli/skf-cli.js` into a temp
 * folder whose path holds `_npx`. The stub prints its arguments, its working
 * folder and its own script path as JSON, then exits with the code in
 * SKF_STUB_EXIT (or dies on the signal in SKF_STUB_SIGNAL). The wrapper runs
 * through `process.execPath` with no shell, so the test runs the same way on
 * Linux and Windows, which quality.yaml's validate job runs it on.
 */

const assert = require('node:assert');
const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const REPO = path.join(__dirname, '..');
const WRAPPER = path.join(REPO, 'tools', 'skf-npx-wrapper.js');

const STUB = `const code = Number(process.env.SKF_STUB_EXIT || 0);
process.stdout.write(JSON.stringify({ argv: process.argv.slice(2), cwd: process.cwd(), script: process.argv[1] }));
if (process.env.SKF_STUB_SIGNAL) process.kill(process.pid, process.env.SKF_STUB_SIGNAL);
process.exit(code);
`;

/** Arguments a shell would split, expand, run or drop: each must reach the CLI byte for byte. */
const HOSTILE_ARGS = [
  'migrate',
  '--project-root',
  'a dir/with a space',
  ';echo x',
  '$(echo x)',
  '`echo x`',
  "it's",
  'say "hi"',
  '',
  '&& echo x',
  '| echo x',
  '> out.txt',
  '%PATH%',
  String.raw`back\slash\ `,
  String.raw`trailing\\`,
  '--dry-run',
];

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

function tempDir(prefix) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), prefix));
  tmpRoots.push(dir);
  return dir;
}

/**
 * A copy of the wrapper in `<temp>/<folder>/node_modules/bmad-module-skill-forge/tools`,
 * beside the stub CLI unless `withCli` is false. Returns the wrapper's path.
 */
function installWrapper(folder, { withCli = true } = {}) {
  const tools = path.join(tempDir('npx-wrapper-'), folder, 'node_modules', 'bmad-module-skill-forge', 'tools');
  fs.mkdirSync(path.join(tools, 'cli'), { recursive: true });
  fs.copyFileSync(WRAPPER, path.join(tools, 'skf-npx-wrapper.js'));
  if (withCli) fs.writeFileSync(path.join(tools, 'cli', 'skf-cli.js'), STUB);
  return path.join(tools, 'skf-npx-wrapper.js');
}

/** Runs the wrapper with `args` from `cwd`, with no shell, and the extra environment `env`. */
function runWrapper(wrapper, args, { cwd = tempDir('npx-cwd '), env = {} } = {}) {
  const result = spawnSync(process.execPath, [wrapper, ...args], {
    cwd,
    env: { ...process.env, SKF_STUB_EXIT: '', SKF_STUB_SIGNAL: '', ...env },
    encoding: 'utf8',
  });
  if (result.error) throw result.error;
  return { ...result, cwd };
}

function stubReport(result) {
  assert.ok(result.stdout, `the stub CLI printed nothing (status ${result.status}, stderr: ${result.stderr.trim()})`);
  return JSON.parse(result.stdout);
}

/** The same folder, by its real path, so a symlinked or short-name temp folder compares equal. */
function samePath(actual, expected) {
  return fs.realpathSync.native(actual) === fs.realpathSync.native(expected);
}

const npxWrapper = installWrapper(path.join('_npx', 'f00d'));

test('the wrapper copy sits in a folder whose path holds _npx', () => {
  assert.ok(npxWrapper.includes('_npx'), npxWrapper);
});

test('run from an npx folder, the wrapper starts the CLI as a child process', () => {
  const report = stubReport(runWrapper(npxWrapper, ['status']));
  assert.strictEqual(path.basename(report.script), 'skf-cli.js', `the CLI ran as ${report.script}, not as a child process`);
});

test('every argument reaches the CLI byte for byte, with no shell between', () => {
  const result = runWrapper(npxWrapper, HOSTILE_ARGS);
  assert.strictEqual(result.status, 0, `exit ${result.status}, stderr: ${result.stderr.trim()}`);
  assert.deepStrictEqual(stubReport(result).argv, HOSTILE_ARGS);
  assert.ok(!fs.existsSync(path.join(result.cwd, 'out.txt')), 'a shell redirected output into out.txt');
});

test('a project root with a space stays one argument', () => {
  const projectRoot = tempDir('a b ');
  const args = ['migrate', '--project-root', projectRoot, '--dry-run', '--json'];
  assert.deepStrictEqual(stubReport(runWrapper(npxWrapper, args)).argv, args);
});

test('no arguments arrive as no arguments', () => {
  assert.deepStrictEqual(stubReport(runWrapper(npxWrapper, [])).argv, []);
});

test("the CLI runs in the caller's working folder", () => {
  const result = runWrapper(npxWrapper, ['status']);
  const report = stubReport(result);
  assert.ok(samePath(report.cwd, result.cwd), `the CLI ran in ${report.cwd}, not in ${result.cwd}`);
});

for (const code of [0, 1, 7]) {
  test(`the CLI's exit code ${code} is the wrapper's exit code`, () => {
    const result = runWrapper(npxWrapper, ['status'], { env: { SKF_STUB_EXIT: String(code) } });
    assert.strictEqual(result.status, code, `stderr: ${result.stderr.trim()}`);
    stubReport(result);
  });
}

if (process.platform === 'win32') {
  console.log('- skipped: a CLI killed by a signal kills the wrapper with the same signal (no POSIX signals on Windows)');
} else {
  test('a CLI killed by a signal kills the wrapper with the same signal', () => {
    const result = runWrapper(npxWrapper, ['status'], { env: { SKF_STUB_SIGNAL: 'SIGTERM' } });
    assert.strictEqual(result.signal, 'SIGTERM', `exit ${result.status}, signal ${result.signal}, stderr: ${result.stderr.trim()}`);
  });
}

test('with no CLI beside it, the wrapper exits 1 and names the missing file', () => {
  const result = runWrapper(installWrapper(path.join('_npx', 'bad0'), { withCli: false }), ['status']);
  assert.strictEqual(result.status, 1);
  assert.match(result.stderr, /Could not find skf-cli\.js/);
});

test('outside an npx folder, the wrapper loads the CLI in its own process', () => {
  const local = installWrapper('local');
  if (local.includes('_npx') || local.includes('.npm')) {
    console.log(`  (temp folder ${local} looks like an npx folder; the local branch cannot be told apart)`);
    return;
  }
  const report = stubReport(runWrapper(local, ['status']));
  assert.strictEqual(path.basename(report.script), 'skf-npx-wrapper.js');
  assert.deepStrictEqual(report.argv, ['status']);
});

for (const root of tmpRoots) fs.rmSync(root, { recursive: true, force: true });

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
