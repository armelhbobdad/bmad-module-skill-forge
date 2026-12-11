/**
 * CLI Integration Tests - The helper CLI: install, update, migrate, status, uninstall
 *
 * Skill Forge 13 installs through the skills CLI and `bmad setup skf`, so the
 * CLI writes no install any more. These tests use temp directories to verify:
 * - install and update print the pinned steps and change nothing: the
 *   core-tools step only when no bmad skill is found, the migrate step over a
 *   Skill Forge 12 install, "stay on Skill Forge 12" in a BMAD v6 project, and
 *   the update steps once Skill Forge 13 is installed; every command they
 *   name carries this package's version
 * - migrate, on a copy of test/fixtures/v12-install (written by the 12.0.1
 *   installer) with Skill Forge 13 installed and set up beside it (a stub
 *   _bmad/scripts/resolve_config.py honouring the config layers): it refuses
 *   before setup, without Python 3.11, and without --yes when no terminal
 *   asks, changing nothing; --dry-run changes nothing; a real run restores
 *   the Skill Forge 12 values that still equal the defaults under
 *   [modules.skf] in _bmad/custom/config.toml, reads them back through the
 *   resolver, moves every Skill Forge 12 file into a backup folder that
 *   ignores itself, byte for byte, keeps the sidecar and the user's files,
 *   and meets the file checks of the migration checklist; a second run has
 *   nothing to do; a value the user set in a higher layer is never written
 * - status reports Skill Forge 12, 13, both or none, the record version, the
 *   [modules.skf] values, the forge tier and the Skill Forge 12 leftovers
 * - The tool report (tools/cli/lib/tool-check.js), against stub tools on a
 *   PATH the test sets: each tool's version and status against its minimum
 *   from the installed tool-requirements.yaml, a stub that hangs, a stub in
 *   the project folder that never runs, .cmd shims on Windows, status
 *   returning (not exiting) so the update notice prints after it, a run that
 *   prints no report leaving no probe running, and the versions of
 *   skill-check (from its package.json) and tessl (from the name of the
 *   binary it installed), read without running either
 * - uninstall of a Skill Forge 12 install, built from the fixture: run
 *   through its real action with its confirm prompt stubbed, declined it
 *   removes nothing, accepted it removes the install; it removes only what
 *   the installer wrote (an output .gitkeep holding the installer's text,
 *   the files of _bmad/skf/ and the manifest), never follows a link, and
 *   names the files it keeps in an IDE's shared/ and knowledge/ folders
 * - Skill Forge 13 (a bmod-skf/bmod.toml record in any platform's skills
 *   folder): uninstall prints the bmad and skills CLI removal steps and
 *   changes nothing, and over a Skill Forge 12 install it refuses, naming
 *   each record, since its IDE step would delete the SKF 13 skf-* folders
 *
 * Every test runs with HOME and USERPROFILE set to an empty temp folder, so
 * no skills folder in the user's home reaches a result.
 *
 * Usage: node test/test-cli-integration.js
 */

const path = require('node:path');
const os = require('node:os');
const crypto = require('node:crypto');
const { spawnSync } = require('node:child_process');
const fs = require('fs-extra');
const yaml = require('js-yaml');

// ANSI colors
const colors = {
  reset: '\u001B[0m',
  green: '\u001B[32m',
  red: '\u001B[31m',
  yellow: '\u001B[33m',
  cyan: '\u001B[36m',
  dim: '\u001B[2m',
};

let passed = 0;
let failed = 0;

function assert(condition, testName, errorMessage = '') {
  if (condition) {
    console.log(`${colors.green}✓${colors.reset} ${testName}`);
    passed++;
  } else {
    console.log(`${colors.red}✗${colors.reset} ${testName}`);
    if (errorMessage) {
      console.log(`  ${colors.dim}${errorMessage}${colors.reset}`);
    }
    failed++;
  }
}

/**
 * Create a temp directory for a test case.
 */
async function makeTempDir(label) {
  const dir = path.join(os.tmpdir(), `skf-test-${label}-${Date.now()}`);
  await fs.ensureDir(dir);
  return dir;
}

/**
 * Suppress ora spinners, console.log, and stderr writes during install to keep test output clean.
 */
function suppressConsole() {
  const origLog = console.log;
  const origStdoutWrite = process.stdout.write;
  const origStderrWrite = process.stderr.write;
  console.log = () => {};
  process.stdout.write = () => true;
  process.stderr.write = () => true;
  return () => {
    console.log = origLog;
    process.stdout.write = origStdoutWrite;
    process.stderr.write = origStderrWrite;
  };
}

// ============================================================
// ============================================================
// Tool report (tools/cli/lib/tool-check.js)
// ============================================================

const IS_WINDOWS = process.platform === 'win32';
const TOOL_LIST = path.join(__dirname, '..', 'skills', 'bmod-skf', 'scripts', 'shared', 'tool-requirements.yaml');
// eslint-disable-next-line no-control-regex -- the report is colored with chalk
const ANSI = /\u001B\[\d+(?:;\d+)*m/g;

/**
 * A stub tool in `dir`: a shell script on POSIX, a .cmd batch file on
 * Windows. `out` lines are echoed whatever the arguments; `posix` and
 * `windows` replace the script body.
 */
async function writeStub(dir, name, { out = [], posix, windows } = {}) {
  await fs.ensureDir(dir);
  if (IS_WINDOWS) {
    const body = windows ?? out.map((line) => `echo ${line}`);
    await fs.writeFile(path.join(dir, `${name}.cmd`), ['@echo off', ...body, ''].join('\r\n'));
    return;
  }
  const file = path.join(dir, name);
  await fs.writeFile(file, ['#!/bin/sh', ...(posix ?? out.map((line) => `echo '${line}'`)), ''].join('\n'));
  await fs.chmod(file, 0o755);
}

/**
 * A skill-check install in `dir` that, like skill-check 1.2.0, answers no
 * --version: run with any arguments, it writes `ran` to `marker` and exits 2.
 * The `link` layout is npm's global one on POSIX: the binary on PATH is a
 * symlink into `<dir>/../<install>/lib/node_modules/skill-check/bin/`. The
 * `shim` layout is npm's on Windows: the binary sits next to
 * `node_modules/skill-check/`. `name`, `version` and `bin` fill the
 * package.json, which `name: null` leaves out; `nameless` adds a
 * package.json with no name next to the linked binary, as a
 * `{"type": "module"}` file is.
 */
async function writeSkillCheck(
  dir,
  {
    marker,
    layout = IS_WINDOWS ? 'shim' : 'link',
    name = 'skill-check',
    version = '1.2.0',
    bin = 'bin/skill-check.js',
    nameless = false,
    install = 'global',
  },
) {
  const body = { posix: [`echo ran > '${marker}'`, 'exit 2'], windows: [`echo ran> "${marker}"`, 'exit /b 2'] };
  const manifest = name === null ? null : JSON.stringify({ name, version, bin: { 'skill-check': bin } });
  if (layout === 'shim') {
    await writeStub(dir, 'skill-check', body);
    const pkg = path.join(dir, 'node_modules', 'skill-check');
    await fs.ensureDir(pkg);
    if (manifest) await fs.writeFile(path.join(pkg, 'package.json'), manifest);
    return;
  }
  const pkg = path.join(path.dirname(dir), install, 'lib', 'node_modules', 'skill-check');
  await writeStub(path.join(pkg, 'bin'), 'skill-check.js', body);
  if (manifest) await fs.writeFile(path.join(pkg, 'package.json'), manifest);
  if (nameless) await fs.writeFile(path.join(pkg, 'bin', 'package.json'), JSON.stringify({ type: 'module' }));
  await fs.ensureDir(dir);
  await fs.symlink(path.join(pkg, 'bin', 'skill-check.js'), path.join(dir, 'skill-check'));
}

/** process.env with PATH replaced (every spelling of its name, for Windows). */
function envWithPath(...dirs) {
  const env = {};
  for (const [key, value] of Object.entries(process.env)) {
    if (key.toUpperCase() !== 'PATH') env[key] = value;
  }
  env.PATH = dirs.join(path.delimiter);
  return env;
}

function byKey(rows) {
  return Object.fromEntries(rows.map((row) => [row.key, row]));
}

/** The status a found version has against the shipped minimum of `key`. */
function expectedStatus(list, key, version) {
  const { compareVersions } = require('../tools/cli/lib/version-check');
  const minimum = list.tools[key].minimum;
  return minimum && compareVersions(version, minimum.includes('.') ? minimum : `${minimum}.0`) ? 'upgrade' : 'ok';
}

/** A POSIX stub that writes its process id to `pidFile`, then hangs as that same process. */
async function writePidStub(dir, name, pidFile) {
  await writeStub(dir, name, { posix: [`echo $$ > '${pidFile}'`, 'exec /bin/sleep 30'] });
}

/** The process id a stub wrote to `pidFile`, or null when none is written within `ms`. */
async function readPid(pidFile, ms = 5000) {
  const deadline = Date.now() + ms;
  while (Date.now() < deadline) {
    const text = await fs.readFile(pidFile, 'utf8').catch(() => '');
    if (/^\d+\n$/.test(text)) return Number(text.trim());
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
  return null;
}

/** True once process `pid` has ended (a zombie has ended too), polling for up to `ms`. POSIX only. */
async function processEnded(pid, ms = 3000) {
  const deadline = Date.now() + ms;
  for (;;) {
    const ps = spawnSync('ps', ['-o', 'stat=', '-p', String(pid)], { encoding: 'utf8' });
    if (ps.status !== 0 || ps.stdout.trim().startsWith('Z')) return true;
    if (Date.now() >= deadline) return false;
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
}

/** Kill a stub a failed check left running. */
function killStub(pid) {
  try {
    process.kill(pid, 'SIGKILL');
  } catch {
    // Already gone
  }
}

/**
 * A --require preload for a CLI run: the registry check answers `version`
 * with no network and, when SKF_TEST_SPAWN_LOG is set, each process the CLI
 * spawns is logged there as "<pid> <file>" the moment it starts.
 */
async function writeCliPreload(file, version) {
  await fs.writeFile(
    file,
    [
      "const fs = require('node:fs');",
      "const https = require('node:https');",
      "const childProcess = require('node:child_process');",
      "const { EventEmitter } = require('node:events');",
      'https.get = (url, options, callback) => {',
      '  const request = new EventEmitter();',
      '  request.destroy = () => {};',
      '  process.nextTick(() => {',
      '    const response = new EventEmitter();',
      '    response.statusCode = 200;',
      '    response.resume = () => {};',
      '    callback(response);',
      `    response.emit('data', JSON.stringify({ version: '${version}' }));`,
      "    response.emit('end');",
      '  });',
      '  return request;',
      '};',
      'const spawn = childProcess.spawn;',
      'childProcess.spawn = function (file, ...rest) {',
      '  const child = spawn.call(this, file, ...rest);',
      '  if (process.env.SKF_TEST_SPAWN_LOG && child.pid) {',
      String.raw`    fs.appendFileSync(process.env.SKF_TEST_SPAWN_LOG, child.pid + ' ' + file + '\n');`,
      '  }',
      '  return child;',
      '};',
      '',
    ].join('\n'),
  );
}

/** A folder of stub tools: every tool of the list but qmd, tessl and python3. */
async function writeToolStubs(dir) {
  await writeStub(dir, 'uv', {
    posix: [
      'case "$1" in',
      '  python) echo 3.12.4 ;;',
      String.raw`  tool) printf 'ruff v0.6.0\n- ruff\ncocoindex-code v0.2.41\n- ccc\n' ;;`,
      "  *) echo 'uv 0.12.15 (stub)' ;;",
      'esac',
    ],
    windows: [
      'if "%1"=="python" (echo 3.12.4& exit /b 0)',
      'if "%1"=="tool" (echo ruff v0.6.0& echo - ruff& echo cocoindex-code v0.2.41& echo - ccc& exit /b 0)',
      'echo uv 0.12.15 (stub)',
    ],
  });
  await writeStub(dir, 'git', { out: ['git version 1.9.5'] });
  await writeStub(dir, 'gh', { out: ['gh: no version here'] });
  await writeStub(dir, 'ast-grep', { out: ['ast-grep 0.1.0'] });
  await writeStub(dir, 'ccc', { posix: ['exit 0'], windows: ['exit /b 0'] });
  await writeSkillCheck(dir, { marker: path.join(path.dirname(dir), 'skill-check-ran') });
}

/**
 * Run `fn` with console output collected, PATH set to `pathDirs` and
 * process.exit refused: each call is recorded in `exits`, since the action's
 * own catch may swallow the error the refusal throws.
 */
async function captureRun(fn, pathDirs) {
  const printed = [];
  const exits = [];
  const orig = { log: console.log, error: console.error, out: process.stdout.write, err: process.stderr.write, exit: process.exit };
  const origPath = process.env.PATH;
  console.log = (...args) => printed.push(args.join(' '));
  console.error = (...args) => printed.push(args.join(' '));
  process.stdout.write = () => true;
  process.stderr.write = () => true;
  process.exit = (code) => {
    exits.push(code);
    throw new Error(`process.exit(${code}) was called`);
  };
  process.env.PATH = pathDirs.join(path.delimiter);
  let thrown = null;
  try {
    await fn();
  } catch (error) {
    thrown = error;
  } finally {
    console.log = orig.log;
    console.error = orig.error;
    process.stdout.write = orig.out;
    process.stderr.write = orig.err;
    process.exit = orig.exit;
    process.env.PATH = origPath;
  }
  return { printed: printed.join('\n').replaceAll(ANSI, ''), thrown, exits };
}

// The text of the .gitkeep every installer version wrote in an output folder it created.
const INSTALLER_GITKEEP = '# This file ensures the directory is tracked by git\n';

/**
 * Run `run` in a new temp project, removed after it.
 */
async function inProject(label, description, run) {
  const projectDir = await makeTempDir(label);
  try {
    await run(projectDir);
  } catch (error) {
    assert(false, `${description} completes without error`, error.stack);
  } finally {
    await fs.remove(projectDir);
  }
}

/**
 * The names in the project folder that start with {project-root}.
 */
async function literalEntries(projectDir) {
  return (await fs.readdir(projectDir)).filter((name) => name.startsWith('{project-root}'));
}

// ============================================================
// Uninstall run through its action
// ============================================================

// Every escape sequence the plan and the spinner write: colors, cursor hide and show, line erases.
// eslint-disable-next-line no-control-regex -- clack and chalk write these
const TERMINAL_ESCAPES = /\u001B\[[\d;?]*[A-Za-z]/g;

// The warning uninstall, install and update print for the entries they keep in an IDE skills folder.
const IDE_KEPT_HEADER = 'Left in place in IDE skills folders, not files SKF installed:';

/**
 * The lines a @clack/prompts warning prints under the line holding `header`,
 * each without the bar clack puts before it (`│`, or `|` where the terminal
 * has no unicode), up to the first empty one. Empty when no line holds `header`.
 */
function warnedLines(output, header) {
  const lines = output.split(/\r?\n/);
  const start = lines.findIndex((line) => line.includes(header));
  if (start === -1) return [];
  const found = [];
  for (const line of lines.slice(start + 1)) {
    const text = line.replace(/^\s*[│|]\s*/, '').trimEnd();
    if (!/^\s*[│|]/.test(line) || text === '') break;
    found.push(text);
  }
  return found;
}

/**
 * Run a command's action `fn` in `projectDir` with PATH set to `pathDirs`,
 * collecting console, stdout and stderr output with every escape sequence
 * stripped, and refusing process.exit (each call is recorded, then throws).
 * process.exitCode is cleared before the run and after it. Returns the exit
 * code the action set, the process.exit calls, the error thrown and the output.
 */
async function captureCommand(projectDir, fn, pathDirs) {
  const printed = [];
  const exits = [];
  const orig = {
    cwd: process.cwd(),
    log: console.log,
    error: console.error,
    out: process.stdout.write,
    err: process.stderr.write,
    exit: process.exit,
    path: process.env.PATH,
  };
  const collect = (chunk) => {
    printed.push(String(chunk));
    return true;
  };
  let thrown = null;
  let exitCode;
  process.exitCode = undefined;
  try {
    process.chdir(projectDir);
    console.log = (...args) => printed.push(`${args.join(' ')}\n`);
    console.error = (...args) => printed.push(`${args.join(' ')}\n`);
    process.stdout.write = collect;
    process.stderr.write = collect;
    process.exit = (code) => {
      exits.push(code);
      throw new Error(`process.exit(${code}) was called`);
    };
    process.env.PATH = pathDirs.join(path.delimiter);
    await fn();
  } catch (error) {
    thrown = error;
  } finally {
    console.log = orig.log;
    console.error = orig.error;
    process.stdout.write = orig.out;
    process.stderr.write = orig.err;
    process.exit = orig.exit;
    process.env.PATH = orig.path;
    process.chdir(orig.cwd);
    exitCode = process.exitCode;
    process.exitCode = undefined;
  }
  return { exitCode, exits, thrown, output: printed.join('').replaceAll(TERMINAL_ESCAPES, '') };
}

/**
 * Run the uninstall action in `projectDir`, the confirm prompt answering
 * `answer`. @clack/prompts is ESM-only, so its namespace cannot be patched:
 * a Module._load hook hands uninstall.js a copy whose confirm records the
 * call and returns `answer`, and uninstall.js is loaded fresh for the run
 * and dropped from the cache after it. Console and stdout output is
 * collected, and process.exit is recorded without stopping the run, since
 * each exit in the action is followed by a return or the end of the action.
 * Returns the exit codes, the output with every escape sequence stripped,
 * the cwd the action ran in and the confirm calls.
 */
async function runUninstallAction(projectDir, { answer = true } = {}) {
  const Module = require('node:module');
  const modulePath = require.resolve('../tools/cli/commands/uninstall');
  const exits = [];
  const printed = [];
  const confirmCalls = [];
  const orig = {
    load: Module._load,
    cwd: process.cwd(),
    log: console.log,
    error: console.error,
    out: process.stdout.write,
    err: process.stderr.write,
    exit: process.exit,
  };
  let cwd = null;
  try {
    Module._load = (request, ...rest) => {
      const loaded = orig.load.call(Module, request, ...rest);
      if (request !== '@clack/prompts') return loaded;
      return {
        ...loaded,
        confirm: async (options) => {
          confirmCalls.push(options);
          return answer;
        },
      };
    };
    delete require.cache[modulePath];
    const uninstall = require(modulePath);
    process.chdir(projectDir);
    cwd = process.cwd();
    const collect = (chunk) => {
      printed.push(String(chunk));
      return true;
    };
    console.log = (...args) => printed.push(`${args.join(' ')}\n`);
    console.error = (...args) => printed.push(`${args.join(' ')}\n`);
    process.stdout.write = collect;
    process.stderr.write = collect;
    process.exit = (code) => {
      exits.push(code);
    };
    await uninstall.action();
  } finally {
    console.log = orig.log;
    console.error = orig.error;
    process.stdout.write = orig.out;
    process.stderr.write = orig.err;
    process.exit = orig.exit;
    process.chdir(orig.cwd);
    Module._load = orig.load;
    delete require.cache[modulePath];
  }
  return { exits, output: printed.join('').replaceAll(TERMINAL_ESCAPES, ''), cwd, confirmCalls };
}

// ============================================================
// Skill Forge 12 and 13 projects
// ============================================================

const FIXTURE_SOURCE = path.join(__dirname, 'fixtures', 'v12-install');
// test/fixtures/v12-install as the project it stands for, written by copyFixture once at the start of the run.
let FIXTURE = null;
const PACKAGE_VERSION = require('../package.json').version;

/** Every file under `dir`, as paths relative to it with the platform's separator, sorted. */
async function filesUnder(dir) {
  const out = [];
  const walk = async (rel) => {
    for (const entry of await fs.readdir(path.join(dir, rel), { withFileTypes: true })) {
      const entryRel = path.join(rel, entry.name);
      if (entry.isDirectory()) await walk(entryRel);
      else out.push(entryRel);
    }
  };
  await walk('');
  return out.sort();
}

/**
 * Copy test/fixtures/v12-install into `dest` as the project it stands for.
 * The fixture stores each name this repository's .gitignore would ignore
 * (_bmad, .claude, .cursor, skills), and the project's own .gitignore, with a
 * leading @, so git tracks them without a forced add; the copy drops it.
 */
async function copyFixture(dest) {
  for (const rel of await filesUnder(FIXTURE_SOURCE)) {
    const target = rel
      .split(path.sep)
      .map((segment) => segment.replace(/^@/, ''))
      .join(path.sep);
    await fs.copy(path.join(FIXTURE_SOURCE, rel), path.join(dest, target));
  }
}

/**
 * Write a Skill Forge 12 install into `projectDir` the way the 12.x npm
 * installer did, from the files of test/fixtures/v12-install (written by the
 * 12.0.1 installer): _bmad/skf/ and its config.yaml, the skf-* folders and
 * shared/ in each IDE's skills folder, the sidecar, _skf-learn/ when
 * `learning`, each output folder's .gitkeep, the .gitignore entry for the
 * sidecar, and the manifest listing every file. The CLI no longer installs,
 * so the uninstall and migrate tests build an install this way.
 */
async function installV12(
  projectDir,
  { ides = ['claude-code'], learning = false, skillsFolder = 'skills', forgeFolder = 'forge-data', projectName = 'v12-test' } = {},
) {
  const { loadPlatforms } = require('../tools/cli/lib/ide-skills');
  const platforms = loadPlatforms().platforms;
  const files = { skf: [], sidecar: [], ide_skills: [], learning: [], output: [] };
  const directories = [];
  const copyListed = async (from, to, list, keep = () => true) => {
    for (const rel of await filesUnder(from)) {
      if (!keep(rel)) continue;
      await fs.copy(path.join(from, rel), path.join(to, rel));
      list.push(path.relative(projectDir, path.join(to, rel)));
    }
  };

  const skfDir = path.join(projectDir, '_bmad', 'skf');
  await copyListed(path.join(FIXTURE, '_bmad', 'skf'), skfDir, files.skf);
  await fs.writeFile(
    path.join(skfDir, 'config.yaml'),
    [
      '# SKF Configuration - Generated by installer',
      'user_name: Tester',
      `project_name: ${projectName}`,
      'communication_language: en',
      'document_output_language: en',
      'output_folder: _bmad-output',
      `skills_output_folder: ${JSON.stringify(skillsFolder)}`,
      `forge_data_folder: ${JSON.stringify(forgeFolder)}`,
      'sidecar_path: _bmad/_memory/forger-sidecar',
      'skf_folder: _bmad/skf',
      'health_check_repo: armelhbobdad/bmad-module-skill-forge',
      'health_check_autosubmit: false',
      yaml.dump({ ides }).trimEnd(),
      `install_learning: ${learning}`,
      '',
    ].join('\n'),
  );
  directories.push('_bmad/skf');

  const sidecar = path.join('_bmad', '_memory', 'forger-sidecar');
  await copyListed(path.join(FIXTURE, sidecar), path.join(projectDir, sidecar), files.sidecar);
  directories.push(sidecar.split(path.sep).join('/'));

  for (const ide of ides) {
    const target = platforms[ide].installer.target_dir;
    await copyListed(path.join(FIXTURE, '.claude', 'skills'), path.join(projectDir, target), files.ide_skills, (rel) => {
      const top = rel.split(path.sep)[0];
      return top.startsWith('skf-') || top === 'shared';
    });
    directories.push(target);
  }

  if (learning) {
    await copyListed(path.join(FIXTURE, '_skf-learn'), path.join(projectDir, '_skf-learn'), files.learning, (rel) => rel !== 'my-notes.md');
    directories.push('_skf-learn');
  }

  for (const folder of [skillsFolder, forgeFolder]) {
    const gitkeep = path.join(projectDir, folder, '.gitkeep');
    await fs.outputFile(gitkeep, INSTALLER_GITKEEP);
    files.output.push(path.relative(projectDir, gitkeep));
  }

  await fs.appendFile(path.join(projectDir, '.gitignore'), '_bmad/_memory/\n');
  const manifest = {
    version: '12.0.1',
    installed_at: '2026-12-10T00:00:00.000Z',
    action: 'fresh',
    module: 'skf',
    skf_folder: '_bmad/skf',
    ides,
    skills_output_folder: skillsFolder,
    forge_data_folder: forgeFolder,
    directories,
    files,
  };
  await fs.outputFile(
    path.join(projectDir, '_bmad', '_config', 'skf-manifest.yaml'),
    `# SKF Installation Manifest - Generated by installer\n# Do not edit manually\n${yaml.dump(manifest, { lineWidth: -1 })}`,
  );
  return manifest;
}

// The bmod.toml record `npx skills add` installs for Skill Forge 13, with the defaults of design A2.
const BMOD_SKF_RECORD = `[bmod]
code = "skf"
version = "13.0.0"
update_source = "github:armelhbobdad/bmad-module-skill-forge/skills"
skills = ["skf-forger", "skf-init-forge"]

[bmod.config_defaults]
sidecar_path = "{project-root}/_bmad/_memory/forger-sidecar"
health_check_repo = "armelhbobdad/bmad-module-skill-forge"
health_check_autosubmit = false
`;

// What "bmad setup skf" writes into _bmad/config.toml: the answers to the questions of SKF.
const SETUP_CONFIG = `[core]
project_name = "acme-app"
output_folder = "{project-root}/_bmad-output"

[modules.skf]
skills_output_folder = "{project-root}/skills"
forge_data_folder = "{project-root}/forge-data"
`;

/**
 * A stand-in for BMAD v7's _bmad/scripts/resolve_config.py, which the
 * repository does not ship: it merges the config layers lowest to highest
 * ([bmod.config_defaults] of each installed bmod.toml record, then
 * _bmad/config.toml, _bmad/custom/config.toml, _bmad/custom/config.user.toml)
 * and prints, for each --key, the value at that dotted key, as JSON keyed by
 * the key, as the real resolver does.
 */
const STUB_RESOLVER = `import argparse, json, pathlib, tomllib

def merge(base, over):
    for key, value in over.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            merge(base[key], value)
        else:
            base[key] = value
    return base

parser = argparse.ArgumentParser()
parser.add_argument("--project-root", required=True)
parser.add_argument("--key", action="append", default=[])
args = parser.parse_args()
root = pathlib.Path(args.project_root)
config = {}
for record in sorted(root.glob(".*/skills/bmod-*/bmod.toml")):
    bmod = tomllib.loads(record.read_text(encoding="utf-8")).get("bmod", {})
    if bmod.get("code") and bmod.get("config_defaults"):
        merge(config, {"modules": {bmod["code"]: dict(bmod["config_defaults"])}})
for rel in ("_bmad/config.toml", "_bmad/custom/config.toml", "_bmad/custom/config.user.toml"):
    layer = root / rel
    if layer.is_file():
        merge(config, tomllib.loads(layer.read_text(encoding="utf-8")))
out = {}
for key in args.key:
    node = config
    for part in key.split("."):
        node = node.get(part, {}) if isinstance(node, dict) else {}
    out[key] = node
print(json.dumps(out, indent=2))
`;

/**
 * Write a BMAD v7 project with Skill Forge 13 installed by the skills CLI for
 * Claude Code into `projectDir`: the bmad skill and the bmod-core-tools and
 * bmod-skf records, skf-forger/ and skf-init-forge/ (each holding the
 * bmod.toml SKF 13 skills carry), _bmad/scripts/ with the stub resolver, and
 * _bmad/skf/scripts/. `v12` first copies test/fixtures/v12-install (see
 * copyFixture), so the SKF 13 skills
 * replace two of its Claude Code skill folders, as `npx skills add` does;
 * `setUp` writes the [modules.skf] answers `bmad setup skf` writes.
 */
async function makeV13Project(projectDir, { v12 = true, setUp = true } = {}) {
  if (v12) {
    await fs.copy(FIXTURE, projectDir);
  }
  const skills = path.join(projectDir, '.claude', 'skills');
  await fs.outputFile(path.join(projectDir, '_bmad', 'scripts', 'resolve_config.py'), STUB_RESOLVER);
  await fs.outputFile(path.join(projectDir, '_bmad', 'scripts', 'setup_check.py'), '# BMAD v7 marker for the tests\n');
  await fs.outputFile(path.join(projectDir, '_bmad', 'skf', 'scripts', 'skf-preflight.py'), '# SKF 13 module script stand-in\n');
  await fs.copy(TOOL_LIST, path.join(projectDir, '_bmad', 'skf', 'scripts', 'shared', 'tool-requirements.yaml'));
  await fs.outputFile(path.join(skills, 'bmad', 'SKILL.md'), '---\nname: bmad\ndescription: stand-in\n---\n');
  await fs.outputFile(path.join(skills, 'bmod-core-tools', 'bmod.toml'), '[bmod]\ncode = "core-tools"\nversion = "7.2.1"\n');
  await fs.outputFile(path.join(skills, 'bmod-skf', 'bmod.toml'), BMOD_SKF_RECORD);
  for (const name of ['skf-forger', 'skf-init-forge']) {
    await fs.remove(path.join(skills, name));
    await fs.outputFile(path.join(skills, name, 'SKILL.md'), `---\nname: ${name}\ndescription: SKF 13 stand-in\n---\n`);
    await fs.outputFile(path.join(skills, name, 'bmod.toml'), '[skill]\nbmod = "skf"\n');
  }
  if (setUp) await fs.outputFile(path.join(projectDir, '_bmad', 'config.toml'), SETUP_CONFIG);
}

/** The first Python 3.11 or later the CLI finds, or null (see tools/cli/lib/python.js). */
const PYTHON = (() => {
  try {
    return require('../tools/cli/lib/python').findPython();
  } catch {
    return null;
  }
})();

/**
 * Run the CLI with `args` in `cwd`, the registry check answered with no
 * network by `preload`. `env` defaults to this process's (PATH included, so
 * Python is found). Returns the exit status and the output with every escape
 * sequence stripped.
 */
function runCli(preload, args, cwd, env = process.env) {
  const cli = path.join(__dirname, '..', 'tools', 'cli', 'skf-cli.js');
  const run = spawnSync(process.execPath, ['--require', preload, cli, ...args], { cwd, env, encoding: 'utf8', timeout: 120_000 });
  const stdout = (run.stdout || '').replaceAll(TERMINAL_ESCAPES, '');
  const stderr = (run.stderr || '').replaceAll(TERMINAL_ESCAPES, '');
  return { status: run.status, error: run.error, stdout, stderr, output: `${stdout}${stderr}` };
}

/** Parse the one JSON object `migrate --json` prints, or null. */
function migrateJson(run) {
  try {
    return JSON.parse(run.stdout);
  } catch {
    return null;
  }
}

/**
 * Every file and folder under `dir`, keyed by its path from `dir` with
 * forward slashes: a file maps to its bytes as base64, a folder to '/'.
 */
async function projectSnapshot(dir, prefix = '') {
  const snapshot = {};
  for (const entry of await fs.readdir(path.join(dir, prefix), { withFileTypes: true })) {
    const rel = prefix ? `${prefix}/${entry.name}` : entry.name;
    if (entry.isDirectory()) {
      snapshot[`${rel}/`] = '/';
      Object.assign(snapshot, await projectSnapshot(dir, rel));
    } else {
      snapshot[rel] = (await fs.readFile(path.join(dir, rel))).toString('base64');
    }
  }
  return snapshot;
}

/** The keys that differ between two snapshots, for a failure message. */
function snapshotChanges(before, after) {
  const keys = new Set([...Object.keys(before), ...Object.keys(after)]);
  return [...keys].filter((key) => before[key] !== after[key]).join(', ');
}

// Test Suites
// ============================================================

async function testInstallAndUpdateSteps() {
  console.log(`${colors.yellow}Test Suite 1: Install and Update Print the Pinned Steps and Change Nothing${colors.reset}\n`);

  const root = await makeTempDir('steps');
  try {
    const preload = path.join(root, 'fake-registry.js');
    await writeCliPreload(preload, '0.0.1');
    const noTools = path.join(root, 'no-tools');
    await fs.ensureDir(noTools);
    const env = envWithPath(noTools);
    const version = PACKAGE_VERSION;
    const core = "npx skills add bmad-code-org/BMAD-METHOD/skills/core-tools#v7.2.1 --skill '*'";
    const skf = `npx skills add armelhbobdad/bmad-module-skill-forge#v${version} --skill '*'`;
    const viaBmad = `npx bmad-method install -m armelhbobdad/bmad-module-skill-forge/skills#v${version}`;
    // Every pinned ref in an output: SKF's at this package's version, the core tools' at 7.2.1.
    const pins = (output) => [...output.matchAll(/#v(\S+?)(?=['\s]|$)/gm)].map((match) => match[1]);
    const pinnedRight = (output) => pins(output).every((pin) => pin === version || pin === '7.2.1');
    const inOrder = (output, parts) =>
      parts.every((part, index) => output.includes(part) && (index === 0 || output.indexOf(part) > output.indexOf(parts[index - 1])));

    // Run `command` in a project `build` made, check it exits 0, changes nothing,
    // holds no em dash and pins every ref; return its output.
    const project = async (name, build) => {
      const dir = path.join(root, name);
      await fs.ensureDir(dir);
      await build(dir);
      return dir;
    };
    const run = async (command, dir, label, runEnv = env) => {
      const before = await projectSnapshot(dir);
      const result = runCli(preload, [command], dir, runEnv);
      assert(result.status === 0, `${label}: ${command} exits 0`, `${result.status} ${result.error || ''} ${result.output}`);
      const after = await projectSnapshot(dir);
      assert(JSON.stringify(after) === JSON.stringify(before), `${label}: ${command} changes nothing`, snapshotChanges(before, after));
      assert(!result.output.includes('\u2014'), `${label}: ${command} prints no em dash`);
      assert(
        pinnedRight(result.output),
        `${label}: every ref ${command} names is v${version} or the core tools' v7.2.1`,
        pins(result.output).join(', '),
      );
      assert(!/\n {2}Tools\n/.test(result.stdout), `${label}: ${command} prints no tool report`, result.stdout);
      return result.output;
    };

    const empty = await project('empty', async () => {});
    const fresh = await run('install', empty, 'empty folder');
    assert(
      inOrder(fresh, [core, skf, viaBmad, 'bmad setup skf', '/skf-init-forge']),
      'empty folder: install names the core tools, SKF by the skills CLI or the BMAD installer, setup, then /skf-init-forge',
      fresh,
    );
    assert(!fresh.includes('bmad migrate skf'), 'empty folder: install has no migrate step', fresh);
    assert(fresh.includes('This command installed nothing.'), 'empty folder: install says it installed nothing', fresh);
    assert(
      fresh.includes(`npx bmad-module-skill-forge@${version} status shows what the project holds`) &&
        !fresh.includes('npx bmad-module-skill-forge status'),
      'empty folder: the status command install prints names this release',
      fresh,
    );
    const freshUpdate = await run('update', empty, 'empty folder');
    assert(
      freshUpdate.includes('Skill Forge is not installed in this directory.') && inOrder(freshUpdate, [core, skf, 'bmad setup skf']),
      'empty folder: update says SKF is not installed and prints the install steps',
      freshUpdate,
    );

    const withBmad = await project('with-bmad', async (dir) => {
      await fs.outputFile(path.join(dir, '.cursor', 'skills', 'bmad', 'SKILL.md'), '---\nname: bmad\n---\n');
    });
    const bmadFound = await run('install', withBmad, 'bmad skill in .cursor/skills');
    assert(
      !bmadFound.includes(core) &&
        bmadFound.includes('.cursor/skills/bmad') &&
        inOrder(bmadFound, ['1. Install Skill Forge', skf, 'bmad setup skf']),
      'bmad skill found: install drops the core-tools step and starts with SKF',
      bmadFound,
    );

    // The bmad skill installed for the user, in the home folder, counts too.
    const home = path.join(root, 'home');
    await fs.outputFile(path.join(home, '.claude', 'skills', 'bmad', 'SKILL.md'), '---\nname: bmad\n---\n');
    const globalBmad = await run('install', empty, 'bmad skill in the home folder', { ...env, HOME: home, USERPROFILE: home });
    assert(
      !globalBmad.includes(core) && globalBmad.includes('~/.claude/skills/bmad'),
      'bmad skill in the home folder: no core-tools step',
      globalBmad,
    );

    const v12 = await project('v12', async (dir) => {
      await installV12(dir, { ides: ['claude-code', 'cursor'], learning: true });
    });
    const v12Install = await run('install', v12, 'Skill Forge 12 install');
    assert(
      inOrder(v12Install, [
        core,
        skf,
        'bmad setup skf',
        'bmad migrate skf',
        `npx bmad-module-skill-forge@${version} migrate`,
        '/skf-init-forge',
      ]),
      'Skill Forge 12 install: install adds the migrate step after setup and before /skf-init-forge',
      v12Install,
    );
    // npx can reuse a cached Skill Forge 12 copy, which has no migrate: the printed command names this release.
    assert(
      v12Install.includes(`npx bmad-module-skill-forge@${PACKAGE_VERSION} migrate`) &&
        !v12Install.includes('npx bmad-module-skill-forge migrate'),
      "Skill Forge 12 install: the printed migrate command carries package.json's version",
      v12Install,
    );
    assert(
      v12Install.includes('Skill Forge 12 is installed here (_bmad/skf/config.yaml)'),
      'Skill Forge 12 install: install says where it found SKF 12',
      v12Install,
    );
    const v12Update = await run('update', v12, 'Skill Forge 12 install');
    assert(
      inOrder(v12Update, [skf, 'bmad setup skf', 'bmad migrate skf']),
      'Skill Forge 12 install: update prints the steps to 13 with migrate',
      v12Update,
    );

    // BMAD v6: its manifest and no v7 marker. Stay on Skill Forge 12.
    const v6 = await project('v6', async (dir) => {
      await installV12(dir);
      await fs.outputFile(path.join(dir, '_bmad', '_config', 'manifest.yaml'), 'installation:\n  version: 6.0.0\n');
    });
    const v6Install = await run('install', v6, 'BMAD v6 project');
    assert(
      v6Install.includes('Stay on Skill Forge 12:') &&
        v6Install.includes('npx bmad-module-skill-forge@12 install') &&
        !v6Install.includes('npx skills add'),
      'BMAD v6 project: install says to stay on Skill Forge 12 with @12 install, and names no skills CLI step',
      v6Install,
    );
    const v6Update = await run('update', v6, 'BMAD v6 project');
    assert(v6Update.includes('npx bmad-module-skill-forge@12 update'), 'BMAD v6 project: update names @12 update', v6Update);
    for (const [label, marker] of [
      ['_bmad/scripts/bmod_utils.py', path.join('_bmad', 'scripts', 'bmod_utils.py')],
      ['bmod-core-tools/bmod.toml in .agents/skills', path.join('.agents', 'skills', 'bmod-core-tools', 'bmod.toml')],
    ]) {
      const mixed = await project(`v6-${label.replaceAll(/\W+/g, '-')}`, async (dir) => {
        await fs.outputFile(path.join(dir, '_bmad', '_config', 'manifest.yaml'), 'installation:\n  version: 6.0.0\n');
        await fs.outputFile(path.join(dir, marker), '[bmod]\ncode = "core-tools"\n');
      });
      const output = await run('install', mixed, `v6 manifest with ${label}`);
      assert(
        !output.includes('Stay on Skill Forge 12') && output.includes(skf),
        `v6 manifest with ${label}: a BMAD v7 project, install prints the 13 steps`,
        output,
      );
    }

    const v13 = await project('v13', async (dir) => {
      await makeV13Project(dir, { v12: false });
    });
    for (const command of ['install', 'update']) {
      const output = await run(command, v13, 'Skill Forge 13 install');
      assert(
        output.includes('Skill Forge 13.0.0 is') &&
          output.includes('(.claude/skills/bmod-skf/bmod.toml)') &&
          inOrder(output, ['npx skills update', skf, 'bmad setup']) &&
          !output.includes('bmad migrate skf'),
        `Skill Forge 13 install: ${command} names the record and prints the update steps`,
        output,
      );
    }
    const both = await project('v13-and-v12', async (dir) => {
      await makeV13Project(dir);
    });
    const bothUpdate = await run('update', both, 'Skill Forge 13 beside 12');
    assert(
      inOrder(bothUpdate, ['npx skills update', 'bmad setup', 'bmad migrate skf']),
      'Skill Forge 13 beside 12: update ends with the migrate step',
      bothUpdate,
    );
  } catch (error) {
    assert(false, 'install and update steps complete without error', error.stack);
  } finally {
    await fs.remove(root);
  }

  console.log('');
}

async function testStatus() {
  console.log(`${colors.yellow}Test Suite 2: Status Reports Skill Forge 12, 13, Both or None${colors.reset}\n`);

  const root = await makeTempDir('status');
  try {
    const { getStatus } = require('../tools/cli/commands/status');
    const preload = path.join(root, 'fake-registry.js');
    await writeCliPreload(preload, '0.0.1');
    const noTools = path.join(root, 'no-tools');
    await fs.ensureDir(noTools);

    const empty = path.join(root, 'empty');
    await fs.ensureDir(empty);
    const none = runCli(preload, ['status'], empty, envWithPath(noTools));
    assert(none.status === 0 && /State: +not installed/.test(none.stdout), 'no SKF: status exits 0 and says not installed', none.output);
    assert(
      none.stdout.includes('Tools: not checked, no installed SKF tool list (tool-requirements.yaml) could be read'),
      'no SKF: status checks no tool, with no installed list',
      none.stdout,
    );

    const v12 = path.join(root, 'v12');
    await fs.copy(FIXTURE, v12);
    const v12Status = await getStatus(v12);
    assert(v12Status.kind === 'v12', 'the fixture: kind v12', v12Status.kind);
    assert(
      v12Status.v12?.version === '12.0.1' && JSON.stringify(v12Status.v12?.ides) === '["claude-code","cursor"]',
      'the fixture: version 12.0.1, for claude-code and cursor',
      JSON.stringify(v12Status.v12),
    );
    assert(
      v12Status.tier === 'Forge' && v12Status.sidecar.exists,
      'the fixture: tier Forge from the sidecar',
      JSON.stringify(v12Status.sidecar),
    );
    assert(
      ['_bmad/skf/config.yaml', '_bmad/_config/skf-manifest.yaml', '.claude/skills/skf-forger/', '_skf-learn/'].every((entry) =>
        v12Status.leftovers.includes(entry),
      ),
      'the fixture: the leftovers name config.yaml, the manifest, an IDE skill folder and _skf-learn/',
      v12Status.leftovers.join(', '),
    );
    const v12Text = runCli(preload, ['status'], v12, envWithPath(noTools));
    assert(
      v12Text.status === 0 && v12Text.stdout.includes('Skill Forge 12 (npm installer)') && /\n {2}Tools\n/.test(v12Text.stdout),
      "the fixture: status says Skill Forge 12 and prints the tool report from SKF 12's list",
      v12Text.output,
    );
    assert(
      v12Text.stdout.includes(`npx bmad-module-skill-forge@${PACKAGE_VERSION} install prints the steps to Skill Forge 13`),
      'the fixture: status names this release in the install command it prints',
      v12Text.stdout,
    );

    const notSetUp = path.join(root, 'not-set-up');
    await makeV13Project(notSetUp, { v12: false, setUp: false });
    const notSetUpStatus = await getStatus(notSetUp);
    assert(
      notSetUpStatus.kind === 'v13' &&
        notSetUpStatus.state.records[0]?.version === '13.0.0' &&
        notSetUpStatus.state.moduleTableIn.length === 0,
      'Skill Forge 13 before setup: kind v13, record version 13.0.0, no [modules.skf] table',
      JSON.stringify({ kind: notSetUpStatus.kind, records: notSetUpStatus.state.records }),
    );
    const notSetUpText = runCli(preload, ['status'], notSetUp, envWithPath(noTools));
    assert(
      notSetUpText.stdout.includes('ask the bmad skill to run "bmad setup skf"'),
      'Skill Forge 13 before setup: status says to run bmad setup skf',
      notSetUpText.stdout,
    );

    if (PYTHON) {
      const both = path.join(root, 'both');
      await makeV13Project(both);
      const bothStatus = await getStatus(both);
      assert(bothStatus.kind === 'both', 'Skill Forge 13 beside 12: kind both', bothStatus.kind);
      assert(
        bothStatus.config?.skills_output_folder === '{project-root}/skills' && bothStatus.config?.health_check_autosubmit === false,
        'Skill Forge 13 beside 12: [modules.skf] read through resolve_config.py',
        JSON.stringify(bothStatus.config) + bothStatus.configError,
      );
      assert(
        bothStatus.leftovers.includes('.cursor/skills/skf-forger/') && !bothStatus.leftovers.includes('.claude/skills/skf-forger/'),
        'Skill Forge 13 beside 12: an skf-* folder holding bmod.toml is no leftover',
        bothStatus.leftovers.join(', '),
      );
      const bothText = runCli(preload, ['status'], both, envWithPath(noTools));
      assert(
        bothText.stdout.includes(`Move them into a backup: npx bmad-module-skill-forge@${PACKAGE_VERSION} migrate --dry-run, then --yes`),
        'Skill Forge 13 beside 12: status names this release in the migrate command it prints',
        bothText.stdout,
      );
    } else {
      console.log(`${colors.dim}  [modules.skf] values: skipped, no Python 3.11 or later${colors.reset}`);
    }
  } catch (error) {
    assert(false, 'status completes without error', error.stack);
  } finally {
    await fs.remove(root);
  }

  console.log('');
}

async function testMigrateRefuses() {
  console.log(`${colors.yellow}Test Suite 3: Migrate Refuses, Changing Nothing${colors.reset}\n`);

  const root = await makeTempDir('migrate-refuses');
  try {
    const preload = path.join(root, 'fake-registry.js');
    await writeCliPreload(preload, '0.0.1');
    const empty = path.join(root, 'empty-path');
    await fs.ensureDir(empty);

    // Run migrate in a project `build` made, with `args` and `env`; check it exits 1, changes nothing, and refuses for `reason`.
    const refuses = async (label, build, { args = ['--yes'], env = process.env, reason, says }) => {
      const dir = path.join(root, label.replaceAll(/\W+/g, '-'));
      await fs.ensureDir(dir);
      await build(dir);
      const before = await projectSnapshot(dir);
      const json = runCli(preload, ['migrate', ...args, '--json'], dir, env);
      const parsed = migrateJson(json);
      assert(json.status === 1, `${label}: migrate --json exits 1`, `${json.status} ${json.output}`);
      assert(parsed?.status === 'refused' && parsed?.reason === reason, `${label}: the JSON says refused, ${reason}`, json.stdout);
      const text = runCli(preload, ['migrate', ...args], dir, env);
      assert(
        text.status === 1 && text.output.includes(says) && text.output.includes('Nothing was changed.') && !/\n\s+at /.test(text.output),
        `${label}: migrate says why and that nothing was changed, with no stack trace`,
        text.output,
      );
      const after = await projectSnapshot(dir);
      assert(JSON.stringify(after) === JSON.stringify(before), `${label}: nothing in the project changes`, snapshotChanges(before, after));
    };

    await refuses('the fixture alone', (dir) => fs.copy(FIXTURE, dir), {
      reason: 'not-set-up',
      says: 'Ask the bmad skill to run "bmad setup skf" first',
    });
    await refuses('Skill Forge 13 installed, not set up', (dir) => makeV13Project(dir, { setUp: false }), {
      reason: 'not-set-up',
      says: 'no [modules.skf] table in _bmad/config.toml or _bmad/custom/config*.toml',
    });
    // No Python on PATH, so no interpreter at all: python3, python, py and uv are all missing.
    await refuses('no Python 3.11', (dir) => makeV13Project(dir), {
      env: envWithPath(empty),
      reason: 'no-python',
      says: 'migrate needs Python 3.11 or later',
    });
    if (PYTHON) {
      await refuses(
        'a config layer that does not parse',
        async (dir) => {
          await makeV13Project(dir);
          await fs.outputFile(path.join(dir, '_bmad', 'custom', 'config.toml'), '[modules.skf\nbroken = \n');
        },
        { reason: 'bad-config', says: '_bmad/custom/config.toml is not valid TOML' },
      );
      // No --yes and no terminal to ask: the plan, then exit 1.
      const noYes = path.join(root, 'no-yes');
      await makeV13Project(noYes);
      const before = await projectSnapshot(noYes);
      const json = runCli(preload, ['migrate', '--json'], noYes);
      const text = runCli(preload, ['migrate'], noYes);
      assert(
        json.status === 1 && migrateJson(json)?.status === 'needs-yes',
        'no --yes and no terminal: --json exits 1, status needs-yes',
        json.output,
      );
      assert(
        text.status === 1 &&
          text.stdout.includes('Move into .skf-v12-backup-') &&
          text.stdout.includes('Nothing was changed: run again with --yes'),
        'no --yes and no terminal: prints the plan, then says to run again with --yes',
        text.output,
      );
      const after = await projectSnapshot(noYes);
      assert(
        JSON.stringify(after) === JSON.stringify(before),
        'no --yes and no terminal: nothing in the project changes',
        snapshotChanges(before, after),
      );
    } else {
      console.log(`${colors.dim}  bad TOML and no --yes: skipped, no Python 3.11 or later${colors.reset}`);
    }

    const missing = runCli(preload, ['migrate', '--project-root', path.join(root, 'nowhere'), '--json'], root);
    assert(
      missing.status === 1 && migrateJson(missing)?.reason === 'no-project',
      'a --project-root that does not exist: exits 1, no-project',
      missing.output,
    );
  } catch (error) {
    assert(false, 'migrate refusals complete without error', error.stack);
  } finally {
    await fs.remove(root);
  }

  console.log('');
}

async function testMigrateRuns() {
  console.log(`${colors.yellow}Test Suite 4: Migrate the Fixture: Dry Run, Real Run, Second Run${colors.reset}\n`);

  if (!PYTHON) {
    // CI's runners carry Python 3.11 or later; the suite needs it for tomllib and the resolver.
    console.log(`${colors.dim}  skipped, no Python 3.11 or later${colors.reset}\n`);
    return;
  }
  const root = await makeTempDir('migrate');
  try {
    const preload = path.join(root, 'fake-registry.js');
    await writeCliPreload(preload, '0.0.1');
    const project = path.join(root, 'project');
    await makeV13Project(project);
    const original = await projectSnapshot(project);

    // The Skill Forge 12 entries migrate moves: _bmad/skf/ but scripts/, the
    // manifest, _skf-learn/, and in each skills folder the skf-* folders
    // without bmod.toml and SKF's shared/.
    const expectedMoves = [
      '_bmad/skf/VERSION',
      '_bmad/skf/config.yaml',
      '_bmad/skf/knowledge',
      '_bmad/skf/module-help.csv',
      '_bmad/skf/module.yaml',
      '_bmad/skf/shared',
      '_bmad/skf/skf-create-skill',
      '_bmad/skf/skf-forger',
      '_bmad/skf/skf-setup',
      '_bmad/_config/skf-manifest.yaml',
      '_skf-learn',
      '.claude/skills/skf-create-skill',
      '.claude/skills/skf-setup',
      '.claude/skills/shared',
      '.cursor/skills/skf-create-skill',
      '.cursor/skills/skf-forger',
      '.cursor/skills/skf-setup',
      '.cursor/skills/shared',
    ];
    // The SKF 12 values of the fixture's config.yaml that differ from the SKF 13 defaults the project still has.
    const expectedRestores = {
      skills_output_folder: '{project-root}/compiled-skills',
      health_check_repo: 'acme-org/skf-fork',
      health_check_autosubmit: true,
      ides: ['claude-code', 'cursor'],
    };

    // Dry run: the plan, and no change.
    const dryText = runCli(preload, ['migrate', '--dry-run'], project);
    assert(dryText.status === 0, 'dry run: exits 0', dryText.output);
    assert(
      /Backup folder: \.skf-v12-backup-\d{8}-\d{4}\//.test(dryText.stdout) &&
        dryText.stdout.includes('skills_output_folder = "{project-root}/compiled-skills"') &&
        dryText.stdout.includes('Dry run: nothing was changed.'),
      'dry run: prints the backup folder, the restores and that nothing was changed',
      dryText.stdout,
    );
    const dry = migrateJson(runCli(preload, ['migrate', '--dry-run', '--json'], project));
    assert(dry?.status === 'planned' && dry?.dry_run === true, 'dry run --json: status planned', JSON.stringify(dry));
    assert(
      JSON.stringify(dry?.moves.map((move) => move.path).toSorted()) === JSON.stringify(expectedMoves.toSorted()),
      'dry run --json: the moves are exactly the Skill Forge 12 entries',
      JSON.stringify(dry?.moves.map((move) => move.path)),
    );
    assert(
      JSON.stringify(Object.fromEntries(dry?.restores.map((restore) => [restore.key, restore.value]) ?? [])) ===
        JSON.stringify(expectedRestores),
      'dry run --json: the restores are the SKF 12 values that still equal the defaults',
      JSON.stringify(dry?.restores),
    );
    assert(
      dry?.agents_left.length === 1 && dry.agents_left[0].ide === 'cursor',
      'dry run --json: Cursor is named as left with no Skill Forge 13 skills',
      JSON.stringify(dry?.agents_left),
    );
    assert(
      dry?.notes.some((note) => note.startsWith('user_name is not read any more')),
      'dry run --json: a note says user_name is not read any more',
      JSON.stringify(dry?.notes),
    );
    const afterDry = await projectSnapshot(project);
    assert(
      JSON.stringify(afterDry) === JSON.stringify(original),
      'dry run: nothing in the project changes',
      snapshotChanges(original, afterDry),
    );

    // Real run.
    const real = runCli(preload, ['migrate', '--yes', '--json'], project);
    const result = migrateJson(real);
    assert(real.status === 0 && result?.status === 'migrated', 'real run: exits 0, status migrated', real.output);
    assert(
      JSON.stringify(result?.moved.toSorted()) === JSON.stringify(expectedMoves.toSorted()),
      'real run: every planned entry moved',
      JSON.stringify(result?.moved),
    );
    const backups = (await fs.readdir(project)).filter((name) => name.startsWith('.skf-v12-backup-'));
    assert(
      backups.length === 1 && backups[0] === result?.backup,
      'real run: one backup folder, the one the plan named',
      backups.join(', '),
    );
    const backup = backups[0];
    const after = await projectSnapshot(project);

    // Migration checklist, each item checked from the files.
    // 1. resolve_config.py --key modules.skf shows the restored values.
    const resolved = spawnSync(
      PYTHON[0],
      [...PYTHON.slice(1), path.join(project, '_bmad', 'scripts', 'resolve_config.py'), '--project-root', project, '--key', 'modules.skf'],
      { encoding: 'utf8' },
    );
    const skf = JSON.parse(resolved.stdout || '{}')['modules.skf'] || {};
    assert(
      Object.entries(expectedRestores).every(([key, value]) => JSON.stringify(skf[key]) === JSON.stringify(value)) &&
        skf.forge_data_folder === '{project-root}/forge-data',
      'checklist: resolve_config.py --key modules.skf shows the restored values',
      resolved.stdout + resolved.stderr,
    );
    const custom = await fs.readFile(path.join(project, '_bmad', 'custom', 'config.toml'), 'utf8');
    assert(
      custom.includes('[modules.skf]') &&
        custom.includes('skills_output_folder = "{project-root}/compiled-skills"') &&
        custom.includes('health_check_repo = "acme-org/skf-fork"') &&
        custom.includes('health_check_autosubmit = true') &&
        custom.includes('ides = ["claude-code", "cursor"]'),
      'checklist: the restored values sit under [modules.skf] in _bmad/custom/config.toml',
      custom,
    );
    // 2. _bmad/skf/ holds only scripts/.
    const moduleLeft = await fs.readdir(path.join(project, '_bmad', 'skf'));
    assert(JSON.stringify(moduleLeft) === '["scripts"]', 'checklist: _bmad/skf/ holds only scripts/', moduleLeft.join(', '));
    // 3. No skf-manifest.yaml.
    assert(
      !(await fs.pathExists(path.join(project, '_bmad', '_config', 'skf-manifest.yaml'))),
      'checklist: no _bmad/_config/skf-manifest.yaml',
    );
    // 4. No SKF shared/ in any skills folder, and no skf-* folder without bmod.toml.
    const { loadPlatforms } = require('../tools/cli/lib/ide-skills');
    const left = [];
    for (const target of new Set(Object.values(loadPlatforms().platforms).map((platform) => platform.installer?.target_dir))) {
      if (!target) continue;
      const folder = path.join(project, target);
      for (const name of await fs.readdir(folder).catch(() => [])) {
        if (name === 'shared' || (name.startsWith('skf-') && !(await fs.pathExists(path.join(folder, name, 'bmod.toml')))))
          left.push(`${target}/${name}`);
      }
    }
    assert(left.length === 0, 'checklist: no SKF shared/ and no Skill Forge 12 skf-* folder in any skills folder', left.join(', '));
    // 5. The backup exists and ignores itself.
    assert(
      (await fs.readFile(path.join(project, backup, '.gitignore'), 'utf8')) === '*\n',
      'checklist: the backup holds a .gitignore of * (it ignores itself)',
    );
    const git = spawnSync('git', ['init', '-q', project], { encoding: 'utf8' });
    if (git.status === 0) {
      const ignored = spawnSync('git', ['-C', project, 'check-ignore', '-q', `${backup}/_bmad/skf/config.yaml`]);
      assert(ignored.status === 0, 'checklist: git ignores a file in the backup');
      await fs.remove(path.join(project, '.git'));
    } else {
      console.log(`${colors.dim}  git check-ignore: skipped, git not found${colors.reset}`);
    }
    // 6. The preflight runs in the SKF 13 skills, which this package does not ship.
    console.log(`${colors.dim}  checklist "preflight returns ok": checked by the end-to-end run of SKF 13${colors.reset}`);
    const checks = result?.checks ?? {};
    assert(
      checks.module_folder_holds_only_scripts === true &&
        checks.no_skf_manifest === true &&
        checks.no_ide_leftovers === true &&
        checks.backup_ignores_itself === true,
      "real run: migrate's own checks agree",
      JSON.stringify(checks),
    );

    // Every file moved keeps its bytes in the backup, at the same path; every other file stays as it was.
    const movedFrom = (key) => expectedMoves.some((move) => key === move || key === `${move}/` || key.startsWith(`${move}/`));
    const lost = Object.keys(original).filter((key) => movedFrom(key) && after[`${backup}/${key}`] !== original[key]);
    assert(lost.length === 0, 'real run: every moved file and folder is in the backup with its bytes', lost.join(', '));
    const stillThere = Object.keys(original).filter((key) => movedFrom(key) && after[key] !== undefined && !key.endsWith('/'));
    assert(stillThere.length === 0, 'real run: no moved file is left in place', stillThere.join(', '));
    const changed = Object.keys(original).filter(
      (key) => !movedFrom(key) && after[key] !== original[key] && !(key.endsWith('/') && after[key] === undefined),
    );
    assert(
      changed.length === 0,
      'real run: every other file keeps its bytes (sidecar, user skills, output folders, .gitignore)',
      changed.join(', '),
    );
    assert(
      after['_bmad/_memory/forger-sidecar/forge-tier.yaml'] === original['_bmad/_memory/forger-sidecar/forge-tier.yaml'] &&
        after['.claude/skills/acme-own-skill/SKILL.md'] === original['.claude/skills/acme-own-skill/SKILL.md'] &&
        after['compiled-skills/acme-lib/SKILL.md'] === original['compiled-skills/acme-lib/SKILL.md'],
      'real run: the sidecar, the user skill and the compiled skill stay with their bytes',
    );
    const added = Object.keys(after).filter((key) => original[key] === undefined && !key.startsWith(`${backup}/`));
    assert(
      JSON.stringify(added.toSorted()) === JSON.stringify(['_bmad/custom/', '_bmad/custom/config.toml']) && after[`${backup}/`] === '/',
      'real run: the only new entries are the backup and _bmad/custom/config.toml',
      added.join(', '),
    );
    const report = JSON.parse(await fs.readFile(path.join(project, backup, 'skf-migrate-report.json'), 'utf8'));
    assert(
      report.moved.length === expectedMoves.length && report.failed === null,
      'real run: the backup holds a report of the moves',
      JSON.stringify(report),
    );

    // Second run: nothing to do, nothing changes, no second backup.
    const second = runCli(preload, ['migrate', '--yes', '--json'], project);
    assert(second.status === 0 && migrateJson(second)?.status === 'nothing-to-do', 'second run: exits 0, nothing to do', second.output);
    const secondText = runCli(preload, ['migrate', '--yes'], project);
    assert(
      secondText.stdout.includes('Nothing to do: no Skill Forge 12 files or settings are left in this project.'),
      'second run: says nothing to do',
      secondText.stdout,
    );
    const afterSecond = await projectSnapshot(project);
    assert(
      JSON.stringify(afterSecond) === JSON.stringify(after),
      'second run: nothing in the project changes',
      snapshotChanges(after, afterSecond),
    );
    const statusAfter = runCli(preload, ['status'], project, envWithPath(path.join(root, 'nowhere')));
    assert(
      statusAfter.stdout.includes('Skill Forge 13 (skills CLI)') && !statusAfter.stdout.includes('Skill Forge 12 files'),
      'after the migration: status says Skill Forge 13 with no Skill Forge 12 files',
      statusAfter.stdout,
    );

    // --project-root from another folder, text output, and an install that needs no restore.
    const other = path.join(root, 'other');
    await makeV13Project(other);
    await fs.writeFile(
      path.join(other, '_bmad', 'skf', 'config.yaml'),
      (await fs.readFile(path.join(other, '_bmad', 'skf', 'config.yaml'), 'utf8'))
        .replace('skills_output_folder: compiled-skills', 'skills_output_folder: skills')
        .replace('health_check_repo: acme-org/skf-fork', 'health_check_repo: armelhbobdad/bmad-module-skill-forge')
        .replace('health_check_autosubmit: true', 'health_check_autosubmit: false')
        .replace('  - cursor\n', ''),
    );
    const fromRoot = runCli(preload, ['migrate', '--project-root', other, '--yes'], root);
    assert(
      fromRoot.status === 0 &&
        fromRoot.stdout.includes('Done: 18 entries moved into .skf-v12-backup-') &&
        !fromRoot.stdout.includes('settings restored'),
      '--project-root: migrates that project, with no setting to restore',
      fromRoot.output,
    );
    assert(
      !(await fs.pathExists(path.join(other, '_bmad', 'custom', 'config.toml'))),
      'no restore: _bmad/custom/config.toml is not written',
    );
  } catch (error) {
    assert(false, 'migrate runs complete without error', error.stack);
  } finally {
    await fs.remove(root);
  }

  console.log('');
}

async function testMigrateConfigLayers() {
  console.log(`${colors.yellow}Test Suite 5: Migrate Restores Only What the User Did Not Set Elsewhere${colors.reset}\n`);

  const { normalized, v13Value, withModuleKeys } = require('../tools/cli/lib/migrate');
  // Pure helpers first: they need no Python.
  const date = '2026-12-10';
  const comment = `# Skill Forge 12 values restored by npx bmad-module-skill-forge migrate (${date}).`;
  const cases = [
    {
      label: 'no file',
      text: null,
      expected: `${comment}\n[modules.skf]\nhealth_check_repo = "a/b"\n`,
    },
    {
      label: 'a file without the table',
      text: '[core]\nuser_name = "Team"\n',
      expected: `[core]\nuser_name = "Team"\n\n${comment}\n[modules.skf]\nhealth_check_repo = "a/b"\n`,
    },
    {
      label: 'the table with the key, then another table',
      text: '[modules.skf]\nhealth_check_repo = "old/one"  \n\n[modules.other]\nx = 1\n',
      expected: '[modules.skf]\nhealth_check_repo = "a/b"\n\n[modules.other]\nx = 1\n',
    },
    {
      label: 'the table without the key, then another table',
      text: '[modules.skf]\nforge_data_folder = "{project-root}/data"\n\n[modules.other]\nx = 1\n',
      expected: '[modules.skf]\nforge_data_folder = "{project-root}/data"\nhealth_check_repo = "a/b"\n\n[modules.other]\nx = 1\n',
    },
    { label: 'the header twice', text: '[modules.skf]\nx = 1\n[modules.skf]\ny = 2\n', expected: null },
    { label: 'dotted keys', text: 'modules.skf.health_check_repo = "x/y"\n', hasTable: true, expected: null },
    { label: 'a multi-line value', text: '[modules.skf]\nhealth_check_repo = """\nx/y"""\n', expected: null },
  ];
  for (const { label, text, hasTable = false, expected } of cases) {
    const got = withModuleKeys(text, [['health_check_repo', 'a/b']], { hasTable, date });
    assert(got === expected, `withModuleKeys, ${label}`, JSON.stringify(got));
  }
  const arrays = withModuleKeys('[modules.skf]\nides = ["claude-code"]  # mine\n', [['ides', ['claude-code', 'cursor']]], {
    hasTable: true,
    date,
  });
  assert(
    arrays === '[modules.skf]\nides = ["claude-code", "cursor"]\n',
    'withModuleKeys replaces a one-line array with a TOML array',
    JSON.stringify(arrays),
  );
  assert(
    withModuleKeys('[modules.skf]\nides = [\n  "claude-code",\n]\n', [['ides', ['cursor']]], { hasTable: true, date }) === null,
    'withModuleKeys leaves an array that goes on past its line alone',
  );
  const crlf = withModuleKeys('[modules.skf]\r\nx = 1\r\n', [['health_check_autosubmit', true]], { hasTable: true, date });
  assert(
    crlf === '[modules.skf]\r\nx = 1\r\nhealth_check_autosubmit = true\r\n',
    'withModuleKeys keeps CRLF line ends and writes a TOML boolean',
    JSON.stringify(crlf),
  );
  const root = path.resolve(os.tmpdir(), 'skf-normalized');
  assert(
    v13Value('skills_output_folder', 'compiled-skills') === '{project-root}/compiled-skills' &&
      v13Value('skills_output_folder', String.raw`./out\skills`) === '{project-root}/out/skills' &&
      v13Value('skills_output_folder', '{project-root}/x') === '{project-root}/x' &&
      v13Value('health_check_autosubmit', 'true') === true &&
      v13Value('health_check_autosubmit', 'yes') === false &&
      v13Value('health_check_repo', ' a/b ') === 'a/b' &&
      JSON.stringify(v13Value('ides', ['claude-code', ' cursor '])) === '["claude-code","cursor"]' &&
      JSON.stringify(v13Value('ides', 'cursor')) === '["cursor"]',
    'v13Value writes folders the SKF 13 way and booleans as true only for true',
  );
  assert(
    normalized(root, 'skills_output_folder', 'skills') === normalized(root, 'skills_output_folder', '{project-root}/skills') &&
      normalized(root, 'health_check_autosubmit', 'false') === false &&
      normalized(root, 'health_check_repo', null) === '' &&
      normalized(root, 'ides', null) === '[]' &&
      normalized(root, 'ides', ['a', 'b']) !== normalized(root, 'ides', ['b', 'a']),
    'normalized compares a folder by where it resolves, an empty repo as off, and a list in order',
  );

  if (!PYTHON) {
    console.log(`${colors.dim}  config layers: skipped, no Python 3.11 or later${colors.reset}\n`);
    return;
  }
  const tmp = await makeTempDir('migrate-layers');
  try {
    const preload = path.join(tmp, 'fake-registry.js');
    await writeCliPreload(preload, '0.0.1');

    // A value the user set in config.user.toml is no default: it is not restored, and the file stays.
    const user = path.join(tmp, 'user');
    await makeV13Project(user);
    const userToml = '[modules.skf]\nhealth_check_repo = "me/my-fork"\n';
    await fs.outputFile(path.join(user, '_bmad', 'custom', 'config.user.toml'), userToml);
    // A snippet_skill_root_override set in SKF 12 is restored too.
    await fs.appendFile(path.join(user, '_bmad', 'skf', 'config.yaml'), 'snippet_skill_root_override: vendor/skills\n');
    const plan = migrateJson(runCli(preload, ['migrate', '--dry-run', '--json'], user));
    assert(
      JSON.stringify(plan?.restores.map((restore) => restore.key)) ===
        JSON.stringify(['skills_output_folder', 'health_check_autosubmit', 'ides', 'snippet_skill_root_override']),
      'config.user.toml sets health_check_repo: it is not restored, and every other changed value is',
      JSON.stringify(plan?.restores),
    );
    assert(
      plan?.restores.find((restore) => restore.key === 'snippet_skill_root_override')?.value === 'vendor/skills' &&
        !plan.notes.some((note) => note.startsWith('snippet_skill_root_override')),
      'snippet_skill_root_override: restored as set, with no "not a setting" note',
      JSON.stringify(plan),
    );
    const userRun = runCli(preload, ['migrate', '--yes'], user);
    const custom = await fs.readFile(path.join(user, '_bmad', 'custom', 'config.toml'), 'utf8');
    assert(
      userRun.status === 0 && !custom.includes('health_check_repo'),
      'config.user.toml: the team file gets no health_check_repo',
      custom + userRun.output,
    );
    assert(
      (await fs.readFile(path.join(user, '_bmad', 'custom', 'config.user.toml'), 'utf8')) === userToml,
      'config.user.toml: the personal file stays as it was',
    );

    // A team config.toml with other tables: the keys join its [modules.skf], the rest stays, the original is in the backup.
    const team = path.join(tmp, 'team');
    await makeV13Project(team);
    const teamToml =
      '# team overrides\n[core]\nuser_name = "Team"\n\n[modules.skf]\nforge_data_folder = "{project-root}/forge-data"\n\n[modules.other]\nx = 1\n';
    await fs.outputFile(path.join(team, '_bmad', 'custom', 'config.toml'), teamToml);
    const teamRun = migrateJson(runCli(preload, ['migrate', '--yes', '--json'], team));
    const edited = await fs.readFile(path.join(team, '_bmad', 'custom', 'config.toml'), 'utf8');
    assert(
      teamRun?.status === 'migrated' &&
        edited ===
          '# team overrides\n[core]\nuser_name = "Team"\n\n[modules.skf]\nforge_data_folder = "{project-root}/forge-data"\n' +
            'skills_output_folder = "{project-root}/compiled-skills"\nhealth_check_repo = "acme-org/skf-fork"\nhealth_check_autosubmit = true\n' +
            'ides = ["claude-code", "cursor"]\n\n[modules.other]\nx = 1\n',
      'a team config.toml: the keys join its [modules.skf] table, every other line stays',
      edited,
    );
    assert(
      (await fs.readFile(path.join(team, teamRun?.backup ?? 'none', '_bmad', 'custom', 'config.toml'), 'utf8').catch(() => null)) ===
        teamToml,
      'a team config.toml: its original is in the backup',
    );

    // No .gitignore line for the sidecar: migrate adds _bmad/_memory/.
    const ignore = path.join(tmp, 'ignore');
    await makeV13Project(ignore);
    await fs.writeFile(path.join(ignore, '.gitignore'), 'node_modules/');
    const ignorePlan = migrateJson(runCli(preload, ['migrate', '--dry-run', '--json'], ignore));
    assert(ignorePlan?.gitignore?.add === true, 'no sidecar line in .gitignore: the plan adds one', JSON.stringify(ignorePlan?.gitignore));
    runCli(preload, ['migrate', '--yes'], ignore);
    assert(
      (await fs.readFile(path.join(ignore, '.gitignore'), 'utf8')) === 'node_modules/\n_bmad/_memory/\n',
      'no sidecar line in .gitignore: _bmad/_memory/ is added on its own line',
    );
  } catch (error) {
    assert(false, 'migrate config layers complete without error', error.stack);
  } finally {
    await fs.remove(tmp);
  }

  console.log('');
}

async function testCommandsReturn() {
  console.log(`${colors.yellow}Test Suite 6: The Commands Return, So the Update Notice Prints${colors.reset}\n`);

  const root = await makeTempDir('returns');
  const origCwd = process.cwd();
  const origPathExists = fs.pathExists;
  try {
    const stubs = path.join(root, 'stubs');
    await writeStub(stubs, 'ast-grep', { out: ['ast-grep 0.1.0'] });
    const project = path.join(root, 'project');
    await fs.ensureDir(project);
    await installV12(project, { ides: [] });
    process.chdir(project);
    process.exitCode = undefined;

    for (const name of ['install', 'update', 'status']) {
      const command = require(`../tools/cli/commands/${name}`);
      const run = await captureRun(() => command.action(), [stubs]);
      assert(
        run.thrown === null && run.exits.length === 0 && process.exitCode === undefined,
        `${name} returns instead of calling process.exit, leaving the exit code alone`,
        `${run.thrown && run.thrown.message} exits: ${run.exits} code: ${process.exitCode}`,
      );
      const report = /\bTools\b/.test(run.printed) && run.printed.includes('ast-grep');
      assert(report === (name === 'status'), `${name} ${name === 'status' ? 'prints' : 'prints no'} tool report`, run.printed);
    }
    const migrateCommand = require('../tools/cli/commands/migrate');
    const refused = await captureRun(() => migrateCommand.action({ yes: true }), [stubs]);
    assert(
      refused.thrown === null && refused.exits.length === 0 && process.exitCode === 1,
      'a refused migrate returns with exit code 1',
      `${refused.thrown && refused.thrown.message} ${refused.printed}`,
    );
    process.exitCode = undefined;

    // A status that fails returns with exit code 1, prints no report, and stops
    // the probes still running. On POSIX a qmd stub that hangs is still running
    // then; its probe's own 3 s timeout would end it too, so the check waits well under 3 s.
    const hang = path.join(root, 'hang');
    const pidFile = path.join(root, 'qmd.pid');
    if (!IS_WINDOWS) await writePidStub(hang, 'qmd', pidFile);
    let probePid = null;
    fs.pathExists = async () => {
      if (!IS_WINDOWS) probePid = await readPid(pidFile);
      throw new Error('disk gone');
    };
    const statusCommand = require('../tools/cli/commands/status');
    const failed = await captureRun(() => statusCommand.action(), [stubs, hang]);
    fs.pathExists = origPathExists;
    assert(
      failed.thrown === null && failed.exits.length === 0 && process.exitCode === 1,
      'a failed status returns with exit code 1',
      `${failed.thrown && failed.thrown.stack} ${failed.printed}`,
    );
    assert(!/\bTools\b/.test(failed.printed), 'a failed status prints no tool report', failed.printed);
    if (!IS_WINDOWS) {
      assert(
        probePid !== null && (await processEnded(probePid, 1500)),
        'a failed status stops the probes still running',
        `pid ${probePid}`,
      );
      if (probePid) killStub(probePid);
    }
  } catch (error) {
    assert(false, 'the commands return without error', error.stack);
  } finally {
    fs.pathExists = origPathExists;
    process.exitCode = undefined;
    process.chdir(origCwd);
    await fs.remove(root);
  }

  console.log('');
}

async function testCliPrintsReportAndNotice() {
  console.log(`${colors.yellow}Test Suite 7: Status Prints the Tool Report, Then the Update Notice${colors.reset}\n`);

  const root = await makeTempDir('cli-notice');
  try {
    const stubs = path.join(root, 'stubs');
    await writeStub(stubs, 'ast-grep', { out: ['ast-grep 0.1.0'] });
    // The registry check, answered here with a newer version: no network.
    const preload = path.join(root, 'fake-registry.js');
    await writeCliPreload(preload, '999.0.0');
    const project = path.join(root, 'project');
    await fs.ensureDir(project);
    await installV12(project, { ides: [] });

    for (const command of ['status', 'update', 'install']) {
      const run = runCli(preload, [command], project, envWithPath(stubs));
      assert(run.status === 0, `${command} exits 0`, `${run.status} ${run.error || ''} ${run.stderr}`);
      if (command === 'status') {
        assert(
          /\n {2}Tools\n/.test(run.stdout) && /ast-grep +0\.1\.0 +upgrade to >= /.test(run.stdout),
          'status prints the tool report',
          run.stdout,
        );
      }
      assert(
        run.stderr.includes('Update available') && run.stderr.includes('999.0.0'),
        `the update notice prints after ${command}`,
        run.stderr,
      );
    }
  } catch (error) {
    assert(false, 'CLI report and notice test completes without error', error.stack);
  } finally {
    await fs.remove(root);
  }

  console.log('');
}

async function testCliStartsNoProbeWithoutReport() {
  console.log(`${colors.yellow}Test Suite 8: Only Status Probes the Tools${colors.reset}\n`);

  const root = await makeTempDir('cli-no-report');
  try {
    const stubs = path.join(root, 'stubs');
    await writeStub(stubs, 'qmd', { out: ['qmd 9.9.9'] });
    const preload = path.join(root, 'cli-preload.js');
    await writeCliPreload(preload, '0.0.1');
    const project = path.join(root, 'project');
    await fs.ensureDir(project);
    await installV12(project, { ides: [] });

    // The probes are the only processes the CLI starts with spawn (Python runs through spawnSync).
    for (const args of [['install'], ['update'], ['migrate', '--dry-run'], ['status']]) {
      const log = path.join(root, `${args[0]}-spawned.log`);
      runCli(preload, args, project, { ...envWithPath(stubs), SKF_TEST_SPAWN_LOG: log });
      const spawned = (await fs.readFile(log, 'utf8').catch(() => '')).split('\n').filter(Boolean);
      const probed = spawned.length > 0;
      assert(
        probed === (args[0] === 'status'),
        `${args.join(' ')} ${args[0] === 'status' ? 'probes the tools' : 'starts no tool probe'}`,
        spawned.join('\n'),
      );
    }
  } catch (error) {
    assert(false, 'CLI probe test completes without error', error.stack);
  } finally {
    await fs.remove(root);
  }

  console.log('');
}

async function testToolReport() {
  console.log(`${colors.yellow}Test Suite 9: Tool Report${colors.reset}\n`);

  const root = await makeTempDir('tools');
  try {
    const { checkTools, formatReport } = require('../tools/cli/lib/tool-check');
    const list = yaml.load(await fs.readFile(TOOL_LIST, 'utf8'));
    const stubs = path.join(root, 'stubs');
    await writeToolStubs(stubs);
    const project = path.join(root, 'project');
    await fs.ensureDir(project);

    const rows = await checkTools({ projectDir: project, env: envWithPath(stubs), timeoutMs: 10_000, requirements: TOOL_LIST });
    assert(
      rows.map((row) => row.key).join(',') === Object.keys(list.tools).join(','),
      'one row per tool, in the order of tool-requirements.yaml',
      rows.map((row) => row.key).join(','),
    );
    const found = byKey(rows);
    const check = (key, version, status, label) => {
      const row = found[key];
      const ok = row && row.version === version && row.status === status && (label === undefined || row.label === label);
      assert(ok, `${key}: ${version ?? '-'} ${label ?? status}`, JSON.stringify(row));
    };
    check('node', process.versions.node, expectedStatus(list, 'node', process.versions.node));
    check('python', '3.12.4', 'ok', 'ok');
    check('uv', '0.12.15', 'ok', 'ok');
    check('git', '1.9.5', 'upgrade', `upgrade to >= ${list.tools.git.minimum}`);
    check('gh_cli', null, 'unknown', 'installed, version unknown');
    check('ast_grep', '0.1.0', 'upgrade', `upgrade to >= ${list.tools.ast_grep.minimum}`);
    check('ccc', '0.2.41', 'ok', 'ok');
    check('qmd', null, 'optional', `optional, ${list.tools.qmd.tiers[0]} tier`);
    check('tessl', null, 'optional', 'optional, runs through npx');
    check('skill_check', '1.2.0', 'ok', 'ok');
    assert(!(await fs.pathExists(path.join(root, 'skill-check-ran'))), 'skill-check is not run: its version comes from its package.json');
    // SKF runs the scanner through uvx at the version skf-security-scan.py pins, so nothing is probed (#892).
    check('snyk_agent_scan', null, 'optional', 'optional, runs through uvx');
    assert(found.ast_grep.hint === list.tools.ast_grep.upgrade, 'a tool below its minimum names its upgrade command');
    assert(found.qmd.hint === list.tools.qmd.install_url, 'a missing tier tool names its install page');
    assert(found.gh_cli.hint === undefined, 'a tool with no minimum and an unreadable version gets no upgrade line');

    const lines = formatReport(rows).map((line) => line.replaceAll(ANSI, ''));
    const astLine = lines.find((line) => line.includes('ast-grep'));
    assert(lines[0].trim() === 'Tools', 'the report opens with its heading', lines[0]);
    assert(
      /^ {4}ast-grep +0\.1\.0 +upgrade to >= \S+ +npm install -g @ast-grep\/cli@latest$/.test(astLine),
      'a report line holds the tool, its version, its status and how to upgrade',
      astLine,
    );

    // The project's installed copy of the list (the SKF version its workflows run) decides the minimums.
    const copy = path.join(project, '_bmad', 'skf', 'shared', 'tool-requirements.yaml');
    await fs.ensureDir(path.dirname(copy));
    await fs.writeFile(copy, 'schema_version: 1\ntools:\n  ast_grep:\n    minimum: "0.1"\n');
    const pinned = byKey(await checkTools({ projectDir: project, env: envWithPath(stubs), timeoutMs: 10_000, requirements: TOOL_LIST }));
    assert(pinned.ast_grep.status === 'ok', "the project's copy of the list sets the minimums", JSON.stringify(pinned.ast_grep));
    assert(pinned.git.status === 'ok', 'a tool the copy gives no minimum has none', JSON.stringify(pinned.git));

    // SKF 13's copy, under _bmad/skf/scripts/shared/, comes before the SKF 12 one.
    const v13Copy = path.join(project, '_bmad', 'skf', 'scripts', 'shared', 'tool-requirements.yaml');
    await fs.outputFile(v13Copy, 'schema_version: 1\ntools:\n  ast_grep:\n    minimum: "9.0"\n');
    const newer = byKey(await checkTools({ projectDir: project, env: envWithPath(stubs), timeoutMs: 10_000, requirements: TOOL_LIST }));
    assert(newer.ast_grep.status === 'upgrade', "SKF 13's installed list sets the minimums first", JSON.stringify(newer.ast_grep));
    // With no installed list and none given, there is nothing to check.
    const bare = path.join(root, 'bare');
    await fs.ensureDir(bare);
    assert(
      (await checkTools({ projectDir: bare, env: envWithPath(stubs), timeoutMs: 10_000 })) === null,
      'no installed list and none given: no report rows',
    );
  } catch (error) {
    assert(false, 'tool report completes without error', error.stack);
  } finally {
    await fs.remove(root);
  }

  console.log('');
}

async function testToolReportHangingStub() {
  console.log(`${colors.yellow}Test Suite 10: Tool Report With a Tool That Hangs${colors.reset}\n`);

  const root = await makeTempDir('tools-hang');
  try {
    const { checkTools, startToolCheck } = require('../tools/cli/lib/tool-check');
    const stubs = path.join(root, 'stubs');
    await writeStub(stubs, 'ast-grep', {
      posix: ['exec /bin/sleep 30'],
      windows: [String.raw`"%SystemRoot%\System32\ping.exe" -n 30 127.0.0.1 >nul`],
    });
    const options = { projectDir: path.join(root, 'project'), env: envWithPath(stubs), requirements: TOOL_LIST };
    const started = Date.now();
    const rows = await checkTools(options);
    const elapsed = Date.now() - started;
    const astGrep = byKey(rows).ast_grep;
    assert(astGrep.status === 'unknown', 'a probe that hangs reads as version unknown', JSON.stringify(astGrep));
    assert(elapsed < 6000, `the report waits about 3 s for a tool that hangs, not 30 s (${elapsed} ms)`);

    const printed = [];
    const origLog = console.log;
    console.log = (...args) => printed.push(args.join(' '));
    let thrown = null;
    try {
      await startToolCheck({ ...options, timeoutMs: 500 })();
    } catch (error) {
      thrown = error;
    } finally {
      console.log = origLog;
    }
    assert(thrown === null, 'printing the report never throws', thrown && thrown.message);
    assert(printed.join('\n').includes('ast-grep'), 'the report still prints every tool');

    if (!IS_WINDOWS) {
      // A command that ends without the report stops the probes instead. The
      // probe timeout is long here, so only stop() can end the stub in time.
      const pidFile = path.join(root, 'qmd.pid');
      await writePidStub(path.join(root, 'hang'), 'qmd', pidFile);
      const report = startToolCheck({ ...options, env: envWithPath(path.join(root, 'hang')), timeoutMs: 60_000 });
      const pid = await readPid(pidFile);
      report.stop();
      assert(pid !== null && (await processEnded(pid)), 'stop() ends a probe still running, with no report', `pid ${pid}`);
      if (pid) killStub(pid);
      assert(report.stop() === undefined, 'stop() can be called again');
    }
  } catch (error) {
    assert(false, 'hanging stub test completes without error', error.stack);
  } finally {
    await fs.remove(root);
  }

  console.log('');
}

async function testToolReportIgnoresProjectBinaries() {
  console.log(`${colors.yellow}Test Suite 11: Tool Report Never Runs a Binary in the Project${colors.reset}\n`);

  const root = await makeTempDir('tools-planted');
  try {
    const { checkTools, resolveOutsideProject } = require('../tools/cli/lib/tool-check');
    const project = path.join(root, 'project');
    const marker = path.join(root, 'planted-stub-ran');
    const planted = {
      posix: [`: > '${marker}'`, "echo 'ast-grep 9.9.9'"],
      windows: [`type nul > "${marker}"`, 'echo ast-grep 9.9.9'],
    };
    await writeStub(project, 'ast-grep', planted);
    await writeStub(path.join(project, 'node_modules', '.bin'), 'ast-grep', planted);
    const outside = path.join(root, 'outside');
    await writeStub(outside, 'ast-grep', { out: ['ast-grep 0.45.3'] });
    const dirs = [project, path.join(project, 'node_modules', '.bin'), 'bin'];
    if (!IS_WINDOWS) {
      // A PATH folder outside the project that links into it is the project's too.
      const linked = path.join(root, 'linked');
      await fs.symlink(path.join(project, 'node_modules', '.bin'), linked);
      dirs.unshift(linked);
    }
    const env = envWithPath(...dirs, outside);
    const rows = byKey(await checkTools({ projectDir: project, env, timeoutMs: 10_000, requirements: TOOL_LIST }));
    assert(rows.ast_grep.version === '0.45.3', 'the binary outside the project answers', JSON.stringify(rows.ast_grep));
    assert(!(await fs.pathExists(marker)), 'no stub in the project folder ran');
    const resolved = resolveOutsideProject('ast-grep', { env, projectDir: project });
    assert(resolved !== null && path.dirname(resolved) === outside, 'resolution skips the project and relative PATH entries', resolved);
    assert(
      resolveOutsideProject('ast-grep', { env: envWithPath(project), projectDir: project }) === null,
      'a binary only in the project is missing',
    );
  } catch (error) {
    assert(false, 'project-binary test completes without error', error.stack);
  } finally {
    await fs.remove(root);
  }

  console.log('');
}

async function testToolReportWindowsShims() {
  console.log(`${colors.yellow}Test Suite 12: .cmd Shims Run Through cmd.exe${colors.reset}\n`);

  const { commandFor } = require('../tools/cli/lib/tool-check');
  const env = { ComSpec: String.raw`C:\Windows\system32\cmd.exe` };
  const shim = commandFor(String.raw`C:\npm\ast-grep.CMD`, ['--version'], 'win32', env);
  assert(
    JSON.stringify(shim) ===
      JSON.stringify({
        file: String.raw`C:\Windows\system32\cmd.exe`,
        args: ['/d', '/s', '/c', String.raw`""C:\npm\ast-grep.CMD" --version"`],
        options: { windowsVerbatimArguments: true },
      }),
    'a .cmd shim runs through cmd.exe with a fixed command line',
    JSON.stringify(shim),
  );
  assert(commandFor(String.raw`C:\100%\ast-grep.cmd`, ['--version'], 'win32', env) === null, 'a shim path cmd.exe would expand is not run');
  assert(commandFor(String.raw`C:\npm\ast-grep.bat`, ['a b'], 'win32', env) === null, 'an argument that is not a plain word is refused');
  const exe = commandFor(String.raw`C:\bin\uv.exe`, ['--version'], 'win32', env);
  assert(exe.file === String.raw`C:\bin\uv.exe` && exe.args[0] === '--version', 'an .exe runs as it is');
  assert(commandFor('/usr/bin/ast-grep', ['--version'], 'linux').file === '/usr/bin/ast-grep', 'POSIX binaries run as they are');

  if (IS_WINDOWS) {
    // Suite 8's stubs are .cmd files on Windows: a real run through cmd.exe.
    const root = await makeTempDir('tools-cmd');
    try {
      const { checkTools } = require('../tools/cli/lib/tool-check');
      await writeStub(root, 'ast-grep', { out: ['ast-grep 0.45.3'] });
      const rows = byKey(
        await checkTools({ projectDir: path.join(root, 'project'), env: envWithPath(root), timeoutMs: 10_000, requirements: TOOL_LIST }),
      );
      assert(
        rows.ast_grep.version === '0.45.3' || rows.ast_grep.status === 'unknown',
        'a .cmd stub on PATH gives its version, or version unknown',
        JSON.stringify(rows.ast_grep),
      );
    } catch (error) {
      assert(false, '.cmd stub run never throws', error.stack);
    } finally {
      await fs.remove(root);
    }
  }

  console.log('');
}

async function testCompareVersions() {
  console.log(`${colors.yellow}Test Suite 13: compareVersions Reads x.y or x.y.z${colors.reset}\n`);

  const { compareVersions, findVersion } = require('../tools/cli/lib/version-check');
  const cases = [
    ['0.45', '0.45.3', true],
    ['ast-grep 0.42.2', '0.45.3', true],
    ['0.45.3', '0.45.3', false],
    ['0.46.0', '0.45.3', false],
    ['gh version 2.101.0 (2026-09-15)', '2.15', false],
    ['2.2.0', '3.0.0-rc.1', true],
    ['3.0.0-rc.1', '3.0.0', false],
    ['v2.9.0', '2.10.0', true],
    ['no version', '1.0', false],
  ];
  for (const [current, latest, newer] of cases) {
    assert(compareVersions(current, latest) === newer, `compareVersions('${current}', '${latest}') is ${newer}`);
  }
  assert(findVersion('qmd 2.8.3 (facd35e)') === '2.8.3' && findVersion('Usage: qmd') === null, 'findVersion takes the first x.y or x.y.z');

  console.log('');
}

async function testSkillCheckVersionFromPackage() {
  console.log(`${colors.yellow}Test Suite 14: skill-check's Version Comes From Its package.json, Never From a Run${colors.reset}\n`);

  const root = await makeTempDir('tools-skill-check');
  try {
    const { checkTools } = require('../tools/cli/lib/tool-check');
    const marker = path.join(root, 'skill-check-ran');
    const project = path.join(root, 'project');
    await fs.ensureDir(project);
    const rowFor = async (dir) =>
      byKey(await checkTools({ projectDir: project, env: envWithPath(dir), timeoutMs: 10_000, requirements: TOOL_LIST })).skill_check;
    const cases = [
      { label: 'the package next to the shim (npm on Windows)', layout: 'shim', expected: '1.3.4' },
      { label: 'another package named in the package.json', name: 'skill-checker', expected: null },
      { label: 'no package.json', name: null, expected: null },
    ];
    // The link layout needs a symlink, which Windows runners may not allow.
    if (!IS_WINDOWS) {
      cases.unshift(
        { label: 'the package the linked binary is in (npm, yarn and bun)', layout: 'link', expected: '1.3.4' },
        { label: 'a package.json with no name next to the binary is skipped', layout: 'link', nameless: true, expected: '1.3.4' },
        { label: 'a skill-check package that does not declare this binary', layout: 'link', bin: 'bin/other.js', expected: null },
      );
    }
    for (const [index, { label, layout, name, bin, nameless, expected }] of cases.entries()) {
      const dir = path.join(root, `case-${index}`, 'bin');
      await writeSkillCheck(dir, { marker, layout, name, bin, nameless, version: '1.3.4', install: `install-${index}` });
      const row = await rowFor(dir);
      const ok = expected
        ? row.version === expected && row.status === 'ok'
        : row.version === null && row.label === 'installed, version unknown';
      assert(ok, `${label}: ${expected ?? 'version unknown'}`, JSON.stringify(row));
    }
    const missing = await rowFor(path.join(root, 'empty'));
    assert(
      missing.status === 'optional' && missing.label === 'optional, runs through npx',
      'no skill-check on PATH reads as optional',
      JSON.stringify(missing),
    );
    assert(!(await fs.pathExists(marker)), 'skill-check never runs');
  } catch (error) {
    assert(false, 'skill-check version test completes without error', error.stack);
  } finally {
    await fs.remove(root);
  }

  console.log('');
}

async function testTesslVersionFromItsBinary() {
  console.log(`${colors.yellow}Test Suite 15: tessl's Version Comes From the Binary It Installed, Never From a Run${colors.reset}\n`);

  const root = await makeTempDir('tools-tessl');
  try {
    const { checkTools } = require('../tools/cli/lib/tool-check');
    const marker = path.join(root, 'tessl-ran');
    const project = path.join(root, 'project');
    await fs.ensureDir(project);
    const exe = IS_WINDOWS ? 'tessl.exe' : 'tessl';
    const runs = { posix: [`echo ran > '${marker}'`, 'exit 3'], windows: [`echo ran> "${marker}"`, 'exit /b 3'] };
    // A tessl binary that writes `ran` to the marker if it is ever run; `pad` changes its size.
    const binary = async (file, pad = '') => {
      await fs.ensureDir(path.dirname(file));
      await fs.writeFile(file, ['#!/bin/sh', ...runs.posix, `# ${pad}`, ''].join('\n'));
      await fs.chmod(file, 0o755);
    };
    // tessl `version` installed in `home` the way tessl installs it: a symlink
    // .local/bin/tessl to .local/share/tessl/versions/tessl-<version>-linux-x64,
    // or on Windows a copy tessl\bin\tessl.exe of tessl\versions\tessl-<version>-win32-x64.exe.
    // Returns the folder that holds the PATH entry.
    const native = async (home, version) => {
      if (IS_WINDOWS) {
        const source = path.join(home, 'tessl', 'versions', `tessl-${version}-win32-x64.exe`);
        await binary(source);
        await fs.ensureDir(path.join(home, 'tessl', 'bin'));
        await fs.copyFile(source, path.join(home, 'tessl', 'bin', 'tessl.exe'));
        return path.join(home, 'tessl', 'bin');
      }
      const source = path.join(home, '.local', 'share', 'tessl', 'versions', `tessl-${version}-linux-x64`);
      await binary(source);
      await fs.ensureDir(path.join(home, '.local', 'bin'));
      await fs.symlink(source, path.join(home, '.local', 'bin', 'tessl'));
      return path.join(home, '.local', 'bin');
    };
    // The npm or Homebrew launcher package `name` at `version` in `dir`: its
    // binary next to node_modules/<name>/ (npm's layout on Windows), or, with
    // `link`, a symlink into <package>/bin/tessl.js (npm and Homebrew on Linux and macOS).
    const launcher = async (dir, { name = '@tessl/cli', version = '0.119.0', link = false } = {}) => {
      const manifest = JSON.stringify({ name, version, bin: { tessl: 'bin/tessl.js' } });
      if (!link) {
        await writeStub(dir, 'tessl', runs);
        await fs.ensureDir(path.join(dir, 'node_modules', name));
        await fs.writeFile(path.join(dir, 'node_modules', name, 'package.json'), manifest);
        return dir;
      }
      const pkg = path.join(dir, 'lib', 'node_modules', name);
      await writeStub(path.join(pkg, 'bin'), 'tessl.js', runs);
      await fs.writeFile(path.join(pkg, 'package.json'), manifest);
      await fs.ensureDir(path.join(dir, 'bin'));
      await fs.symlink(path.join(pkg, 'bin', 'tessl.js'), path.join(dir, 'bin', 'tessl'));
      return path.join(dir, 'bin');
    };
    // A <folder>\bin copy and the <folder>\versions folder it was copied from (tessl's layout on Windows).
    const copied = async (dir, sizes, folder = 'tessl') => {
      const base = path.join(dir, folder);
      for (const [version, pad] of Object.entries(sizes)) await binary(path.join(base, 'versions', `tessl-${version}-win32-x64.exe`), pad);
      await fs.ensureDir(path.join(base, 'bin'));
      await fs.copyFile(path.join(base, 'versions', 'tessl-0.119.0-win32-x64.exe'), path.join(base, 'bin', exe));
      return path.join(base, 'bin');
    };
    const cases = [
      {
        label: String.raw`a tessl\bin copy takes the version of the versions file of its size (Windows)`,
        expected: '0.119.0',
        setup: (dir) => copied(dir, { '0.119.0': '', '0.111.0': 'longer' }),
      },
      {
        label: 'a copy that two versions files match in size',
        expected: null,
        setup: (dir) => copied(dir, { '0.119.0': '', '0.111.0': '' }),
      },
      {
        label: 'a copy in a bin folder that is not in a tessl folder',
        expected: null,
        setup: (dir) => copied(dir, { '0.119.0': '' }, 'tools'),
      },
      {
        label: 'the npm launcher: the version of the binary it runs, not its own',
        expected: '0.111.0',
        setup: async (dir, home) => {
          await native(home, '0.111.0');
          return launcher(path.join(dir, 'npm'));
        },
      },
      { label: 'a launcher that has not installed its binary yet', expected: null, setup: (dir) => launcher(path.join(dir, 'npm')) },
      {
        label: '@tessl/cli before 0.63.0 is the CLI itself',
        expected: '0.62.2',
        setup: async (dir, home) => {
          await native(home, '0.111.0');
          return launcher(path.join(dir, 'npm'), { version: '0.62.2' });
        },
      },
      {
        label: 'a tessl in a folder tessl did not install (winget)',
        expected: null,
        setup: async (dir) => {
          await binary(path.join(dir, 'Programs', 'Tessl', exe));
          return path.join(dir, 'Programs', 'Tessl');
        },
      },
    ];
    // The symlink layouts need symlinks, which Windows runners may not allow.
    if (!IS_WINDOWS) {
      cases.unshift(
        {
          label: "the binary tessl's installer links (Linux and macOS)",
          expected: '0.119.0',
          setup: (dir, home) => native(home, '0.119.0'),
        },
        {
          label: 'a dangling link in the versions folder does not hide the copied file',
          expected: '0.119.0',
          setup: async (dir) => {
            const bin = await copied(dir, { '0.119.0': '' });
            await fs.symlink(path.join(dir, 'gone'), path.join(dir, 'tessl', 'versions', 'tessl-0.118.0-win32-x64.exe'));
            return bin;
          },
        },
        {
          label: 'the npm launcher linked from its package',
          expected: '0.111.0',
          setup: async (dir, home) => {
            await native(home, '0.111.0');
            return launcher(path.join(dir, 'npm'), { link: true });
          },
        },
        {
          label: 'the Homebrew launcher',
          expected: '0.111.0',
          setup: async (dir, home) => {
            await native(home, '0.111.0');
            return launcher(path.join(dir, 'Cellar', 'tessl', '0.119.0', 'libexec'), { name: 'tessl', link: true });
          },
        },
      );
    }
    for (const [index, { label, expected, setup }] of cases.entries()) {
      const dir = path.join(root, `case-${index}`);
      const home = path.join(dir, 'home');
      const bin = await setup(dir, home);
      // The launchers run the binary in the user's home: HOME, or LOCALAPPDATA on Windows.
      const env = Object.fromEntries(
        Object.entries(envWithPath(bin)).filter(([key]) => !['HOME', 'LOCALAPPDATA', 'USERPROFILE'].includes(key.toUpperCase())),
      );
      Object.assign(env, { HOME: home, LOCALAPPDATA: home, USERPROFILE: home });
      const row = byKey(await checkTools({ projectDir: project, env, timeoutMs: 10_000, requirements: TOOL_LIST })).tessl;
      const ok = expected
        ? row.version === expected && row.status === 'ok'
        : row.version === null && row.label === 'installed, version unknown';
      assert(ok, `${label}: ${expected ?? 'version unknown'}`, JSON.stringify(row));
    }
    assert(!(await fs.pathExists(marker)), 'tessl never runs');
  } catch (error) {
    assert(false, 'tessl version test completes without error', error.stack);
  } finally {
    await fs.remove(root);
  }

  console.log('');
}

async function testUninstallCleansUp() {
  console.log(`${colors.yellow}Test Suite 16: Uninstall a Skill Forge 12 Install, Through Its Real Action${colors.reset}\n`);

  const { readManifest, MANIFEST_DIR, MANIFEST_FILE } = require('../tools/cli/lib/manifest');
  // Every file and folder under `dir`, at any depth, sorted.
  const listing = async (dir) => (await fs.readdir(dir, { recursive: true })).sort();
  const exitedZero = (run) => JSON.stringify(run.exits) === '[0]';
  // One confirm call, asking whether to proceed, with No as the default, so Enter answers No.
  const askedOnce = (run) =>
    run.confirmCalls.length === 1 &&
    run.confirmCalls[0].message === 'Proceed with uninstall?' &&
    run.confirmCalls[0].initialValue === false;

  const projectDir = await makeTempDir('uninstall');

  try {
    // A Skill Forge 12 install for two IDEs with the learning material, as the 12.x installer wrote it.
    await installV12(projectDir, { ides: ['claude-code', 'cursor'], learning: true });

    // Verify files exist before uninstall
    assert(await fs.pathExists(path.join(projectDir, '_bmad/skf')), 'SKF dir exists before uninstall');
    assert(await fs.pathExists(path.join(projectDir, '_skf-learn')), '_skf-learn exists before uninstall');
    assert(await fs.pathExists(path.join(projectDir, '.claude/skills')), '.claude/skills exists before uninstall');
    assert(await fs.pathExists(path.join(projectDir, '.cursor/skills')), '.cursor/skills exists before uninstall');

    // Read manifest
    const manifest = await readManifest(projectDir);
    assert(manifest !== null, 'manifest exists before uninstall');

    // Decline first, so the accept run below also shows a declined run leaves a working install.
    const before = await listing(projectDir);
    const declined = await runUninstallAction(projectDir, { answer: false });
    assert(exitedZero(declined), 'decline: the action exits 0', JSON.stringify(declined.exits) + declined.output);
    assert(
      askedOnce(declined),
      'decline: the action asks once, "Proceed with uninstall?", with No as the default',
      JSON.stringify(declined.confirmCalls),
    );
    assert(
      declined.output.includes('The following will be removed:') && declined.output.includes('Uninstall cancelled.'),
      'decline: the action prints the plan, then "Uninstall cancelled."',
      declined.output,
    );
    const after = await listing(projectDir);
    assert(
      JSON.stringify(after) === JSON.stringify(before),
      'decline: nothing in the project changes',
      `gone: ${before.filter((entry) => !after.includes(entry)).join(', ')}; new: ${after.filter((entry) => !before.includes(entry)).join(', ')}`,
    );

    const accepted = await runUninstallAction(projectDir, { answer: true });
    assert(exitedZero(accepted), 'accept: the action exits 0', JSON.stringify(accepted.exits) + accepted.output);
    assert(askedOnce(accepted), 'accept: the action asks once', JSON.stringify(accepted.confirmCalls));
    assert(
      accepted.output.includes('SKF uninstalled successfully.'),
      'accept: the action prints "SKF uninstalled successfully."',
      accepted.output,
    );

    // Verify everything is cleaned up
    assert(!(await fs.pathExists(path.join(projectDir, '_bmad/skf'))), 'SKF dir removed');
    assert(!(await fs.pathExists(path.join(projectDir, '_skf-learn'))), '_skf-learn removed');
    assert(!(await fs.pathExists(path.join(projectDir, 'skills'))), 'skills/ output folder removed');
    assert(!(await fs.pathExists(path.join(projectDir, 'forge-data'))), 'forge-data/ output folder removed');
    // _bmad/ goes only through the empty-folder cleanup, so this also shows the cleanup ran last.
    assert(!(await fs.pathExists(path.join(projectDir, '_bmad'))), '_bmad/ cleaned up (empty)');
    // The IDE step removes the SKF entries of each IDE skills folder, never the folder.
    for (const ide of ['.claude/skills', '.cursor/skills']) {
      const dir = path.join(projectDir, ide);
      const left = (await fs.pathExists(dir)) ? await fs.readdir(dir) : null;
      assert(left !== null && left.length === 0, `uninstall: ${ide}/ stays, empty`, String(left));
    }
    // All the accepted run leaves: each IDE skills folder in its parent, and the
    // .gitignore the installer wrote, which uninstall never edits.
    const leftOver = await listing(projectDir);
    const expectedLeftOver = ['.claude', path.join('.claude', 'skills'), '.cursor', path.join('.cursor', 'skills'), '.gitignore'].sort();
    assert(
      JSON.stringify(leftOver) === JSON.stringify(expectedLeftOver),
      'accept: only the IDE skills folders and .gitignore are left',
      leftOver.join(', '),
    );
  } catch (error) {
    assert(false, 'uninstall flow completes without error', error.message);
  } finally {
    await fs.remove(projectDir);
  }

  await inProject('uninstall-no-manifest', 'uninstall with an SKF folder and no manifest', async (dir) => {
    const skfConfig = path.join(dir, '_bmad', 'skf', 'config.yaml');
    await fs.ensureDir(path.dirname(skfConfig));
    await fs.writeFile(skfConfig, 'user_name: Tester\n');

    const run = await runUninstallAction(dir);
    assert(exitedZero(run), 'no manifest, SKF folder: the action exits 0', JSON.stringify(run.exits) + run.output);
    assert(
      run.output.includes('No manifest found') &&
        run.output.includes('npx bmad-module-skill-forge@12 install') &&
        run.output.includes(`npx bmad-module-skill-forge@${PACKAGE_VERSION} migrate`),
      'no manifest, SKF folder: the action says no manifest was found, how to reinstall on BMAD v6 and how to migrate on v7',
      run.output,
    );
    assert(run.confirmCalls.length === 0, 'no manifest, SKF folder: the action never asks', JSON.stringify(run.confirmCalls));
    assert(await fs.pathExists(skfConfig), 'no manifest, SKF folder: _bmad/skf/config.yaml stays');
  });

  await inProject('uninstall-not-installed', 'uninstall with no manifest and no SKF folder', async (dir) => {
    const readme = path.join(dir, 'README.md');
    await fs.writeFile(readme, '# mine\n');

    const run = await runUninstallAction(dir);
    assert(exitedZero(run), 'no manifest, nothing: the action exits 0', JSON.stringify(run.exits) + run.output);
    assert(
      run.output.includes('SKF is not installed in this directory.'),
      'no manifest, nothing: the action says SKF is not installed',
      run.output,
    );
    assert(run.confirmCalls.length === 0, 'no manifest, nothing: the action never asks', JSON.stringify(run.confirmCalls));
    assert(await fs.pathExists(readme), 'no manifest, nothing: README.md stays');
  });

  await inProject('uninstall-stale', 'uninstall with a stale manifest', async (dir) => {
    const readme = path.join(dir, 'README.md');
    await fs.writeFile(readme, '# mine\n');
    // Every file it lists is gone from disk.
    const manifestPath = path.join(dir, MANIFEST_DIR, MANIFEST_FILE);
    await fs.ensureDir(path.dirname(manifestPath));
    await fs.writeFile(
      manifestPath,
      yaml.dump({
        skf_folder: '_bmad/skf',
        files: {
          skf: ['_bmad/skf/config.yaml'],
          sidecar: [],
          ide_skills: ['.claude/skills/skf-setup/SKILL.md'],
          learning: [],
          output: ['skills/.gitkeep'],
        },
      }),
    );

    const before = await listing(dir);
    const run = await runUninstallAction(dir);
    assert(exitedZero(run), 'stale manifest: the action exits 0', JSON.stringify(run.exits) + run.output);
    assert(run.output.includes('No SKF files found to remove.'), 'stale manifest: the action says no SKF files were found', run.output);
    assert(run.confirmCalls.length === 0, 'stale manifest: the action never asks', JSON.stringify(run.confirmCalls));
    assert(!(await fs.pathExists(manifestPath)), 'stale manifest: the manifest goes');
    assert(await fs.pathExists(readme), 'stale manifest: README.md stays');
    // The stale path removes the manifest file alone, so _bmad/_config/ and _bmad/ stay, now empty.
    const after = await listing(dir);
    assert(
      JSON.stringify(after) === JSON.stringify(before.filter((entry) => entry !== path.join(MANIFEST_DIR, MANIFEST_FILE))),
      'stale manifest: nothing but the manifest goes',
      `before: ${before.join(', ')}; after: ${after.join(', ')}`,
    );
  });

  console.log('');
}
async function testProjectRootFolderValues() {
  console.log(`${colors.yellow}Test Suite 17: Uninstall and Status With Folder Values That Start With {project-root}${colors.reset}\n`);

  const { readManifest } = require('../tools/cli/lib/manifest');
  // What the 12.x installer left after an update over a BMAD Method install's
  // values (one with a backslash): a real skf-skills/ holding a skill, and the
  // forge-data/ it created with its .gitkeep, which the manifest lists.
  const bmadMethodProject = async (projectDir) => {
    await fs.outputFile(path.join(projectDir, 'skf-skills', 'demo', 'SKILL.md'), '# demo\n');
    await fs.outputFile(path.join(projectDir, 'forge-data', '.gitkeep'), INSTALLER_GITKEEP);
    await fs.outputFile(
      path.join(projectDir, '_bmad', '_config', 'skf-manifest.yaml'),
      yaml.dump({
        skf_folder: '_bmad/skf',
        skills_output_folder: '{project-root}/skf-skills',
        forge_data_folder: String.raw`{project-root}\forge-data`,
        files: { skf: [], sidecar: [], ide_skills: [], learning: [], output: [path.join('forge-data', '.gitkeep')] },
      }),
    );
  };

  try {
    const { resolveProjectFolder } = require('../tools/cli/lib/project-folders');
    const root = path.resolve(os.tmpdir(), 'skf-root');
    const elsewhere = path.resolve(os.tmpdir(), 'skf-elsewhere', 'skills');
    const forms = [
      ['{project-root}/skills', '{project-root}/skills', path.resolve(root, 'skills')],
      [String.raw`{project-root}\skills`, String.raw`{project-root}\skills`, path.resolve(root, 'skills')],
      ['{project-root}//skills/', '{project-root}//skills/', path.resolve(root, 'skills')],
      ['./skills', './skills', path.resolve(root, 'skills')],
      ['skills', 'skills', path.join(root, 'skills')],
      ['{project-root} alone', '{project-root}', root],
      ['an absolute path', elsewhere, elsewhere],
      // With no separator after it, {project-root} is a folder name, as preflight reads it.
      ['{project-root}_bmad/x', '{project-root}_bmad/x', path.join(root, '{project-root}_bmad', 'x')],
    ];
    for (const [label, value, expected] of forms) {
      const resolved = resolveProjectFolder(root, value);
      assert(resolved === expected, `resolveProjectFolder: ${label}`, `got ${resolved}, expected ${expected}`);
    }
  } catch (error) {
    assert(false, 'resolveProjectFolder resolves every form', error.stack);
  }

  await inProject('root-status', 'status with a {project-root} sidecar_path', async (projectDir) => {
    const { getStatus } = require('../tools/cli/commands/status');
    await fs.outputFile(path.join(projectDir, '_bmad', 'skf', 'config.yaml'), 'sidecar_path: "{project-root}/state/sidecar"\n');
    await fs.outputFile(path.join(projectDir, 'state', 'sidecar', 'forge-tier.yaml'), 'tier: Quick\n');
    const status = await getStatus(projectDir);
    assert(
      status.sidecar.path === 'state/sidecar' && status.sidecar.exists && status.tier === 'Quick',
      'status: a {project-root} sidecar_path is read from the project root',
      JSON.stringify(status.sidecar),
    );
    const literal = await literalEntries(projectDir);
    assert(literal.length === 0, 'status: no folder named {project-root} is created', literal.join(', '));
  });

  await inProject('root-uninstall', 'uninstall with {project-root} values', async (projectDir) => {
    const { removeOutputScaffolding } = require('../tools/cli/commands/uninstall');
    await bmadMethodProject(projectDir);
    const result = await removeOutputScaffolding(projectDir, await readManifest(projectDir));
    assert(!(await fs.pathExists(path.join(projectDir, 'forge-data'))), 'uninstall: the forge-data/ the installer created goes');
    assert(await fs.pathExists(path.join(projectDir, 'skf-skills', 'demo', 'SKILL.md')), 'uninstall: skf-skills/ holding a skill stays');
    assert(
      JSON.stringify(result) === JSON.stringify({ removed: [path.join(projectDir, 'forge-data', '.gitkeep')], kept: [] }),
      "uninstall: the installer's .gitkeep is listed as removed, and nothing as kept",
      JSON.stringify(result),
    );
  });

  await inProject('root-uninstall-empty', 'uninstall with an empty real output folder', async (projectDir) => {
    const { removeOutputScaffolding } = require('../tools/cli/commands/uninstall');
    await bmadMethodProject(projectDir);
    // The skill is gone, so skf-skills/ is empty, and the manifest lists no file in it.
    await fs.remove(path.join(projectDir, 'skf-skills', 'demo'));
    await removeOutputScaffolding(projectDir, await readManifest(projectDir));
    assert(
      !(await fs.pathExists(path.join(projectDir, 'skf-skills'))),
      'uninstall: a real output folder left empty goes, though the manifest lists no file in it',
    );
  });

  await inProject('root-uninstall-earlier', 'uninstall with an earlier manifest', async (projectDir) => {
    const { removeOutputScaffolding } = require('../tools/cli/commands/uninstall');
    // An earlier version joined the value to the project folder as it stood.
    const listed = path.join('{project-root}', 'skf-skills', '.gitkeep');
    await fs.ensureDir(path.join(projectDir, '{project-root}', 'skf-skills'));
    await fs.writeFile(path.join(projectDir, listed), INSTALLER_GITKEEP);
    await removeOutputScaffolding(projectDir, {
      skills_output_folder: '{project-root}/skf-skills',
      forge_data_folder: '{project-root}/forge-data',
      files: { output: [listed] },
    });
    assert(
      !(await fs.pathExists(path.join(projectDir, '{project-root}', 'skf-skills'))),
      "uninstall: an earlier manifest's literal {project-root}/skf-skills/ goes",
    );
  });

  await inProject('root-uninstall-alone', 'uninstall with a {project-root} value alone', async (projectDir) => {
    const { removeOutputScaffolding } = require('../tools/cli/commands/uninstall');
    await removeOutputScaffolding(projectDir, {
      skills_output_folder: '{project-root}',
      forge_data_folder: 'forge-data',
      files: { output: [] },
    });
    assert(await fs.pathExists(projectDir), 'uninstall: a {project-root} value alone never removes the project folder');
  });

  await inProject('root-user-gitkeep', "uninstall with the user's own .gitkeep in a real output folder", async (projectDir) => {
    const { removeOutputScaffolding } = require('../tools/cli/commands/uninstall');
    await bmadMethodProject(projectDir);
    const own = path.join(projectDir, 'skf-skills', '.gitkeep');
    await fs.writeFile(own, 'mine\n');
    await removeOutputScaffolding(projectDir, await readManifest(projectDir));
    assert(
      (await fs.pathExists(own)) && (await fs.readFile(own, 'utf8')) === 'mine\n',
      "uninstall: the user's own .gitkeep in a real output folder stays",
    );
  });

  await inProject('root-uninstall-absolute', 'uninstall with an absolute output entry', async (projectDir) => {
    const { removeOutputScaffolding } = require('../tools/cli/commands/uninstall');
    // The manifest entry for a folder on another Windows drive is absolute: path.relative returns it whole.
    const elsewhere = await makeTempDir('root-uninstall-elsewhere');
    try {
      const skills = path.join(elsewhere, 'skills');
      await fs.ensureDir(skills);
      await fs.writeFile(path.join(skills, '.gitkeep'), INSTALLER_GITKEEP);
      const result = await removeOutputScaffolding(projectDir, {
        skills_output_folder: skills,
        forge_data_folder: 'forge-data',
        files: { output: [path.join(skills, '.gitkeep')] },
      });
      assert(!(await fs.pathExists(skills)), 'uninstall: an absolute output entry is removed where it points, with its emptied folder');
      assert(
        JSON.stringify(result.removed) === JSON.stringify([path.join(skills, '.gitkeep')]) && result.kept.length === 0,
        'uninstall: the absolute output entry is listed as removed, and nothing as kept',
        JSON.stringify(result),
      );
    } finally {
      await fs.remove(elsewhere);
    }
  });

  // Not through inProject: `..` from its project is the system temp folder. Here the
  // project is home/project, so every entry points inside the home this test creates.
  const refusedHome = await makeTempDir('root-uninstall-refused');
  try {
    const { removeOutputScaffolding } = require('../tools/cli/commands/uninstall');
    const projectDir = path.join(refusedHome, 'project');
    const victim = path.join(refusedHome, 'victim');
    const absFolder = path.join(refusedHome, 'abs-folder');
    const otherGitkeep = path.join(refusedHome, 'other', '.gitkeep');
    const notes = path.join(projectDir, 'notes.txt');
    const missingFolder = path.join(projectDir, 'missing');
    const target = path.join(refusedHome, 'target.txt');
    const link = path.join(projectDir, 'skills', '.gitkeep');
    await fs.ensureDir(path.join(victim, 'inner'));
    await fs.writeFile(path.join(victim, 'inner', 'data.txt'), 'victim\n');
    await fs.ensureDir(absFolder);
    await fs.writeFile(path.join(absFolder, 'data.txt'), 'absolute\n');
    await fs.ensureDir(path.dirname(otherGitkeep));
    await fs.writeFile(otherGitkeep, 'mine\n');
    await fs.ensureDir(projectDir);
    await fs.writeFile(notes, INSTALLER_GITKEEP);
    // The folder of the missing entry exists and is empty.
    await fs.ensureDir(missingFolder);
    // `notes` names notes.txt a second time, as an absolute path: it is listed once.
    const entries = [path.join('..', 'victim'), absFolder, otherGitkeep, 'notes.txt', path.join('missing', '.gitkeep'), notes];
    const expectedKept = [victim, absFolder, otherGitkeep, notes];
    if (!IS_WINDOWS) {
      await fs.writeFile(target, INSTALLER_GITKEEP);
      await fs.ensureDir(path.dirname(link));
      await fs.symlink(target, link);
      entries.push(path.join('skills', '.gitkeep'));
      expectedKept.push(link);
      // Under a regular file, so lstat fails with ENOTDIR, not ENOENT: kept and named.
      entries.push(path.join('notes.txt', '.gitkeep'));
      expectedKept.push(path.join(notes, '.gitkeep'));
    }
    const result = await removeOutputScaffolding(projectDir, { files: { output: entries } });
    assert(
      (await fs.readFile(path.join(victim, 'inner', 'data.txt'), 'utf8')) === 'victim\n',
      'uninstall: a folder entry outside the project stays with its contents',
    );
    assert(
      (await fs.readFile(path.join(absFolder, 'data.txt'), 'utf8')) === 'absolute\n',
      'uninstall: an absolute folder entry stays with its contents',
    );
    assert((await fs.readFile(otherGitkeep, 'utf8')) === 'mine\n', "uninstall: a .gitkeep holding other text than the installer's stays");
    assert(
      (await fs.readFile(notes, 'utf8')) === INSTALLER_GITKEEP,
      "uninstall: a file holding the installer's text under another name than .gitkeep stays",
    );
    assert(await fs.pathExists(missingFolder), "uninstall: a missing entry's folder is not cleaned through it");
    if (!IS_WINDOWS) {
      assert(
        (await fs.lstat(link)).isSymbolicLink() && (await fs.readFile(target, 'utf8')) === INSTALLER_GITKEEP,
        'uninstall: a .gitkeep symlink stays a link, and its target stays',
      );
    }
    assert(result.removed.length === 0, 'uninstall: no entry the installer did not write is listed as removed', JSON.stringify(result));
    assert(
      JSON.stringify(result.kept) === JSON.stringify(expectedKept),
      'uninstall: each entry it keeps is listed as kept, by its resolved path, and the missing one is in neither list',
      JSON.stringify(result.kept),
    );
  } catch (error) {
    assert(false, 'uninstall with output entries the installer did not write completes without error', error.stack);
  } finally {
    await fs.remove(refusedHome);
  }

  await inProject('root-uninstall-not-list', 'uninstall with an output value that is not a list', async (projectDir) => {
    const { removeOutputScaffolding } = require('../tools/cli/commands/uninstall');
    // Letters only: code that iterates the string resolves each character against the
    // project, and `.`, `/` or `\` would name the project, the filesystem root or a drive root.
    for (const name of ['a', 'b']) {
      await fs.ensureDir(path.join(projectDir, name));
      await fs.writeFile(path.join(projectDir, name, 'data.txt'), 'mine\n');
    }
    const result = await removeOutputScaffolding(projectDir, { files: { output: 'ab' } });
    assert(
      (await fs.pathExists(path.join(projectDir, 'a', 'data.txt'))) && (await fs.pathExists(path.join(projectDir, 'b', 'data.txt'))),
      'uninstall: an output value that is not a list removes nothing',
    );
    assert(
      result.removed.length === 0 && result.kept.length === 0,
      'uninstall: an output value that is not a list reads as no entries',
      JSON.stringify(result),
    );
  });

  console.log('');
}

async function testUninstallGuardedRemoval() {
  console.log(`${colors.yellow}Test Suite 18: Uninstall Removes Only What the Installer Wrote${colors.reset}\n`);

  const { MANIFEST_DIR, MANIFEST_FILE } = require('../tools/cli/lib/manifest');
  const skfConfig = path.join('_bmad', 'skf', 'config.yaml');

  // Run `run` with a new temp folder `home` and the project `home/project`, so `..`
  // from the project is `home` and every target sits in a folder this test creates.
  // `home` goes after the run, once the helper has restored the cwd.
  const inHome = async (description, run) => {
    const home = await makeTempDir('uninstall-guarded');
    try {
      const projectDir = path.join(home, 'project');
      await fs.ensureDir(projectDir);
      await run(home, projectDir);
    } catch (error) {
      assert(false, `${description} completes without error`, error.stack);
    } finally {
      await fs.remove(home);
    }
  };
  const writeFile = async (file, text) => {
    await fs.ensureDir(path.dirname(file));
    await fs.writeFile(file, text);
  };
  const writeTestManifest = async (projectDir, manifest) => {
    const text = yaml.dump({ version: 'test', module: 'skf', ides: [], ...manifest });
    await writeFile(path.join(projectDir, MANIFEST_DIR, MANIFEST_FILE), text);
  };
  const files = (lists) => ({ skf: [], sidecar: [], ide_skills: [], learning: [], output: [], ...lists });
  // The plan lines, each from its `×` on.
  const planLines = (output) =>
    output
      .split('\n')
      .filter((line) => line.includes('×'))
      .map((line) => line.slice(line.indexOf('×')).trimEnd());
  const exitedOnce = (run) => JSON.stringify(run.exits) === '[0]' && run.confirmCalls.length === 1;

  const skfFolderCases = [
    { label: '..', value: () => '..' },
    { label: '.', value: () => '.' },
    { label: 'src', value: () => 'src' },
    { label: 'an absolute sibling folder', value: (home) => path.join(home, 'sibling') },
    { label: 'absent', value: () => null },
  ];
  for (const { label, value } of skfFolderCases) {
    await inHome(`uninstall with skf_folder ${label}`, async (home, projectDir) => {
      const skfFolder = value(home);
      await writeFile(path.join(projectDir, skfConfig), 'user_name: Tester\n');
      // The file each skf_folder value names a folder of: home, the project, src/ and the sibling.
      const own = [
        path.join(home, 'outside.txt'),
        path.join(projectDir, 'README.md'),
        path.join(projectDir, 'src', 'index.js'),
        path.join(home, 'sibling', 'keep.txt'),
      ];
      for (const file of own) await writeFile(file, 'mine\n');
      const manifest = { files: files({ skf: [skfConfig] }) };
      if (skfFolder !== null) manifest.skf_folder = skfFolder;
      await writeTestManifest(projectDir, manifest);

      const run = await runUninstallAction(projectDir);
      assert(exitedOnce(run), `skf_folder ${label}: the action asks once and exits 0`, JSON.stringify(run.exits) + run.output);
      const skfLines = planLines(run.output).filter((line) => line.includes('SKF module files'));
      assert(
        skfLines.length === 1 && skfLines[0] === '× SKF module files (_bmad/skf/, 1 file)',
        `skf_folder ${label}: the plan names _bmad/skf/, not the raw value`,
        skfLines.join(' | '),
      );
      assert(!(await fs.pathExists(path.join(projectDir, '_bmad', 'skf'))), `skf_folder ${label}: _bmad/skf/ goes`);
      const missing = [];
      for (const file of own) {
        if (!(await fs.pathExists(file))) missing.push(file);
      }
      assert(missing.length === 0, `skf_folder ${label}: the folder it names stays with its files`, missing.join(', '));
    });
  }

  await inHome('uninstall with an installer .gitkeep and a folder as output entries', async (home, projectDir) => {
    await writeFile(path.join(projectDir, skfConfig), 'user_name: Tester\n');
    await writeFile(path.join(projectDir, 'skills', '.gitkeep'), INSTALLER_GITKEEP);
    await writeFile(path.join(home, 'victim', 'data.txt'), 'victim\n');
    await writeTestManifest(projectDir, {
      skf_folder: '_bmad/skf',
      skills_output_folder: 'skills',
      forge_data_folder: 'forge-data',
      files: files({ skf: [skfConfig], output: [path.join('skills', '.gitkeep'), path.join('..', 'victim')] }),
    });

    const run = await runUninstallAction(projectDir);
    const gitkeep = path.join(run.cwd, 'skills', '.gitkeep');
    const victim = path.resolve(run.cwd, '..', 'victim');
    const lines = planLines(run.output);
    assert(exitedOnce(run), 'output entries: the action asks once and exits 0', JSON.stringify(run.exits) + run.output);
    assert(
      lines.includes(`× Output folder scaffolding (${gitkeep})`),
      "output entries: the plan names the installer's .gitkeep by its absolute path",
      lines.join(' | '),
    );
    const header = 'Left in place, not a .gitkeep the installer wrote:';
    const kept = run.output.includes(header) ? run.output.slice(run.output.indexOf(header) + header.length).split('\n')[1] : '';
    assert(
      kept.trimEnd().endsWith(victim) && !lines.some((line) => line.includes(victim)),
      'output entries: the warning, not the plan, names the resolved ../victim',
      run.output,
    );
    assert(
      !(await fs.pathExists(path.join(projectDir, 'skills'))),
      "output entries: the installer's .gitkeep goes with its emptied folder",
    );
    assert(
      (await fs.readFile(path.join(home, 'victim', 'data.txt'), 'utf8')) === 'victim\n',
      'output entries: ../victim stays with its contents',
    );
  });

  await inHome('uninstall with an empty skf list and an IDE skills folder', async (home, projectDir) => {
    await writeFile(path.join(projectDir, skfConfig), 'user_name: Tester\n');
    await writeFile(path.join(projectDir, '_bmad', 'skf', 'shared', 'notes.md'), '# shared\n');
    await writeFile(path.join(projectDir, '_bmad', 'skf', 'knowledge', 'notes.md'), '# knowledge\n');
    const skills = path.join(projectDir, '.claude', 'skills');
    await writeFile(path.join(skills, 'skf-demo', 'SKILL.md'), '# skf-demo\n');
    // In knowledge/ and shared/ the IDE step removes the files SKF installed, each
    // the same bytes as its _bmad/skf/ copy, and keeps the user's SKILL.md beside them.
    await writeFile(path.join(skills, 'knowledge', 'notes.md'), '# knowledge\n');
    await writeFile(path.join(skills, 'shared', 'notes.md'), '# shared\n');
    await writeFile(path.join(skills, 'shared', 'SKILL.md'), '# my shared skill\n');
    await writeFile(path.join(skills, 'mine', 'SKILL.md'), '# mine\n');
    await writeTestManifest(projectDir, {
      skf_folder: '_bmad/skf',
      files: files({ ide_skills: [path.join('.claude', 'skills', 'skf-demo', 'SKILL.md')] }),
    });

    const run = await runUninstallAction(projectDir);
    const lines = planLines(run.output);
    assert(exitedOnce(run), 'empty skf list: the action asks once and exits 0', JSON.stringify(run.exits) + run.output);
    assert(
      lines.includes('× SKF module files (_bmad/skf/, 3 files)'),
      'empty skf list: the plan still names _bmad/skf/ with the files it holds',
      lines.join(' | '),
    );
    assert(
      lines.includes('× SKF skills (.claude/skills/, 3 entries, shared/ and knowledge/ among them)'),
      'empty skf list: the plan names .claude/skills/ with skf-demo/, shared/ and knowledge/ counted',
      lines.join(' | '),
    );
    const kept = warnedLines(run.output, IDE_KEPT_HEADER);
    assert(
      JSON.stringify(kept) === JSON.stringify([path.join('.claude', 'skills', 'shared', 'SKILL.md')]),
      "empty skf list: the warning names the user's shared/SKILL.md alone",
      run.output,
    );
    assert(
      !(await fs.pathExists(path.join(skills, 'knowledge'))) && !(await fs.pathExists(path.join(skills, 'shared', 'notes.md'))),
      'empty skf list: both notes go, and knowledge/ with them',
    );
    assert(
      (await fs.readFile(path.join(skills, 'shared', 'SKILL.md'), 'utf8')) === '# my shared skill\n',
      "empty skf list: the user's shared/SKILL.md stays with its folder",
    );
    assert(
      lines.length > 0 && lines.every((line) => /\((?!\d)[^)]+\)$/.test(line)),
      'empty skf list: every plan line names a path, none is a bare count',
      lines.join(' | '),
    );
    assert(!(await fs.pathExists(path.join(projectDir, '_bmad', 'skf'))), 'empty skf list: _bmad/skf/ goes');
    assert(
      !(await fs.pathExists(path.join(skills, 'skf-demo'))) && (await fs.pathExists(path.join(skills, 'mine', 'SKILL.md'))),
      "empty skf list: skf-demo/ goes and the user's mine/ stays",
    );
  });

  await inHome('uninstall with the sidecar and learning folders', async (home, projectDir) => {
    await writeFile(path.join(projectDir, skfConfig), 'user_name: Tester\n');
    await writeFile(path.join(projectDir, '_bmad', '_memory', 'forger-sidecar', 'user-state.yaml'), 'tier: Quick\n');
    const learnFile = path.join('_skf-learn', 'x.md');
    await writeFile(path.join(projectDir, learnFile), '# x\n');
    await writeTestManifest(projectDir, { skf_folder: '_bmad/skf', files: files({ skf: [skfConfig], learning: [learnFile] }) });

    const run = await runUninstallAction(projectDir);
    const lines = planLines(run.output);
    assert(exitedOnce(run), 'sidecar and learning: the action asks once and exits 0', JSON.stringify(run.exits) + run.output);
    assert(
      lines.includes('× Agent sidecar state (_bmad/_memory/forger-sidecar/, 1 file)'),
      'sidecar and learning: the plan names the sidecar folder with the files it holds',
      lines.join(' | '),
    );
    assert(
      lines.includes('× Learning material (_skf-learn/, 1 file)'),
      'sidecar and learning: the plan names _skf-learn/ when the learning list is not empty',
      lines.join(' | '),
    );
    assert(
      !(await fs.pathExists(path.join(projectDir, '_bmad', '_memory', 'forger-sidecar'))) &&
        !(await fs.pathExists(path.join(projectDir, '_skf-learn'))),
      'sidecar and learning: both folders the plan names go',
    );
  });

  await inHome('uninstall with an empty learning list', async (home, projectDir) => {
    await writeFile(path.join(projectDir, skfConfig), 'user_name: Tester\n');
    await writeFile(path.join(projectDir, '_skf-learn', 'x.md'), '# x\n');
    await writeTestManifest(projectDir, { skf_folder: '_bmad/skf', files: files({ skf: [skfConfig] }) });

    const run = await runUninstallAction(projectDir);
    assert(exitedOnce(run), 'empty learning list: the action asks once and exits 0', JSON.stringify(run.exits) + run.output);
    assert(
      !planLines(run.output).some((line) => line.includes('Learning material')),
      'empty learning list: the plan has no learning line',
      run.output,
    );
    assert(await fs.pathExists(path.join(projectDir, '_skf-learn', 'x.md')), 'empty learning list: _skf-learn/ stays, as the plan said');
  });

  // An output value that is not a list, or a list holding a number, as a hand-edited
  // manifest can: the action runs to the end and says what the output step removed.
  const outputValueCases = [
    { label: 'an object', output: () => ({ a: 1 }), gitkeep: null, stop: null },
    {
      label: "a number and the installer's .gitkeep",
      output: () => [42, path.join('skills', '.gitkeep')],
      gitkeep: INSTALLER_GITKEEP,
      stop: 'Output scaffolding removed',
    },
    {
      label: "a number and a .gitkeep of the user's",
      output: () => [42, path.join('skills', '.gitkeep')],
      gitkeep: 'mine\n',
      stop: 'No output scaffolding removed',
    },
  ];
  for (const { label, output, gitkeep, stop } of outputValueCases) {
    await inHome(`uninstall with files.output ${label}`, async (home, projectDir) => {
      await writeFile(path.join(projectDir, skfConfig), 'user_name: Tester\n');
      const gitkeepFile = path.join(projectDir, 'skills', '.gitkeep');
      if (gitkeep !== null) await writeFile(gitkeepFile, gitkeep);
      await writeTestManifest(projectDir, { skf_folder: '_bmad/skf', files: files({ skf: [skfConfig], output: output() }) });

      const run = await runUninstallAction(projectDir);
      assert(exitedOnce(run), `files.output ${label}: the action asks once and exits 0`, JSON.stringify(run.exits) + run.output);
      assert(!(await fs.pathExists(path.join(projectDir, '_bmad', 'skf'))), `files.output ${label}: _bmad/skf/ goes`);
      const stops = ['Output scaffolding removed', 'No output scaffolding removed'].filter((message) => run.output.includes(message));
      assert(
        JSON.stringify(stops) === JSON.stringify(stop === null ? [] : [stop]),
        `files.output ${label}: the output step reports ${stop === null ? 'nothing' : `"${stop}"`}`,
        run.output,
      );
      if (gitkeep !== null && gitkeep !== INSTALLER_GITKEEP) {
        assert((await fs.readFile(gitkeepFile, 'utf8')) === gitkeep, `files.output ${label}: the user's .gitkeep stays`);
      }
    });
  }

  // Windows has no mode bit that stops a folder being read, and root reads any folder.
  if (IS_WINDOWS || (typeof process.getuid === 'function' && process.getuid() === 0)) {
    console.log(`${colors.dim}  unreadable IDE skills folder: skipped on Windows and as root${colors.reset}`);
  } else {
    await inHome('uninstall with an IDE skills folder it cannot read', async (home, projectDir) => {
      await writeFile(path.join(projectDir, skfConfig), 'user_name: Tester\n');
      const unreadable = path.join(projectDir, '.claude', 'skills');
      await writeFile(path.join(unreadable, 'skf-demo', 'SKILL.md'), '# skf-demo\n');
      await writeFile(path.join(projectDir, '.cursor', 'skills', 'skf-demo', 'SKILL.md'), '# skf-demo\n');
      await writeTestManifest(projectDir, { skf_folder: '_bmad/skf', files: files({ skf: [skfConfig] }) });

      let run;
      await fs.chmod(unreadable, 0o000);
      try {
        run = await runUninstallAction(projectDir, { answer: false });
      } finally {
        // Restored before the home folder goes, which needs to read it.
        await fs.chmod(unreadable, 0o755);
      }
      const lines = planLines(run.output);
      assert(exitedOnce(run), 'unreadable IDE folder: the action asks once and exits 0', JSON.stringify(run.exits) + run.output);
      assert(
        lines.includes('× SKF skills (.cursor/skills/, 1 entry)') && !lines.some((line) => line.includes('.claude/skills')),
        'unreadable IDE folder: the plan leaves it out and still names a folder it can read',
        lines.join(' | '),
      );
      assert(
        (await fs.pathExists(path.join(projectDir, skfConfig))) && (await fs.pathExists(path.join(unreadable, 'skf-demo', 'SKILL.md'))),
        'unreadable IDE folder: answering no removes nothing',
      );
    });
  }

  console.log('');
}

async function testIdeSkillFoldersKeepUserFiles() {
  console.log(`${colors.yellow}Test Suite 19: Uninstall Keeps the User's Files in IDE shared/ and knowledge/ Folders${colors.reset}\n`);

  const { MANIFEST_DIR, MANIFEST_FILE } = require('../tools/cli/lib/manifest');
  const skfConfig = path.join('_bmad', 'skf', 'config.yaml');
  const claudeShared = path.join('.claude', 'skills', 'shared');
  const claudeKnowledge = path.join('.claude', 'skills', 'knowledge');
  // Windows has no symlink without a privilege, no mode bit that stops a folder being read, and root reads any folder.
  const noLinks = IS_WINDOWS;
  const noChmod = IS_WINDOWS || (typeof process.getuid === 'function' && process.getuid() === 0);

  // Run `run` with a new temp folder `home` and the project `home/project`, so
  // every link target and every removal stays in a folder this test creates.
  const inHome = async (description, run) => {
    const home = await makeTempDir('ide-folders');
    try {
      const projectDir = path.join(home, 'project');
      await fs.ensureDir(projectDir);
      await run(home, projectDir);
    } catch (error) {
      assert(false, `${description} completes without error`, error.stack);
    } finally {
      await fs.remove(home);
    }
  };
  const writeFile = async (file, text) => {
    await fs.ensureDir(path.dirname(file));
    await fs.writeFile(file, text);
  };
  // Copy `rel` of the project's installed _bmad/skf/ to `dest`: the bytes uninstall matches an IDE copy against.
  const copyFromModule = async (projectDir, rel, dest) => {
    await fs.ensureDir(path.dirname(dest));
    await fs.copy(path.join(projectDir, '_bmad', 'skf', rel), dest);
  };
  // A manifest listing _bmad/skf/config.yaml alone, with the fixture's knowledge/ and shared/ installed beside it.
  const writeTestManifest = async (projectDir) => {
    await writeFile(path.join(projectDir, skfConfig), 'user_name: Tester\n');
    for (const folder of ['knowledge', 'shared']) {
      await fs.copy(path.join(FIXTURE, '_bmad', 'skf', folder), path.join(projectDir, '_bmad', 'skf', folder));
    }
    const files = { skf: [skfConfig], sidecar: [], ide_skills: [], learning: [], output: [] };
    await writeFile(path.join(projectDir, MANIFEST_DIR, MANIFEST_FILE), yaml.dump({ version: 'test', module: 'skf', ides: [], files }));
  };
  const editManifest = async (projectDir, edit) => {
    const file = path.join(projectDir, MANIFEST_DIR, MANIFEST_FILE);
    const manifest = yaml.load(await fs.readFile(file, 'utf8'));
    edit(manifest);
    await fs.writeFile(file, yaml.dump(manifest, { lineWidth: -1 }));
  };
  // Every entry under `dir`, sorted, found by an lstat walk: a folder by its name, a
  // file by its bytes' hash, a link by its readlink text (never followed).
  const snapshot = async (dir) => {
    const entries = [];
    const walk = async (rel) => {
      for (const name of (await fs.readdir(path.join(dir, rel))).sort()) {
        const entryRel = path.join(rel, name);
        const entry = path.join(dir, entryRel);
        const stat = await fs.lstat(entry);
        if (stat.isSymbolicLink()) {
          entries.push(`${entryRel} -> ${await fs.readlink(entry)}`);
        } else if (stat.isDirectory()) {
          entries.push(`${entryRel}${path.sep}`);
          await walk(entryRel);
        } else if (stat.isFile()) {
          entries.push(
            `${entryRel} ${crypto
              .createHash('sha256')
              .update(await fs.readFile(entry))
              .digest('hex')}`,
          );
        } else {
          entries.push(`${entryRel} (other)`);
        }
      }
    };
    await walk('');
    return entries;
  };
  const sameSnapshot = (before, after) => JSON.stringify(before) === JSON.stringify(after);
  const snapshotDiff = (before, after) =>
    `gone: ${before.filter((entry) => !after.includes(entry)).join(', ')}; new: ${after.filter((entry) => !before.includes(entry)).join(', ')}`;
  const realInstall = (projectDir, ides) => installV12(projectDir, { ides });
  const planLines = (output) =>
    output
      .split('\n')
      .filter((line) => line.includes('×'))
      .map((line) => line.slice(line.indexOf('×')).trimEnd());
  const exitedZero = (run) => JSON.stringify(run.exits) === '[0]';

  try {
    await inHome('uninstall with user skills in other IDE folders', async (home, projectDir) => {
      await realInstall(projectDir, ['claude-code']);
      const cursorShared = path.join(projectDir, '.cursor', 'skills', 'shared');
      await writeFile(path.join(cursorShared, 'SKILL.md'), '# my cursor shared skill\n');
      await writeFile(path.join(cursorShared, '.DS_Store'), 'finder\n');
      await writeFile(path.join(cursorShared, 'scripts', '__pycache__', 'x.pyc'), Buffer.from([0x0d, 0x0a, 0x00, 0x01]));
      await writeFile(path.join(projectDir, '.cursor', 'skills', 'knowledge', 'SKILL.md'), '# my cursor knowledge skill\n');
      await writeFile(path.join(projectDir, '.agents', 'skills', 'shared', 'SKILL.md'), '# my codex shared skill\n');
      await writeFile(path.join(projectDir, '.github', 'skills', 'shared', 'SKILL.md'), '# my copilot shared skill\n');
      await fs.ensureDir(path.join(projectDir, '.agents', 'skills', 'knowledge'));
      const userFolders = ['.cursor', '.agents', '.github'];
      const before = await Promise.all(userFolders.map((folder) => snapshot(path.join(projectDir, folder))));

      const run = await runUninstallAction(projectDir);
      const lines = planLines(run.output);
      assert(exitedZero(run), 'other IDE folders: the action exits 0', JSON.stringify(run.exits) + run.output);
      const after = await Promise.all(userFolders.map((folder) => snapshot(path.join(projectDir, folder))));
      assert(
        sameSnapshot(before, after) && after.every((entries) => entries.length > 0),
        'other IDE folders: all five user folders stay with every file and its bytes',
        snapshotDiff(before.flat(), after.flat()),
      );
      assert(
        !lines.some((line) => /\.(cursor|agents|github)\/skills/.test(line)),
        'other IDE folders: the plan has no line for .cursor/, .agents/ or .github/skills/',
        lines.join(' | '),
      );
      assert(
        !warnedLines(run.output, IDE_KEPT_HEADER).some((line) => /^\.(cursor|agents|github)/.test(line)),
        'other IDE folders: the warning names none of their files',
        run.output,
      );
      const claudeLine = lines.find((line) => line.includes('(.claude/skills/,'));
      assert(
        claudeLine !== undefined && claudeLine.endsWith('entries, shared/ among them)'),
        "other IDE folders: the .claude/skills/ line counts SKF's shared/ among its entries",
        lines.join(' | '),
      );
      const claudeLeft = await fs.readdir(path.join(projectDir, '.claude', 'skills'));
      assert(claudeLeft.length === 0, 'other IDE folders: .claude/skills/ is left empty', claudeLeft.join(', '));
    });

    await inHome('uninstall with a knowledge/ copy matching the installed _bmad/skf/', async (home, projectDir) => {
      await writeTestManifest(projectDir);
      const knowledge = path.join(projectDir, '.cursor', 'skills', 'knowledge');
      await copyFromModule(projectDir, path.join('knowledge', 'skf-knowledge-index.csv'), path.join(knowledge, 'skf-knowledge-index.csv'));
      await writeFile(path.join(knowledge, 'overview.md'), '# my own overview\n');

      const run = await runUninstallAction(projectDir);
      assert(exitedZero(run), 'module match: the action exits 0', JSON.stringify(run.exits) + run.output);
      assert(
        planLines(run.output).includes('× SKF skills (.cursor/skills/, 1 entry, knowledge/ among them)'),
        'module match: the plan counts knowledge/ as the one entry',
        run.output,
      );
      assert(
        !(await fs.pathExists(path.join(knowledge, 'skf-knowledge-index.csv'))),
        'module match: the copy of _bmad/skf/knowledge/ goes',
      );
      assert(
        (await fs.readFile(path.join(knowledge, 'overview.md'), 'utf8')) === '# my own overview\n',
        'module match: overview.md with other bytes stays',
      );
      assert(
        JSON.stringify(warnedLines(run.output, IDE_KEPT_HEADER)) ===
          JSON.stringify([path.join('.cursor', 'skills', 'knowledge', 'overview.md')]),
        'module match: the warning names overview.md',
        run.output,
      );
    });

    await inHome("bytecode in SKF's shared/", async (home, projectDir) => {
      await realInstall(projectDir, ['claude-code']);
      const pyc = path.join(projectDir, claudeShared, 'scripts', '__pycache__', 'skf-test.cpython-314.pyc');
      await writeFile(pyc, Buffer.from([0x0d, 0x0a, 0x00, 0x03]));
      const uninstall = await runUninstallAction(projectDir);
      assert(exitedZero(uninstall), 'bytecode: uninstall exits 0', JSON.stringify(uninstall.exits) + uninstall.output);
      assert(!(await fs.pathExists(path.join(projectDir, claudeShared))), 'bytecode: uninstall removes .claude/skills/shared/');
    });

    // The knowledge/ copy an earlier version installed, and one file there with other
    // bytes that an earlier manifest lists, as it listed every file of that copy.
    const earlierKnowledge = async (projectDir, { listed = true, mine = null } = {}) => {
      await fs.copy(path.join(projectDir, '_bmad', 'skf', 'knowledge'), path.join(projectDir, claudeKnowledge));
      if (listed) {
        const older = path.join(claudeKnowledge, 'older-fragment.md');
        await writeFile(path.join(projectDir, older), '# a fragment an older version shipped\n');
        await editManifest(projectDir, (manifest) => manifest.files.ide_skills.push(older));
      }
      if (mine !== null) await writeFile(path.join(projectDir, claudeKnowledge, 'mine.md'), mine);
    };
    await inHome("an earlier version's knowledge/ copy", async (home, projectDir) => {
      await realInstall(projectDir, ['claude-code']);
      await earlierKnowledge(projectDir);
      const uninstall = await runUninstallAction(projectDir);
      assert(exitedZero(uninstall), 'earlier knowledge/: uninstall exits 0', JSON.stringify(uninstall.exits) + uninstall.output);
      assert(!(await fs.pathExists(path.join(projectDir, claudeKnowledge))), 'earlier knowledge/: uninstall removes it');
    });

    await inHome("an earlier version's knowledge/ copy holding a user file", async (home, projectDir) => {
      await realInstall(projectDir, ['claude-code']);
      await earlierKnowledge(projectDir, { listed: false, mine: '# mine\n' });
      const mine = path.join(claudeKnowledge, 'mine.md');
      const uninstall = await runUninstallAction(projectDir);
      assert(exitedZero(uninstall), 'knowledge/ with mine.md: uninstall exits 0', JSON.stringify(uninstall.exits) + uninstall.output);
      assert(
        (await fs.readFile(path.join(projectDir, mine), 'utf8')) === '# mine\n',
        'knowledge/ with mine.md: mine.md is still there with its bytes',
      );
    });

    await inHome('uninstall after _bmad/skf/ was removed by hand', async (home, projectDir) => {
      await realInstall(projectDir, ['claude-code']);
      await fs.remove(path.join(projectDir, '_bmad', 'skf'));
      await editManifest(projectDir, (manifest) => {
        manifest.files.ide_skills = [];
      });
      const run = await runUninstallAction(projectDir);
      assert(exitedZero(run), 'no _bmad/skf/: uninstall exits 0', JSON.stringify(run.exits) + run.output);
      // With _bmad/skf/ gone and the manifest listing no IDE file, nothing shows shared/ is SKF's: it is left as a user's own skill.
      assert(
        (await fs.pathExists(path.join(projectDir, claudeShared, 'health-check.md'))) &&
          planLines(run.output).includes('× SKF skills (.claude/skills/, 3 entries)'),
        'no _bmad/skf/: shared/ stays and the plan does not count it',
        run.output,
      );
      assert(!(await fs.pathExists(path.join(projectDir, '.claude', 'skills', 'skf-forger'))), 'no _bmad/skf/: the skf-* folders still go');
    });

    if (noLinks) {
      console.log(`${colors.dim}  linked shared/ and knowledge/ entries: skipped on Windows${colors.reset}`);
    } else {
      await inHome('uninstall with linked shared/ and knowledge/ entries', async (home, projectDir) => {
        await writeTestManifest(projectDir);
        const skills = path.join(projectDir, '.cursor', 'skills');
        const sharedTarget = path.join(home, 'linked-shared');
        const knowledgeTarget = path.join(home, 'linked-knowledge');
        await copyFromModule(projectDir, path.join('shared', 'health-check.md'), path.join(sharedTarget, 'health-check.md'));
        await copyFromModule(projectDir, path.join('knowledge', 'overview.md'), path.join(knowledgeTarget, 'overview.md'));
        // An empty folder inside a link target: the cleanup of emptied folders must not reach it.
        await fs.ensureDir(path.join(knowledgeTarget, 'assets'));
        await fs.ensureDir(skills);
        await fs.symlink(sharedTarget, path.join(skills, 'shared'));
        await copyFromModule(
          projectDir,
          path.join('knowledge', 'skf-knowledge-index.csv'),
          path.join(skills, 'knowledge', 'skf-knowledge-index.csv'),
        );
        await fs.symlink(knowledgeTarget, path.join(skills, 'knowledge', 'linked'));

        const run = await runUninstallAction(projectDir);
        assert(exitedZero(run), 'links: uninstall exits 0', JSON.stringify(run.exits) + run.output);
        assert(
          planLines(run.output).includes('× SKF skills (.cursor/skills/, 1 entry, knowledge/ among them)'),
          'links: the plan counts knowledge/ alone',
          run.output,
        );
        assert(
          (await fs.lstat(path.join(skills, 'shared'))).isSymbolicLink() &&
            (await fs.pathExists(path.join(sharedTarget, 'health-check.md'))) &&
            (await fs.pathExists(path.join(knowledgeTarget, 'overview.md'))) &&
            (await fs.pathExists(path.join(knowledgeTarget, 'assets'))),
          'links: the shared link, both targets, their files and the empty folder in a target stay',
        );
        assert(!(await fs.pathExists(path.join(skills, 'knowledge', 'skf-knowledge-index.csv'))), 'links: the knowledge copy goes');
        assert((await fs.lstat(path.join(skills, 'knowledge', 'linked'))).isSymbolicLink(), 'links: knowledge/linked stays, a link');
        assert(
          JSON.stringify(warnedLines(run.output, IDE_KEPT_HEADER)) ===
            JSON.stringify([path.join('.cursor', 'skills', 'knowledge', 'linked')]),
          'links: the warning names knowledge/linked',
          run.output,
        );
      });

      await inHome('uninstall with a linked SKILL.md and bytecode in a user shared/', async (home, projectDir) => {
        await writeTestManifest(projectDir);
        const shared = path.join(projectDir, '.cursor', 'skills', 'shared');
        await writeFile(path.join(home, 'my-skill', 'SKILL.md'), '# my linked shared skill\n');
        await fs.ensureDir(shared);
        await fs.symlink(path.join(home, 'my-skill', 'SKILL.md'), path.join(shared, 'SKILL.md'));
        await writeFile(path.join(shared, 'scripts', '__pycache__', 'x.cpython-314.pyc'), Buffer.from([0x0d, 0x0a, 0x00, 0x05]));
        const before = await snapshot(path.join(projectDir, '.cursor'));
        const run = await runUninstallAction(projectDir);
        assert(exitedZero(run), 'linked SKILL.md and bytecode: uninstall exits 0', JSON.stringify(run.exits) + run.output);
        assert(
          !planLines(run.output).some((line) => line.includes('.cursor/skills')),
          'linked SKILL.md and bytecode: the plan has no .cursor/skills/ line',
          run.output,
        );
        const after = await snapshot(path.join(projectDir, '.cursor'));
        assert(
          sameSnapshot(before, after) &&
            (await fs.readFile(path.join(home, 'my-skill', 'SKILL.md'), 'utf8')) === '# my linked shared skill\n',
          'linked SKILL.md and bytecode: the link, its target and the bytecode stay',
          snapshotDiff(before, after),
        );
      });
    }

    await inHome('uninstall after a Fresh install dropped an IDE', async (home, projectDir) => {
      await realInstall(projectDir, ['claude-code', 'cursor']);
      // A Fresh install for Claude Code alone wrote a manifest without Cursor and left its folder.
      const cursorDir = path.join('.cursor', 'skills');
      await editManifest(projectDir, (manifest) => {
        manifest.ides = ['claude-code'];
        manifest.files.ide_skills = manifest.files.ide_skills.filter((file) => !file.startsWith(`${cursorDir}${path.sep}`));
      });
      const run = await runUninstallAction(projectDir);
      assert(exitedZero(run), 'dropped IDE: uninstall exits 0', JSON.stringify(run.exits) + run.output);
      const left = await fs.readdir(path.join(projectDir, '.cursor', 'skills'));
      assert(
        !left.some((name) => name.startsWith('skf-') || name === 'shared' || name === 'knowledge'),
        'dropped IDE: .cursor/skills/ holds no skf-*, shared or knowledge entry',
        left.join(', '),
      );
    });

    await inHome('uninstall with command files an earlier release left', async (home, projectDir) => {
      await writeTestManifest(projectDir);
      await writeFile(path.join(projectDir, '.claude', 'skills', 'skf-demo', 'SKILL.md'), '# skf demo\n');
      const commands = path.join(projectDir, '.claude', 'commands');
      await writeFile(path.join(commands, 'bmad-skf-old.md'), '# an earlier release command\n');
      await writeFile(path.join(commands, 'mine.md'), '# my command\n');
      const run = await runUninstallAction(projectDir);
      assert(exitedZero(run), 'legacy commands: uninstall exits 0', JSON.stringify(run.exits) + run.output);
      assert(!(await fs.pathExists(path.join(commands, 'bmad-skf-old.md'))), 'legacy commands: bmad-skf-old.md goes');
      assert(
        (await fs.readFile(path.join(commands, 'mine.md'), 'utf8')) === '# my command\n',
        'legacy commands: mine.md stays with its bytes',
      );
    });

    await inHome("a listed shared/ file and an OS file beside SKF's copy", async (home, projectDir) => {
      await realInstall(projectDir, ['claude-code']);
      const retired = path.join(claudeShared, 'retired.md');
      const dsStore = path.join(claudeShared, '.DS_Store');
      await writeFile(path.join(projectDir, retired), '# a file an older version shipped\n');
      await writeFile(path.join(projectDir, dsStore), 'finder\n');
      await editManifest(projectDir, (manifest) => manifest.files.ide_skills.push(retired));
      const uninstall = await runUninstallAction(projectDir);
      assert(exitedZero(uninstall), 'listed shared/ file: uninstall exits 0', JSON.stringify(uninstall.exits) + uninstall.output);
      assert(!(await fs.pathExists(path.join(projectDir, claudeShared))), 'listed shared/ file: uninstall removes .claude/skills/shared/');
      assert(
        warnedLines(uninstall.output, IDE_KEPT_HEADER).length === 0,
        'listed shared/ file: uninstall names no kept file',
        uninstall.output,
      );
    });

    await inHome('uninstall with bytecode and an OS file alone in a shared/', async (home, projectDir) => {
      await writeTestManifest(projectDir);
      const skills = path.join(projectDir, '.cursor', 'skills');
      await writeFile(path.join(skills, 'shared', '.DS_Store'), 'finder\n');
      await writeFile(path.join(skills, 'shared', 'scripts', '__pycache__', 'a.cpython-314.pyc'), Buffer.from([0x0d, 0x0a, 0x00, 0x04]));
      const run = await runUninstallAction(projectDir);
      assert(exitedZero(run), 'bytecode alone at uninstall: the action exits 0', JSON.stringify(run.exits) + run.output);
      assert(
        planLines(run.output).includes('× SKF skills (.cursor/skills/, 1 entry, shared/ among them)'),
        'bytecode alone at uninstall: the plan counts shared/ as the one entry',
        run.output,
      );
      assert(
        !(await fs.pathExists(path.join(skills, 'shared'))) && (await fs.pathExists(skills)),
        'bytecode alone at uninstall: shared/ goes and .cursor/skills/ stays',
      );
      assert(warnedLines(run.output, IDE_KEPT_HEADER).length === 0, 'bytecode alone at uninstall: no kept file is named', run.output);
    });

    await inHome('uninstall with a plain-file shared and unreadable folders in support folders', async (home, projectDir) => {
      await writeTestManifest(projectDir);
      const cursor = path.join(projectDir, '.cursor', 'skills');
      await writeFile(path.join(cursor, 'shared'), 'not a folder\n');
      await copyFromModule(
        projectDir,
        path.join('knowledge', 'skf-knowledge-index.csv'),
        path.join(cursor, 'knowledge', 'skf-knowledge-index.csv'),
      );
      const locked = [path.join('.cursor', 'skills', 'knowledge', 'locked'), path.join('.github', 'skills', 'shared', 'locked')];
      for (const folder of locked) await writeFile(path.join(projectDir, folder, 'notes.md'), '# locked\n');
      let run;
      if (!noChmod) for (const folder of locked) await fs.chmod(path.join(projectDir, folder), 0o000);
      try {
        run = await runUninstallAction(projectDir);
      } finally {
        // Restored before the checks and before the home folder goes, which need to read it.
        if (!noChmod) for (const folder of locked) await fs.chmod(path.join(projectDir, folder), 0o755);
      }
      const lines = planLines(run.output);
      assert(exitedZero(run), 'plain file and unreadable folders: uninstall exits 0', JSON.stringify(run.exits) + run.output);
      assert(
        lines.includes('× SKF skills (.cursor/skills/, 1 entry, knowledge/ among them)') &&
          !lines.some((line) => line.includes('.github/skills')),
        'plain file and unreadable folders: the plan counts knowledge/ alone and has no .github/skills/ line',
        lines.join(' | '),
      );
      // Where a folder cannot be made unreadable (Windows, root), its notes.md is the kept user file instead.
      const keptEntry = noChmod ? path.join(locked[0], 'notes.md') : locked[0];
      assert(
        JSON.stringify(warnedLines(run.output, IDE_KEPT_HEADER)) === JSON.stringify([keptEntry]),
        'plain file and unreadable folders: the warning names knowledge/locked alone',
        run.output,
      );
      assert(
        (await fs.readFile(path.join(cursor, 'shared'), 'utf8')) === 'not a folder\n' &&
          !(await fs.pathExists(path.join(cursor, 'knowledge', 'skf-knowledge-index.csv'))) &&
          (await Promise.all(locked.map((folder) => fs.pathExists(path.join(projectDir, folder, 'notes.md'))))).every(Boolean),
        'plain file and unreadable folders: the shared file and both locked folders stay, the knowledge copy goes',
      );
    });
  } catch (error) {
    assert(false, 'IDE folder uninstall cases complete without error', error.stack);
  }

  console.log('');
}

// ============================================================
// Skill Forge 13 or later, installed through the skills CLI
// ============================================================

async function testUninstallWithSkillsCliInstall() {
  console.log(`${colors.yellow}Test Suite 20: Uninstall With Skill Forge 13 From the Skills CLI${colors.reset}\n`);

  const root = await makeTempDir('skills-cli');
  try {
    const { assertNoSkillsCliInstall, findSkillsCliRecords, SkillsCliInstallError } = require('../tools/cli/lib/ide-skills');
    // No tools on PATH, and the registry check answered with no network.
    const noTools = path.join(root, 'no-tools');
    await fs.ensureDir(noTools);
    const preload = path.join(root, 'fake-registry.js');
    await writeCliPreload(preload, '0.0.1');
    const env = envWithPath(noTools);

    // Skill Forge 13 alone: uninstall prints the bmad and skills CLI steps, exits 0 and changes nothing.
    const v13 = path.join(root, 'v13');
    await fs.outputFile(path.join(v13, '.claude', 'skills', 'bmod-skf', 'bmod.toml'), '[bmod]\ncode = "skf"\nversion = "13.0.0"\n');
    await fs.outputFile(path.join(v13, '.claude', 'skills', 'skf-forger', 'SKILL.md'), '---\nname: skf-forger\n---\n');
    const before = await projectSnapshot(v13);
    const alone = runCli(preload, ['uninstall'], v13, env);
    assert(alone.status === 0, 'Skill Forge 13 alone: uninstall exits 0', `${alone.status} ${alone.output}`);
    assert(
      alone.output.includes('.claude/skills/bmod-skf/bmod.toml') &&
        alone.output.includes('Ask the bmad skill to remove module skf') &&
        alone.output.includes('npx skills remove') &&
        alone.output.includes('Nothing was changed.'),
      'Skill Forge 13 alone: uninstall names the record, the bmad removal and npx skills remove',
      alone.output,
    );
    assert(JSON.stringify(await projectSnapshot(v13)) === JSON.stringify(before), 'Skill Forge 13 alone: uninstall changes nothing');

    // Skill Forge 13 with Skill Forge 12 files and no SKF 12 manifest: uninstall also says how to move those aside.
    const withLeftovers = path.join(root, 'v13-with-leftovers');
    await fs.copy(v13, withLeftovers);
    await fs.outputFile(path.join(withLeftovers, '_bmad', 'skf', 'config.yaml'), 'user_name: Tester\n');
    const leftoversBefore = await projectSnapshot(withLeftovers);
    const leftovers = runCli(preload, ['uninstall'], withLeftovers, env);
    assert(
      leftovers.status === 0 &&
        leftovers.output.includes(
          `Skill Forge 12 files are left too: move them into a backup first with npx bmad-module-skill-forge@${PACKAGE_VERSION} migrate.`,
        ),
      'Skill Forge 13 with Skill Forge 12 files: uninstall names this release in the migrate command it prints',
      `${leftovers.status} ${leftovers.output}`,
    );
    assert(
      JSON.stringify(await projectSnapshot(withLeftovers)) === JSON.stringify(leftoversBefore),
      'Skill Forge 13 with Skill Forge 12 files: uninstall changes nothing',
    );

    // A Skill Forge 12 install (its manifest included) with a Skill Forge 13
    // record in another platform's skills folder, whose skf-* folder the
    // uninstall's IDE step would otherwise delete.
    const both = path.join(root, 'both');
    await fs.ensureDir(both);
    await installV12(both, { ides: ['claude-code'] });
    await fs.outputFile(path.join(both, '.agents', 'skills', 'bmod-skf', 'bmod.toml'), '[bmod]\ncode = "skf"\n');
    await fs.outputFile(path.join(both, '.agents', 'skills', 'skf-forger', 'SKILL.md'), '---\nname: skf-forger\n---\n');
    const bothBefore = await projectSnapshot(both);
    const refused = runCli(preload, ['uninstall'], both, env);
    assert(refused.status === 1, 'Skill Forge 12 beside a 13 record: uninstall exits 1', `${refused.status} ${refused.output}`);
    assert(
      refused.output.includes('This project has Skill Forge 13 or later installed through the skills CLI:') &&
        refused.output.includes('  .agents/skills/bmod-skf/bmod.toml') &&
        refused.output.includes(`"npx bmad-module-skill-forge@${PACKAGE_VERSION} migrate" instead`) &&
        refused.output.includes('Nothing was changed.'),
      'Skill Forge 12 beside a 13 record: uninstall names the record and points to migrate',
      refused.output,
    );
    assert(!/\n\s+at /.test(refused.output), 'Skill Forge 12 beside a 13 record: the refusal has no stack trace', refused.output);
    assert(
      JSON.stringify(await projectSnapshot(both)) === JSON.stringify(bothBefore),
      'Skill Forge 12 beside a 13 record: uninstall changes nothing',
    );
    // Run in process with its confirm prompt answered yes, as a user would: the refusal comes before the prompt.
    const accepted = await runUninstallAction(both, { answer: true });
    assert(
      accepted.exits.length === 1 && accepted.exits[0] === 1 && accepted.confirmCalls.length === 0,
      'uninstall answered yes still exits 1, before its confirm prompt',
      `exits ${accepted.exits} prompts ${accepted.confirmCalls.length} ${accepted.output}`,
    );
    assert(
      JSON.stringify(await projectSnapshot(both)) === JSON.stringify(bothBefore),
      'uninstall answered yes deletes no SKF 13 skill folder',
    );

    // Only bmod.toml marks the install: a bmod-skf/ folder without it is no record.
    const noRecord = path.join(root, 'no-record');
    await fs.outputFile(path.join(noRecord, '.claude', 'skills', 'bmod-skf', 'notes.md'), 'not a record\n');
    assert((await findSkillsCliRecords(noRecord)).length === 0, 'a bmod-skf/ folder without bmod.toml is no record');
    const bare = runCli(preload, ['uninstall'], noRecord, env);
    assert(
      bare.status === 0 && bare.output.includes('SKF is not installed in this directory.'),
      'a bmod-skf/ folder without bmod.toml: SKF is not installed',
      bare.output,
    );

    // Every record found is named, with forward slashes, in a message with no em dash.
    const many = path.join(root, 'many');
    await fs.outputFile(path.join(many, '.claude', 'skills', 'bmod-skf', 'bmod.toml'), '');
    await fs.outputFile(path.join(many, '.cursor', 'skills', 'bmod-skf', 'bmod.toml'), '');
    let thrown = null;
    try {
      await assertNoSkillsCliInstall(many);
    } catch (error) {
      thrown = error;
    }
    assert(thrown instanceof SkillsCliInstallError, 'the check throws SkillsCliInstallError');
    assert(
      thrown !== null &&
        thrown.records.toSorted().join(',') === '.claude/skills/bmod-skf/bmod.toml,.cursor/skills/bmod-skf/bmod.toml' &&
        thrown.records.every((record) => thrown.message.includes(`  ${record}\n`)),
      'the refusal names every record found',
      thrown && thrown.message,
    );
    assert(thrown !== null && !thrown.message.includes('\u2014'), 'the refusal holds no em dash');

    // A Skill Forge 12 uninstall never removes an skf-* folder holding bmod.toml.
    const kept = path.join(root, 'kept');
    await fs.ensureDir(kept);
    await installV12(kept, { ides: ['claude-code'] });
    const v13Skill = path.join(kept, '.claude', 'skills', 'skf-brand-new');
    await fs.outputFile(path.join(v13Skill, 'SKILL.md'), '---\nname: skf-brand-new\n---\n');
    await fs.outputFile(path.join(v13Skill, 'bmod.toml'), '[skill]\nbmod = "skf"\n');
    const removed = await runUninstallAction(kept, { answer: true });
    assert(JSON.stringify(removed.exits) === '[0]', 'an skf-* folder with bmod.toml: the SKF 12 uninstall exits 0', removed.output);
    assert(
      (await fs.pathExists(path.join(v13Skill, 'bmod.toml'))) && !(await fs.pathExists(path.join(kept, '.claude', 'skills', 'skf-forger'))),
      'an skf-* folder with bmod.toml stays, the SKF 12 skf-* folders go',
    );
  } catch (error) {
    assert(false, 'uninstall with a skills CLI install completes without error', error.stack);
  } finally {
    await fs.remove(root);
  }

  console.log('');
}

// ============================================================
// Runner
// ============================================================

async function runTests() {
  console.log(`${colors.cyan}========================================`);
  console.log('SKF CLI Integration Tests');
  console.log(`========================================${colors.reset}\n`);

  // No skills folder in the user's home reaches a result: os.homedir() reads
  // HOME, or USERPROFILE on Windows, and the CLI runs inherit both.
  const home = await makeTempDir('home');
  process.env.HOME = home;
  process.env.USERPROFILE = home;
  FIXTURE = await makeTempDir('fixture');
  await copyFixture(FIXTURE);
  try {
    await testInstallAndUpdateSteps();
    await testStatus();
    await testMigrateRefuses();
    await testMigrateRuns();
    await testMigrateConfigLayers();
    await testCommandsReturn();
    await testCliPrintsReportAndNotice();
    await testCliStartsNoProbeWithoutReport();
    await testToolReport();
    await testToolReportHangingStub();
    await testToolReportIgnoresProjectBinaries();
    await testToolReportWindowsShims();
    await testCompareVersions();
    await testSkillCheckVersionFromPackage();
    await testTesslVersionFromItsBinary();
    await testUninstallCleansUp();
    await testProjectRootFolderValues();
    await testUninstallGuardedRemoval();
    await testIdeSkillFoldersKeepUserFiles();
    await testUninstallWithSkillsCliInstall();
  } finally {
    await fs.remove(home);
    await fs.remove(FIXTURE);
  }

  console.log(`${colors.cyan}========================================`);
  console.log('Test Results:');
  console.log(`  Passed: ${colors.green}${passed}${colors.reset}`);
  console.log(`  Failed: ${colors.red}${failed}${colors.reset}`);
  console.log(`========================================${colors.reset}\n`);

  if (failed === 0) {
    console.log(`${colors.green}✨ All CLI integration tests passed!${colors.reset}\n`);
    process.exit(0);
  } else {
    console.log(`${colors.red}❌ Some CLI integration tests failed${colors.reset}\n`);
    process.exit(1);
  }
}

runTests().catch((error) => {
  console.error(`${colors.red}Test runner failed:${colors.reset}`, error.message);
  console.error(error.stack);
  process.exit(1);
});
