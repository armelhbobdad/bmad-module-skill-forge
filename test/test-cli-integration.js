/**
 * CLI Integration Tests - The helper CLI: install, update, migrate, status, uninstall
 *
 * Skill Forge 13 installs through the skills CLI and `bmad setup skf`, so the
 * CLI writes no install any more. These tests use temp directories to verify:
 * - install and update print the pinned steps and change nothing: the
 *   core-tools step only when no bmad skill is found, the migrate step over a
 *   Skill Forge 12 install, "stay on Skill Forge 12" in a BMAD v6 project, and
 *   the update steps once Skill Forge 13 is installed; every command they
 *   name carries this package's version, every skills CLI command the one
 *   version of lib/skills-cli.js, and under steps that install with it, and
 *   migrate's command for the IDEs left without Skill Forge 13, comes the
 *   note on its security review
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
 *   prints no report leaving no probe running, tessl's version (from the
 *   name of the binary it installed), read without running it, and no row
 *   for a tool an older list names with no version_command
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
 * - The prompts of uninstall and migrate print no em dash where clack finds
 *   no Unicode terminal, and help names the command people type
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
const fsp = require('node:fs/promises');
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
// The real config check: migrate runs it with --config-only after applying a plan, and before it says nothing-to-do.
const PREFLIGHT = path.join(__dirname, '..', 'skills', 'bmod-skf', 'scripts', 'skf-preflight.py');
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
// How every skills CLI command the CLI prints starts (test/test-cli-pin.js holds it to one constant).
const SKILLS = `npx ${require('../tools/cli/lib/skills-cli').SKILLS_CLI}`;
const { reviewNote } = require('../tools/cli/lib/steps');
// Every migrate command the CLI prints pins this package's major, so npx finds the newest release of that line,
// and gives the one form skf-preflight.py and the docs give: a dry run, then the same with --yes.
const MIGRATE_CLI = `npx bmad-module-skill-forge@${PACKAGE_VERSION.split('.')[0]} migrate`;
const MIGRATE_BY_HAND = `${MIGRATE_CLI} --dry-run, then the same with --yes, from the project folder`;

/**
 * A string constant of test/test-skf-user-docs.py, which pins the user docs
 * to it: `NAME = "..."`, or adjacent literals in parentheses, joined. Null
 * unless it is defined once. The CLI's messages are checked against it, so
 * they cannot drift from the docs.
 */
function docsConstant(name) {
  const text = fs.readFileSync(path.join(__dirname, 'test-skf-user-docs.py'), 'utf8');
  const literal = String.raw`"(?:[^"\\\n]|\\.)*"`;
  const found = [...text.matchAll(new RegExp(String.raw`^${name} = (\(${literal}(?:\s*${literal})*\)|${literal})$`, 'gm'))];
  if (found.length !== 1) return null;
  return [...found[0][1].matchAll(new RegExp(literal, 'g'))].map((match) => match[0].slice(1, -1)).join('');
}
// The docs' warning that a later BMAD v6 run must keep Skill Forge selected (#1310), as a terminal prints it.
const V6_KEEP_SKF = docsConstant('V6_KEEP_SKF')?.replaceAll('`', '') ?? null;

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
 * the key, as the real resolver does. It merges as BMAD 7.2.1's
 * config_utils.py structural_merge does: tables key by key, arrays of tables
 * that all carry a code (or id) by that key, every other array appended to
 * the lower layer's, and any other value replaced. SKIP_LAYER names a layer
 * it ignores, for a read-back that fails.
 */
const STUB_RESOLVER = `import argparse, json, os, pathlib, tomllib

KEYED = ("code", "id")

def keyed_field(items):
    if not items or not all(isinstance(item, dict) for item in items):
        return None
    for field in KEYED:
        if all(field in item for item in items) and any(isinstance(item[field], str) for item in items):
            return field
    return None

def merge(base, over):
    if isinstance(base, dict) and isinstance(over, dict):
        out = dict(base)
        for key, value in over.items():
            out[key] = merge(out[key], value) if key in out else value
        return out
    if isinstance(base, list) and isinstance(over, list):
        field = keyed_field(base + over)
        if field is None:
            return list(base) + list(over)
        out, index = [], {}
        for item in base + over:
            if item[field] in index:
                out[index[item[field]]] = dict(item)
            else:
                index[item[field]] = len(out)
                out.append(dict(item))
        return out
    return over

parser = argparse.ArgumentParser()
parser.add_argument("--project-root", required=True)
parser.add_argument("--key", action="append", default=[])
args = parser.parse_args()
root = pathlib.Path(args.project_root)
config = {}
for record in sorted(root.glob(".*/skills/bmod-*/bmod.toml")):
    bmod = tomllib.loads(record.read_text(encoding="utf-8")).get("bmod", {})
    if bmod.get("code") and bmod.get("config_defaults"):
        config = merge(config, {"modules": {bmod["code"]: dict(bmod["config_defaults"])}})
for rel in ("_bmad/config.toml", "_bmad/custom/config.toml", "_bmad/custom/config.user.toml"):
    layer = root / rel
    if layer.is_file() and rel != os.environ.get("SKIP_LAYER"):
        config = merge(config, tomllib.loads(layer.read_text(encoding="utf-8")))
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
 * _bmad/skf/scripts/ with the real skf-preflight.py. `v12` first copies test/fixtures/v12-install (see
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
  await fs.copy(PREFLIGHT, path.join(projectDir, '_bmad', 'skf', 'scripts', 'skf-preflight.py'));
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

/**
 * Give a project copied from test/fixtures/v12-install the footprint the
 * Skill Forge 10 and 11 npm installer left, as the dry run of a real 10.0.0
 * project found it: beside shared/, each skills folder of `folders` holds
 * knowledge/, a copy of _bmad/skf/knowledge/ (byte for byte), and the
 * manifest records version 10.0.0 and lists those copies under
 * files.ide_skills when `listed` (SKF 10's did). Returns the knowledge/
 * files written, as project paths with forward slashes.
 */
async function addSkf10Knowledge(projectDir, { folders = ['.claude/skills', '.cursor/skills'], listed = true } = {}) {
  const source = path.join(projectDir, '_bmad', 'skf', 'knowledge');
  const written = [];
  for (const folder of folders) {
    for (const rel of await filesUnder(source)) {
      await fs.copy(path.join(source, rel), path.join(projectDir, folder, 'knowledge', rel));
      written.push(`${folder}/knowledge/${rel.split(path.sep).join('/')}`);
    }
  }
  const manifestFile = path.join(projectDir, '_bmad', '_config', 'skf-manifest.yaml');
  const manifest = yaml.load(await fs.readFile(manifestFile, 'utf8'));
  manifest.version = '10.0.0';
  if (listed) manifest.files.ide_skills.push(...written);
  await fs.writeFile(manifestFile, yaml.dump(manifest, { lineWidth: -1 }));
  return written;
}

/**
 * Write into `projectDir` a BMAD v6 project with Skill Forge 12.0.1 added as a
 * BMAD v6 custom module (npx bmad-method@6 install --custom-source <repo>), as
 * BMAD 6.12.0 leaves it: [modules.skf] in _bmad/config.toml holding the
 * unfilled "{project-root}/{value}" sidecar template, [agents.skf-forger],
 * _bmad/skf/ holding only config.yaml and module-help.csv, the SKF 12 skills
 * in .claude/skills/ and no skf-manifest.yaml. Then, as the upgrade does:
 * BMAD v7's skills (npx bmad-method@7 install, so the bmad skill and the
 * core-tools record) and Skill Forge 13 from the skills CLI, with no bmad
 * setup run yet. `setUp` runs bmad setup as far as these tests need: the
 * v6 manifests go and the module scripts come.
 */
async function makeV6CustomModuleProject(projectDir, { setUp = false } = {}) {
  const skills = path.join(projectDir, '.claude', 'skills');
  await fs.outputFile(
    path.join(projectDir, '_bmad', '_config', 'manifest.yaml'),
    'installation:\n  version: 6.12.0\nmodules:\n  - name: skf\n    version: main\n    source: custom\n',
  );
  await fs.outputFile(path.join(projectDir, '_bmad', 'scripts', 'resolve_config.py'), STUB_RESOLVER);
  await fs.outputFile(
    path.join(projectDir, '_bmad', 'config.toml'),
    [
      '[core]',
      'project_name = "upgrade-v6-custom"',
      'output_folder = "{project-root}/_bmad-output"',
      '',
      '[modules.skf]',
      'sidecar_path = "{project-root}/{value}"',
      'skills_output_folder = "{project-root}/skills"',
      'forge_data_folder = "{project-root}/forge-data"',
      '',
      '[agents.skf-forger]',
      'module = "skf"',
      'team = "skf"',
      'name = "Ferris"',
      '',
    ].join('\n'),
  );
  await fs.outputFile(
    path.join(projectDir, '_bmad', 'skf', 'config.yaml'),
    [
      'user_name: tester',
      'project_name: upgrade-v6-custom',
      'communication_language: English',
      'document_output_language: English',
      'output_folder: _bmad-output',
      'sidecar_path: "{project-root}/{value}"',
      'skills_output_folder: "{project-root}/skills"',
      'forge_data_folder: "{project-root}/forge-data"',
      '',
    ].join('\n'),
  );
  await fs.outputFile(path.join(projectDir, '_bmad', 'skf', 'module-help.csv'), 'module,code\nskf,SF\n');
  for (const name of ['skf-forger', 'skf-init-forge', 'skf-setup']) {
    await fs.outputFile(path.join(skills, name, 'SKILL.md'), `---\nname: ${name}\ndescription: SKF 12 copy\n---\n`);
  }
  await fs.outputFile(path.join(skills, 'bmad', 'SKILL.md'), '---\nname: bmad\ndescription: stand-in\n---\n');
  await fs.outputFile(path.join(skills, 'bmod-core-tools', 'bmod.toml'), '[bmod]\ncode = "core-tools"\nversion = "7.2.1"\n');
  await fs.outputFile(path.join(skills, 'bmod-skf', 'bmod.toml'), BMOD_SKF_RECORD);
  for (const name of ['skf-forger', 'skf-init-forge']) {
    await fs.remove(path.join(skills, name));
    await fs.outputFile(path.join(skills, name, 'SKILL.md'), `---\nname: ${name}\ndescription: SKF 13 stand-in\n---\n`);
    await fs.outputFile(path.join(skills, name, 'bmod.toml'), '[skill]\nbmod = "skf"\n');
  }
  if (setUp) {
    // bmad setup removes BMAD v6's manifests (migrate_v6.py LEGACY_LEFTOVERS) and installs the module scripts;
    // the unfilled template it may leave in [modules.skf], the worst case, stays.
    await fs.remove(path.join(projectDir, '_bmad', '_config'));
    await fs.copy(PREFLIGHT, path.join(projectDir, '_bmad', 'skf', 'scripts', 'skf-preflight.py'));
  }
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
 * The IDEs migrate warns about when Skill Forge 13 is in .agents/skills, the
 * one folder skills 1.13.1 installs most agents into. The project's Skill
 * Forge 12 manifest names every platform, so each one is checked: with the
 * record there in the project, in the home folder, and nowhere. Then what the
 * text tells a person to do for them.
 */
async function checkUniversalFolder(root, preload) {
  const project = path.join(root, 'universal');
  await makeV13Project(project);
  const manifestFile = path.join(project, '_bmad', '_config', 'skf-manifest.yaml');
  const manifest = yaml.load(await fs.readFile(manifestFile, 'utf8'));
  const { platforms } = yaml.load(await fs.readFile(path.join(__dirname, '..', 'tools', 'cli', 'lib', 'platform-codes.yaml'), 'utf8'));
  const every = Object.keys(platforms).toSorted();
  await fs.writeFile(manifestFile, yaml.dump({ ...manifest, ides: every }, { lineWidth: -1 }));

  const emptyHome = path.join(root, 'universal-empty-home');
  const home = path.join(root, 'universal-home');
  await fs.ensureDir(emptyHome);
  const record = (base) => path.join(base, '.agents', 'skills', 'bmod-skf', 'bmod.toml');
  const claude = path.join(project, '.claude', 'skills', 'bmod-skf');
  const migrate = (homeDir, ...flags) =>
    runCli(preload, ['migrate', '--dry-run', ...flags], project, { ...process.env, HOME: homeDir, USERPROFILE: homeDir });
  const left = (homeDir) => {
    const run = migrate(homeDir, '--json');
    const plan = run.status === 0 ? migrateJson(run) : null;
    return plan?.agents_left.map((agent) => agent.ide).toSorted() ?? run.output;
  };
  const same = (found, expected, message) =>
    assert(JSON.stringify(found) === JSON.stringify(expected), message, `${JSON.stringify(found)}, not ${JSON.stringify(expected)}`);
  // What the text says below the list of the IDEs left, up to the notes on the skills CLI: they follow a command only.
  const advice = (homeDir) => {
    const run = migrate(homeDir);
    const warned = run.stdout.split('in their skills folder:\n')[1];
    if (run.status !== 0 || !warned) return run.output;
    const lines = warned.split('\n').map((line) => line.trimEnd());
    const end = lines.findIndex((line) => line === '' || line.startsWith('  Dry run:'));
    const notes = warned.includes('Before you answer the skills CLI:') ? ['(notes)'] : [];
    return [
      ...lines
        .slice(0, end)
        .filter((line) => !/^ +\S.* \(\.\S+\/\)$/.test(line))
        .map((line) => line.trim()),
      ...notes,
    ];
  };
  const named = (codes) =>
    `${codes
      .slice(0, -1)
      .map((code) => platforms[code].name)
      .join(', ')} and ${platforms[codes.at(-1)].name}`;
  const command = (served, pick = '') =>
    `Run ${SKILLS} add "armelhbobdad/bmad-module-skill-forge#v13.0.0" --skill "*" -p from the project folder to install Skill Forge 13.0.0 for ${served}${pick}.`;
  // The skills CLI lists no agent to pick when it detects one alone on the machine, and every agent when it detects none.
  const pick = (names, them = 'them') => `, and pick ${names} if the skills CLI lists ${them} to pick`;
  const included = (names, them = 'them') =>
    `For ${names}, Skill Forge goes into the project's .agents/skills/: the skills CLI includes ${them} without asking, unless it lists ${them} to pick.`;
  const kiroThere = (where) =>
    `Skill Forge is already in ${where} .agents/skills/: for Kiro, the skills CLI installs it into .agents/skills/ alone.`;
  const kiroDocs = "Kiro's docs name .agents/skills/ for Kiro CLI 3.7.1 or later only, and .kiro/skills/ for every Kiro.";
  const noIflow = 'The skills CLI cannot add Skill Forge for iFlow: it has no such agent.';
  const setIdes = async (ides) => {
    await fs.writeFile(manifestFile, yaml.dump({ ...manifest, ides }, { lineWidth: -1 }));
    const config = path.join(project, '_bmad', 'skf', 'config.yaml');
    await fs.writeFile(config, yaml.dump({ ...yaml.load(await fs.readFile(config, 'utf8')), ides }));
  };

  same(
    left(emptyHome),
    every.filter((code) => code !== 'claude-code'),
    'Skill Forge 13 in .claude/skills alone: every other IDE of Skill Forge 12 is left',
  );
  same(
    advice(emptyHome),
    [
      command(named(every.filter((code) => !['claude-code', 'iflow'].includes(code))), pick('CodeBuddy and Trae')),
      included(named(every.filter((code) => !['claude-code', 'codebuddy', 'iflow', 'trae'].includes(code)))),
      kiroDocs,
      noIflow,
      '(notes)',
    ],
    'Skill Forge 13 in .claude/skills alone: the text says which IDEs the command serves, which to pick, which the skills CLI includes, and that iFlow cannot be added',
  );
  await fs.ensureDir(path.dirname(record(home)));
  same(
    left(home),
    every.filter((code) => code !== 'claude-code'),
    "a bmod-skf folder with no record in the home folder's .agents/skills serves no IDE",
  );

  await fs.outputFile(record(project), BMOD_SKF_RECORD);
  same(
    left(emptyHome),
    ['codebuddy', 'iflow', 'kiro', 'trae'],
    "Skill Forge 13 in the project's .agents/skills: the IDEs the skills CLI does not install there are left, and Kiro, which may not read it",
  );
  const text = migrate(emptyHome).stdout;
  const warned = text.split('These IDEs had Skill Forge 12')[1] ?? '';
  assert(
    warned.includes('CodeBuddy (.codebuddy/skills/)') && !warned.includes('Cursor'),
    "Skill Forge 13 in the project's .agents/skills: the text names CodeBuddy, and not Cursor",
    text,
  );
  same(
    advice(emptyHome),
    [command('CodeBuddy and Trae', pick('CodeBuddy and Trae')), kiroThere("the project's"), kiroDocs, noIflow, '(notes)'],
    "Skill Forge 13 in the project's .agents/skills: the command is for CodeBuddy and Trae, and Kiro has it there already",
  );

  await fs.outputFile(record(home), BMOD_SKF_RECORD);
  same(
    left(home),
    ['codebuddy', 'iflow', 'kiro', 'trae'],
    "Skill Forge 13 in both .agents/skills: the home folder's takes no IDE from those the project's serves",
  );
  same(
    advice(home),
    [
      command('CodeBuddy and Trae', pick('CodeBuddy and Trae')),
      kiroThere("the project's and your home folder's"),
      kiroDocs,
      noIflow,
      '(notes)',
    ],
    'Skill Forge 13 in both .agents/skills: the text names both for Kiro, and the command is for CodeBuddy and Trae',
  );

  // The install is in the home folder alone, so nothing in the project serves an IDE.
  await fs.remove(path.join(project, '.agents'));
  await fs.remove(claude);
  for (const name of ['skf-forger', 'skf-init-forge']) await fs.remove(path.join(project, '.claude', 'skills', name));
  same(
    left(home),
    ['antigravity', 'claude-code', 'codebuddy', 'iflow', 'kiro', 'ona', 'trae'],
    "Skill Forge 13 in the home folder's .agents/skills: the IDEs the skills CLI gives another folder there are left too",
  );
  same(
    advice(home),
    [
      command('Google Antigravity, Claude Code, CodeBuddy, Ona and Trae', pick('Claude Code, CodeBuddy and Trae')),
      included('Google Antigravity and Ona'),
      kiroThere("your home folder's"),
      kiroDocs,
      noIflow,
      '(notes)',
    ],
    "Skill Forge 13 in the home folder's .agents/skills: Antigravity and Ona get it from the project's, and Kiro has it in the home folder's",
  );

  await fs.outputFile(path.join(project, '.trae', 'skills', 'bmod-skf', 'bmod.toml'), BMOD_SKF_RECORD);
  same(
    left(home),
    ['antigravity', 'claude-code', 'codebuddy', 'iflow', 'kiro', 'ona'],
    "an IDE whose own skills folder holds Skill Forge 13's record is not left",
  );

  // One IDE alone that the skills CLI can do nothing for: no command, and no notes on running it.
  await setIdes(['iflow']);
  same(advice(home), [noIflow], 'iFlow alone: no command to run, as the skills CLI cannot add Skill Forge for it');
  await setIdes(['kiro']);
  same(
    advice(home),
    [kiroThere("your home folder's"), kiroDocs],
    "Kiro alone, Skill Forge 13 in the home folder's .agents/skills: no command, which would only add a second copy",
  );
  same(
    advice(emptyHome),
    [command('Kiro'), included('Kiro', 'Kiro'), kiroDocs, '(notes)'],
    'Kiro alone, Skill Forge 13 not in .agents/skills: the command, which the skills CLI includes Kiro in',
  );

  // One IDE alone with a folder of its own: the command names it, and picks it only if the skills CLI lists it.
  await setIdes(['codebuddy']);
  same(
    advice(home),
    [command('CodeBuddy', pick('CodeBuddy', 'it')), '(notes)'],
    'CodeBuddy alone: the command, and CodeBuddy to pick if the skills CLI lists it',
  );

  // Skill Forge 12 for Cursor alone, which .agents/skills serves: no warning, and no command to run.
  await setIdes(['cursor']);
  const quiet = migrate(home);
  assert(
    quiet.status === 0 &&
      quiet.stdout.includes('.cursor/skills/skf-forger') &&
      !quiet.stdout.includes('These IDEs had Skill Forge 12') &&
      !quiet.stdout.includes(`${SKILLS} add`),
    'Skill Forge 12 for Cursor alone, Skill Forge 13 where the skills CLI puts it for Cursor: no warning and no command to run',
    quiet.output,
  );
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
    // Double quotes: cmd.exe passes single quotes on, so the skills CLI would get a skill named '*'.
    // And around a source, whose # zsh with EXTENDED_GLOB takes for a pattern.
    const core = `${SKILLS} add "bmad-code-org/BMAD-METHOD/skills/core-tools#v7.3.0" --skill "*"`;
    const skf = `${SKILLS} add "armelhbobdad/bmad-module-skill-forge#v${version}" --skill "*"`;
    // What to know before a skills CLI command that installs, under the steps that hold one.
    const review = [
      'Before you answer the skills CLI:',
      '  - Run its commands yourself, in your own terminal. Use a terminal that no coding agent opened, or the skills CLI asks no security question: it then stops only when it could fetch a critical rating, and installs otherwise.',
      '  - When it could fetch findings from third-party scanners, it shows them before it installs: add in a "Security Risk Assessments" table, update for each skill a scanner flagged. Read them before you answer.',
      "  - With no findings shown, read the skills' pages on skills.sh yourself: https://skills.sh/armelhbobdad/bmad-module-skill-forge (Skill Forge) and https://skills.sh/bmad-code-org/BMAD-METHOD (BMAD's core tools).",
    ].join('\n');
    // Every pinned ref in an output: SKF's at this package's version, the core tools' at the release the steps
    // add (CORE_TOOLS_RELEASE, 7.3.0), not at the 7.2.1 minimum SKF requires.
    const pins = (output) => [...output.matchAll(/#v(\S+?)(?=['"\s]|$)/gm)].map((match) => match[1]);
    const pinnedRight = (output) => pins(output).every((pin) => pin === version || pin === '7.3.0');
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
        `${label}: every ref ${command} names is v${version} or the core tools' v7.3.0`,
        pins(result.output).join(', '),
      );
      assert(!/\n {2}Tools\n/.test(result.stdout), `${label}: ${command} prints no tool report`, result.stdout);
      const skillsCli = [...result.output.matchAll(/npx \S*skills\S* [a-z]+/g)].map((match) => match[0]);
      assert(
        skillsCli.every((text) => text.startsWith(`${SKILLS} `)),
        `${label}: every skills CLI command ${command} prints names the one version`,
        skillsCli.join('\n'),
      );
      // BMAD's own installer shows no security findings, so no step installs Skill Forge through it.
      assert(!/npx bmad-method install/.test(result.output), `${label}: ${command} names no install through BMAD's installer`);
      const installs = skillsCli.some((text) => / (?:add|update)$/.test(text));
      assert(
        result.output.split(review).length === (installs ? 2 : 1) && result.output.split('Before you answer').length === (installs ? 2 : 1),
        `${label}: ${command} ${installs ? 'says once, under its steps, how to read the security review' : 'runs no install through the skills CLI, so it has no note on its review'}`,
        result.output,
      );
      if (installs) {
        const steps = result.output.split('\n').filter((line) => /^ {2}\d+\. /.test(line));
        assert(
          result.output.indexOf(review) > result.output.indexOf(steps.at(-1)),
          `${label}: ${command} puts the note after the last step`,
        );
        assert(
          !/--bypass-audit|--yes|--all|\s-y\b/.test(result.output.replaceAll(', then the same with --yes, from the project folder', '')),
          `${label}: ${command} names no flag that skips the review`,
          result.output,
        );
      }
      return result.output;
    };

    const empty = await project('empty', async () => {});
    const fresh = await run('install', empty, 'empty folder');
    assert(
      inOrder(fresh, [core, skf, 'bmad setup skf', '/skf-init-forge']),
      'empty folder: install names the core tools, SKF by the skills CLI, setup, then /skf-init-forge',
      fresh,
    );
    assert(!fresh.includes('bmad migrate skf'), 'empty folder: install has no migrate step', fresh);
    assert(
      fresh.includes('--skill "*"') && !fresh.includes("--skill '*'"),
      'empty folder: every --skill is "*", which cmd.exe passes on as *',
      fresh,
    );
    assert(
      !fresh.includes('Accept the defaults'),
      'empty folder: no Skill Forge 12 answers to restore, so no advice on the defaults',
      fresh,
    );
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
        'It moves them into a backup folder and restores your SKF 12 settings.',
        `Without an agent, run ${MIGRATE_BY_HAND}.`,
        '/skf-init-forge',
      ]),
      'Skill Forge 12 install: install adds the migrate step after setup and before /skf-init-forge',
      v12Install,
    );
    assert(
      inOrder(v12Install, ['bmad setup skf', 'Accept the defaults it proposes', 'bmad migrate skf']),
      'Skill Forge 12 install: the setup step says to accept the defaults, which the migrate step replaces with the SKF 12 answers',
      v12Install,
    );
    // npx can reuse a cached Skill Forge 12 copy, which has no migrate: the printed command pins this release's major.
    assert(
      v12Install.includes(`${MIGRATE_CLI} --dry-run`) &&
        !v12Install.includes('npx bmad-module-skill-forge migrate') &&
        !v12Install.includes(`@${PACKAGE_VERSION} migrate`),
      "Skill Forge 12 install: the printed migrate command pins package.json's major",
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
        !v6Install.includes('npx skills'),
      'BMAD v6 project: install says to stay on Skill Forge 12 with @12 install, and names no skills CLI step',
      v6Install,
    );
    assert(
      inOrder(v6Install, [
        'upgrade the project to BMAD v7 first',
        'Back up _bmad/ and _bmad-output/',
        // The upgrade guide's caution on that installer: it runs in your own terminal and shows no review to count on.
        'npx bmad-method@7 install\n       Run it in your own terminal. Do not count on it for a security review: read https://skills.sh/bmad-code-org/BMAD-METHOD yourself.\n',
        'bmad setup',
        `npx bmad-module-skill-forge@${version} install again`,
      ]),
      "BMAD v6 project: install says how to move to BMAD v7 (BMAD's installer, then bmad setup) and what to run after",
      v6Install,
    );
    const v6Update = await run('update', v6, 'BMAD v6 project');
    assert(v6Update.includes('npx bmad-module-skill-forge@12 update'), 'BMAD v6 project: update names @12 update', v6Update);
    // Skill Forge 13 installed for the user (npx skills add -g) changes nothing: a BMAD v6 project stays on 12.
    const skf13Home = path.join(root, 'home-with-skf13');
    await fs.outputFile(path.join(skf13Home, '.claude', 'skills', 'bmod-skf', 'bmod.toml'), BMOD_SKF_RECORD);
    const skf13HomeEnv = { ...env, HOME: skf13Home, USERPROFILE: skf13Home };
    for (const command of ['install', 'update']) {
      const output = await run(command, v6, 'BMAD v6 project, Skill Forge 13 in the home folder', skf13HomeEnv);
      assert(
        output.includes('Stay on Skill Forge 12:') && !output.includes('~/.claude/skills/bmod-skf') && !output.includes('bmad setup skf'),
        `BMAD v6 project, Skill Forge 13 in the home folder: ${command} says to stay on Skill Forge 12, not to update 13`,
        output,
      );
      // After the move to BMAD v7, install prints the home record's steps (13.0.0 here), not an add at this helper's
      // version: the advice names the generation, and this helper's version only in its pinned command.
      assert(
        output.includes('To move to Skill Forge 13 or later, upgrade the project to BMAD v7 first:') &&
          output.includes(`Then run npx bmad-module-skill-forge@${version} install again: it prints the Skill Forge steps from there`) &&
          !output.includes(`Skill Forge ${version} steps`),
        `BMAD v6 project, Skill Forge 13 in the home folder: ${command} names no Skill Forge version it may not move to`,
        output,
      );
    }
    // Skill Forge 12 as a custom module of BMAD v6's installer: staying on 12 means pinning that source to
    // v12.0.1, non-interactively (-y), with every other module the BMAD v6 manifest records in --modules, since
    // BMAD v6 removes an installed module --modules leaves out, and its IDEs in --tools. Not the Skill Forge 12
    // package, which leaves the source unpinned, so BMAD v6 would install Skill Forge 13 from it.
    const pin = 'npx bmad-method@6 install --custom-source https://github.com/armelhbobdad/bmad-module-skill-forge@v12.0.1';
    const v6Custom = await project('v6-custom-module', async (dir) => {
      await fs.outputFile(
        path.join(dir, '_bmad', '_config', 'manifest.yaml'),
        [
          'installation:',
          '  version: 6.12.4',
          'modules:',
          '  - name: core',
          '    source: built-in',
          '  - name: bmm',
          '    source: built-in',
          '  - name: tea',
          '    source: external',
          '  - name: skf',
          '    version: main',
          '    source: custom',
          '    repoUrl: https://github.com/armelhbobdad/bmad-module-skill-forge',
          '  - name: skill-forge',
          '    version: main',
          '    source: custom',
          'ides:',
          '  - claude-code',
          '  - cursor',
          '',
        ].join('\n'),
      );
      await fs.outputFile(path.join(dir, '_bmad', 'skf', 'config.yaml'), 'skills_output_folder: "{project-root}/skills"\n');
      await fs.outputFile(path.join(dir, '.claude', 'skills', 'skf-forger', 'SKILL.md'), '---\nname: skf-forger\n---\n');
    });
    for (const command of ['install', 'update']) {
      const output = await run(command, v6Custom, 'BMAD v6 custom module');
      assert(
        output.includes(`${pin} --modules bmm,tea --tools claude-code,cursor -y`) &&
          output.includes('stay on it by pinning that source to v12.0.1') &&
          output.includes('BMAD v6 removes an installed module it leaves out') &&
          output.includes('Quick Update, which skips --custom-source') &&
          !output.includes('npx bmad-module-skill-forge@12'),
        `BMAD v6 custom module: ${command} pins the source to v12.0.1 with -y, every other module and the IDEs, not the Skill Forge 12 package`,
        output,
      );
      // The warning that a later BMAD v6 run must keep Skill Forge selected is the docs' own (V6_KEEP_SKF), so the two
      // cannot drift (#1310).
      assert(
        V6_KEEP_SKF?.startsWith('Keep Skill Forge selected in every later BMAD v6 run') &&
          V6_KEEP_SKF.includes('or put skf in --modules') &&
          output.includes(V6_KEEP_SKF),
        `BMAD v6 custom module: ${command} gives the docs' warning that a later BMAD v6 run must keep Skill Forge selected`,
        `${V6_KEEP_SKF}\n${output}`,
      );
    }
    // A manifest that names no module but core and skf (or skill-forge): --modules core, which keeps the project as
    // it is, where -y with no --modules adds bmm (checked against bmad-method 6.12.4).
    const v6CustomCore = await project('v6-custom-module-core', async (dir) => {
      await fs.outputFile(
        path.join(dir, '_bmad', '_config', 'manifest.yaml'),
        'installation:\n  version: 6.12.4\nmodules:\n  - name: core\n  - name: skf\n    source: custom\n  - name: skill-forge\n' +
          '    source: custom\nides:\n  - claude-code\n',
      );
    });
    for (const command of ['install', 'update']) {
      const output = await run(command, v6CustomCore, 'BMAD v6 custom module, core and skf alone');
      assert(
        output.includes(`${pin} --modules core --tools claude-code -y`) &&
          output.includes('--modules is core alone') &&
          output.includes('without --modules, BMAD v6 would add bmm') &&
          !output.includes('<modules>') &&
          !output.includes('<tools>'),
        `BMAD v6 custom module, core and skf alone: ${command} pins the source with --modules core, not a placeholder`,
        output,
      );
    }
    // Custom modules installed from a local folder: BMAD v6 6.12.4 reinstalls one only when --custom-source names its
    // folder again (with --modules alone it fails partway through), so the pin adds each folder that is still there,
    // after Skill Forge's source. A folder that is gone stays out of the command, but BMAD v6 does not keep that module
    // as it is: named or not, the folder gives it no files, so it keeps the module's files but drops its
    // [modules.<code>] settings and its source record (checked against bmad-method 6.12.4). A note names the module
    // and its folder, and says to put the folder back or add where the module is now to --custom-source first.
    for (const [label, folderName] of [
      ['a local custom module', 'zzz-src'],
      ['a local custom module in a folder with a space', 'my modules'],
    ]) {
      const v6Local = await project(`v6-custom-module-${folderName.replaceAll(' ', '-')}`, async (dir) => {
        await fs.ensureDir(path.join(dir, folderName));
        await fs.ensureDir(path.join(dir, 'skf-src'));
        await fs.outputFile(
          path.join(dir, '_bmad', '_config', 'manifest.yaml'),
          [
            'installation:',
            '  version: 6.12.4',
            'modules:',
            '  - name: core',
            '  - name: bmm',
            '  - name: zzz',
            '    source: custom',
            `    localPath: ${JSON.stringify(path.join(dir, folderName))}`,
            '  - name: gone',
            '    source: custom',
            `    localPath: ${JSON.stringify(path.join(dir, 'gone-src'))}`,
            '  - name: skf',
            '    source: custom',
            `    localPath: ${JSON.stringify(path.join(dir, 'skf-src'))}`,
            'ides:',
            '  - claude-code',
            '',
          ].join('\n'),
        );
      });
      const sources = `https://github.com/armelhbobdad/bmad-module-skill-forge@v12.0.1,${path.join(v6Local, folderName)}`;
      const quoted = folderName.includes(' ') || sources.includes('\\') ? `"${sources}"` : sources;
      const output = await run('update', v6Local, `BMAD v6 custom module beside ${label}`);
      const command = output.split('\n').find((line) => line.includes('npx bmad-method@6 install')) ?? '';
      assert(
        output.includes(`npx bmad-method@6 install --custom-source ${quoted} --modules bmm,zzz,gone --tools claude-code -y`) &&
          !command.includes('gone-src') &&
          !output.includes('skf-src') &&
          output.includes('--custom-source also names the folder of each custom module'),
        `BMAD v6 custom module beside ${label}: the pin names that module's folder after Skill Forge's source, not a folder that is gone or Skill Forge's own`,
        output,
      );
      assert(
        output.includes(
          `_bmad/_config/manifest.yaml records gone as installed from the folder ${path.join(v6Local, 'gone-src')}, which is not on this machine.`,
        ) &&
          output.includes('put that folder back and run this helper again, which then adds it to --custom-source') &&
          output.includes('or add the folder where gone is now to --custom-source') &&
          output.includes("otherwise BMAD v6 keeps gone's files but drops its [modules.gone] settings and its source record") &&
          !output.includes('records zzz as installed') &&
          !output.includes('records skf as installed'),
        `BMAD v6 custom module beside ${label}: a note names the module whose folder is gone and its folder, and says what to do before the pin, or BMAD v6 drops its settings`,
        output,
      );
    }
    // Custom modules installed from a git source: BMAD v6 6.12.4 finds one's files in its cache on this machine
    // (~/.bmad/cache/custom-modules/<host>/<owner>/<repo>). With no clone there and --modules alone, it keeps the
    // module's files but drops its [modules.<code>] settings and its source record, so the pin adds that source, at the
    // ref the manifest records it pinned to, if any. With the clone there, the source stays out, so a module pinned on
    // this machine stays pinned (BMAD v6 re-clones a source given with another ref, or none).
    const v6Git = await project('v6-custom-module-git', async (dir) => {
      await fs.outputFile(
        path.join(dir, '_bmad', '_config', 'manifest.yaml'),
        [
          'installation:',
          '  version: 6.12.4',
          'modules:',
          '  - name: core',
          '    source: built-in',
          '  - name: bmm',
          '    source: built-in',
          '  - name: yyy',
          '    version: main',
          '    source: custom',
          '    repoUrl: https://github.com/example-invalid/yyy-module',
          '    channel: next',
          '  - name: vvv',
          '    version: v2.1.0',
          '    source: custom',
          '    repoUrl: https://git.example.com/team/vvv-module',
          '    channel: pinned',
          '  - name: www',
          '    version: main',
          '    source: custom',
          '    repoUrl: git@gitlab.example.com:group/sub/www-module.git',
          '    channel: next',
          '  - name: skf',
          '    version: main',
          '    source: custom',
          '    repoUrl: https://github.com/armelhbobdad/bmad-module-skill-forge',
          '    channel: next',
          'ides:',
          '  - claude-code',
          '',
        ].join('\n'),
      );
    });
    const cacheOf = (home, ...key) => path.join(home, '.bmad', 'cache', 'custom-modules', ...key);
    const gitHome = path.join(root, 'v6-git-home');
    await fs.ensureDir(cacheOf(gitHome, 'gitlab.example.com', 'group', 'sub', 'www-module', '.git'));
    const gitEnv = { ...env, HOME: gitHome, USERPROFILE: gitHome };
    const yyySource = 'https://github.com/example-invalid/yyy-module';
    const vvvSource = 'https://git.example.com/team/vvv-module@v2.1.0';
    const gitOutput = await run('update', v6Git, 'BMAD v6 custom module beside git custom modules', gitEnv);
    assert(
      gitOutput.includes(`${pin},${yyySource},${vvvSource} --modules bmm,yyy,vvv,www --tools claude-code -y`) &&
        gitOutput.includes(`--custom-source also names the git source of yyy, ${yyySource}: this machine has no clone of it`) &&
        gitOutput.includes(
          `--custom-source also names the git source of vvv at the ref _bmad/_config/manifest.yaml records, ${vvvSource}: this machine has no clone of it`,
        ) &&
        gitOutput.includes("BMAD v6 keeps yyy's files but drops its [modules.yyy] settings and its source record") &&
        gitOutput.includes('if you pinned yyy to a tag, add @<tag> to that source') &&
        !gitOutput.includes('if you pinned vvv') &&
        !gitOutput.includes('gitlab.example.com') &&
        !gitOutput.includes('git source of www'),
      'BMAD v6 custom module beside git custom modules: the pin adds the source of each one this machine has no clone of, at its recorded ref, and says why, not one whose clone is there',
      gitOutput,
    );
    const clonedHome = path.join(root, 'v6-git-home-cloned');
    for (const key of [
      ['github.com', 'example-invalid', 'yyy-module'],
      ['git.example.com', 'team', 'vvv-module'],
      ['gitlab.example.com', 'group', 'sub', 'www-module'],
    ]) {
      await fs.ensureDir(cacheOf(clonedHome, ...key, '.git'));
    }
    const cloned = await run('update', v6Git, 'BMAD v6 custom module beside git custom modules cloned here', {
      ...env,
      HOME: clonedHome,
      USERPROFILE: clonedHome,
    });
    assert(
      cloned.includes(`${pin} --modules bmm,yyy,vvv,www --tools claude-code -y`) && !cloned.includes('git source of'),
      'BMAD v6 custom module beside git custom modules cloned here: the pin leaves their sources out, so a module pinned on this machine stays pinned',
      cloned,
    );
    // A manifest that names no IDE: a --tools placeholder, which the shell refuses to run as it is, and what goes there.
    const v6CustomBare = await project('v6-custom-module-bare', async (dir) => {
      await fs.outputFile(
        path.join(dir, '_bmad', '_config', 'manifest.yaml'),
        'installation:\n  version: 6.12.4\nmodules:\n  - name: core\n  - name: skf\n    source: custom\n',
      );
    });
    const bare = await run('update', v6CustomBare, 'BMAD v6 custom module, no other module or IDE recorded');
    assert(
      bare.includes(`${pin} --modules core --tools <tools> -y`) && bare.includes('Put in --tools the IDEs the project uses'),
      'BMAD v6 custom module, no other module or IDE recorded: --modules core, and a --tools placeholder it says how to fill',
      bare,
    );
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

    // The update steps re-add Skill Forge at this package's version only over an older install.
    const OLDER = '13.0.0-alpha.1';
    const recordAt = async (dir, recordVersion) => {
      const record = path.join(dir, '.claude', 'skills', 'bmod-skf', 'bmod.toml');
      await fs.writeFile(record, (await fs.readFile(record, 'utf8')).replace('version = "13.0.0"', `version = "${recordVersion}"`));
    };
    const v13 = await project('v13', async (dir) => {
      await makeV13Project(dir, { v12: false });
      await recordAt(dir, OLDER);
    });
    for (const command of ['install', 'update']) {
      const output = await run(command, v13, 'Skill Forge 13 install');
      assert(
        output.includes(`Skill Forge ${OLDER} is`) &&
          output.includes('(.claude/skills/bmod-skf/bmod.toml)') &&
          inOrder(output, [skf, `${SKILLS} update`, 'bmad setup']) &&
          !output.includes('bmad migrate skf'),
        `Skill Forge 13 install: ${command} names the record and prints the update steps`,
        output,
      );
      // The skills CLI keeps an install pinned to a tag on it, so its update alone does nothing for one.
      assert(
        output.includes(`1. Add Skill Forge again at this version: ${skf} -p\n`) &&
          output.includes(`Installed from the default branch, not a tag? ${SKILLS} update updates it.`),
        `Skill Forge 13 install: ${command} leads with adding Skill Forge again at this version, the skills CLI's update as the option`,
        output,
      );
    }
    // Installed by the skills CLI, not set up yet: install and update print the steps left, not the update steps,
    // whatever the record's version (here this package's own). Migrate refuses until bmad setup skf has run.
    for (const [label, v12] of [
      ['Skill Forge 13 not set up', false],
      ['Skill Forge 13 not set up, beside 12', true],
    ]) {
      const notSetUp = await project(label.replaceAll(/\W+/g, '-'), async (dir) => {
        await makeV13Project(dir, { v12, setUp: false });
        await recordAt(dir, version);
      });
      for (const command of ['install', 'update']) {
        const output = await run(command, notSetUp, label);
        assert(
          output.includes(
            `Skill Forge ${version} is installed through the skills CLI (.claude/skills/bmod-skf/bmod.toml), and not set up yet.`,
          ) &&
            inOrder(output, [
              '1. Set it up',
              'bmad setup skf',
              ...(v12 ? ['Accept the defaults', 'bmad migrate skf'] : []),
              '/skf-init-forge',
            ]) &&
            !output.includes('npx skills') &&
            !output.includes('newer helper') &&
            !output.includes(skf) &&
            !output.includes(core) &&
            output.includes('bmad migrate skf') === v12,
          `${label}: ${command} prints setup${v12 ? ', then the migrate step,' : ''} and /skf-init-forge, and no update or install step`,
          output,
        );
      }
    }
    const both = await project('v13-and-v12', async (dir) => {
      await makeV13Project(dir);
      await recordAt(dir, OLDER);
    });
    const bothUpdate = await run('update', both, 'Skill Forge 13 beside 12');
    assert(
      inOrder(bothUpdate, [`${SKILLS} update`, 'bmad setup', 'bmad migrate skf']),
      'Skill Forge 13 beside 12: update ends with the migrate step',
      bothUpdate,
    );
    // Installed at this package's version or a newer one (npx can serve an older cached copy): adding Skill Forge
    // again at this version would update nothing or go back, so there is no re-add step. bmad setup, which the
    // re-add at a tag that put that version there needs, comes first, then migrate pinned to the installed version's
    // major, and a last line names a newer helper's update for a later release, never as a step.
    const tag = /^\d+\.\d+\.\d+-(alpha|beta|rc)\b/.exec(version)?.[1] ?? 'latest';
    for (const [label, recordVersion, why] of [
      ['newer', '99.0.0', `Skill Forge 99.0.0 is newer than this helper (${version})`],
      ['the same', version, `Skill Forge ${version} is this helper's own version`],
    ]) {
      for (const v12 of [false, true]) {
        const dir = await project(`v13-${label.replaceAll(/\W+/g, '-')}-${v12}`, async (dir) => {
          await makeV13Project(dir, { v12 });
          await recordAt(dir, recordVersion);
        });
        for (const command of ['install', 'update']) {
          const output = await run(command, dir, `Skill Forge 13 at ${label} version${v12 ? ', beside 12' : ''}`);
          const newerTag = recordVersion === version ? tag : 'latest';
          const what = `Skill Forge 13 at ${label} version${v12 ? ', beside 12' : ''}`;
          assert(
            !output.includes(skf) && !output.includes('Add Skill Forge again') && output.includes(why),
            `${what}: ${command} does not re-add this version, and says why`,
            output,
          );
          assert(
            inOrder(output, [
              `1. Apply Skill Forge ${recordVersion}: ask your agent to run bmad setup (Claude Code: /bmad setup)`,
              'Needed after adding Skill Forge again at a tag',
              ...(v12 ? ['2. Move the Skill Forge 12 files aside: ask your agent to run bmad migrate skf'] : []),
              `For a later release, run a newer helper's update: npx bmad-module-skill-forge@${newerTag} update`,
            ]) &&
              !/\d\. Run a newer helper/.test(output) &&
              output.includes('bmad migrate skf') === v12 &&
              (!v12 ||
                output.includes(
                  `Without an agent, run npx bmad-module-skill-forge@${recordVersion.split('.')[0]} migrate --dry-run, then the same with --yes, from the project folder.`,
                )),
            `${what}: ${command} leads with bmad setup${v12 ? ", then migrate at the installed version's major," : ''} and names a newer helper's update only for a later release`,
            output,
          );
        }
      }
    }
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
    // The leftovers are what migrate would move: every entry of _bmad/skf/ and each IDE shared/ folder, not only the detect signals.
    assert(
      ['_bmad/skf/VERSION', '_bmad/skf/knowledge/', '_bmad/skf/skf-forger/', '.claude/skills/shared/', '.cursor/skills/shared/'].every(
        (entry) => v12Status.leftovers.includes(entry),
      ) && !v12Status.leftovers.includes('.claude/skills/shared/scripts/skf-preflight.py'),
      "the fixture: the leftovers are migrate's moves (all of _bmad/skf/ but scripts/, each IDE shared/), each signal inside one not listed again",
      v12Status.leftovers.join(', '),
    );
    // An empty sidecar_path is no folder: status reads the default, not the project root.
    const emptySidecar = path.join(root, 'empty-sidecar');
    await fs.copy(FIXTURE, emptySidecar);
    const configFile = path.join(emptySidecar, '_bmad', 'skf', 'config.yaml');
    await fs.writeFile(
      configFile,
      (await fs.readFile(configFile, 'utf8')).replace('sidecar_path: _bmad/_memory/forger-sidecar', 'sidecar_path: ""'),
    );
    const emptySidecarStatus = await getStatus(emptySidecar);
    assert(
      emptySidecarStatus.sidecar.path === '_bmad/_memory/forger-sidecar' && emptySidecarStatus.tier === 'Forge',
      'an empty SKF 12 sidecar_path: status shows the default sidecar and its tier, not the project root',
      JSON.stringify(emptySidecarStatus.sidecar),
    );
    const v12Text = runCli(preload, ['status'], v12, envWithPath(noTools));
    assert(
      v12Text.status === 0 &&
        /State: +Skill Forge 12 or earlier \(npm installer\)\n/.test(v12Text.stdout) &&
        /\n {4}SKF 12: +v12\.0\.1, for claude-code, cursor\n/.test(v12Text.stdout) &&
        v12Text.stdout.includes('\n  Files of Skill Forge 12 or earlier\n') &&
        /\n {2}Tools\n/.test(v12Text.stdout),
      "the fixture: status says Skill Forge 12 or earlier (npm installer), SKF 12: v12.0.1, and prints the tool report from SKF 12's list",
      v12Text.output,
    );
    assert(
      v12Text.stdout.includes(`npx bmad-module-skill-forge@${PACKAGE_VERSION} install prints the steps to Skill Forge 13 or later`),
      'the fixture: status names this release in the install command it prints',
      v12Text.stdout,
    );
    // Skill Forge 10 and 11 left the same footprint, and knowledge/ beside shared/: status names the install by the
    // major it records, not "SKF 12", and lists each knowledge/ copy among the files migrate moves.
    const v10 = path.join(root, 'v10');
    await fs.copy(FIXTURE, v10);
    await addSkf10Knowledge(v10);
    const v10Status = await getStatus(v10);
    const v10Text = runCli(preload, ['status'], v10, envWithPath(noTools));
    assert(
      v10Status.kind === 'v12' &&
        v10Status.v12?.version === '10.0.0' &&
        v10Text.status === 0 &&
        /State: +Skill Forge 12 or earlier \(npm installer\)\n/.test(v10Text.stdout) &&
        /\n {4}SKF 10: +v10\.0\.0, for claude-code, cursor\n/.test(v10Text.stdout) &&
        !v10Text.stdout.includes('SKF 12:'),
      'a 10.0.0 install: status says Skill Forge 12 or earlier (npm installer) and SKF 10: v10.0.0, never SKF 12',
      v10Text.output,
    );
    assert(
      ['.claude/skills/knowledge/', '.cursor/skills/knowledge/'].every(
        (entry) => v10Status.leftovers.includes(entry) && v10Text.stdout.includes(`\n    ${entry}\n`),
      ) && !v10Status.leftovers.some((entry) => entry.endsWith('skf-knowledge-index.csv')),
      'a 10.0.0 install: status lists each IDE knowledge/ folder among the files migrate moves, its signal not again',
      v10Status.leftovers.join(', '),
    );
    // Skill Forge 12 added as a custom module of BMAD v6's installer, as BMAD 6.12 leaves it (no skf-manifest.yaml):
    // status says so, not "npm installer", and points to install, which prints the pin for it (#1315).
    const v6Custom = path.join(root, 'v6-custom-module');
    await fs.outputFile(
      path.join(v6Custom, '_bmad', '_config', 'manifest.yaml'),
      [
        'installation:',
        '  version: 6.12.4',
        'modules:',
        '  - name: core',
        '    source: built-in',
        '  - name: skf',
        '    version: main',
        '    source: custom',
        '    repoUrl: https://github.com/armelhbobdad/bmad-module-skill-forge',
        'ides:',
        '  - claude-code',
        '',
      ].join('\n'),
    );
    await fs.outputFile(path.join(v6Custom, '_bmad', 'skf', 'config.yaml'), 'sidecar_path: "{project-root}/{value}"\n');
    await fs.outputFile(path.join(v6Custom, '_bmad', 'skf', 'module-help.csv'), 'module,code\nskf,SF\n');
    await fs.outputFile(path.join(v6Custom, '.claude', 'skills', 'skf-forger', 'SKILL.md'), '---\nname: skf-forger\n---\n');
    const v6CustomStatus = await getStatus(v6Custom, { resolve: false });
    const v6CustomText = runCli(preload, ['status'], v6Custom, envWithPath(noTools));
    assert(
      v6CustomStatus.kind === 'v12' &&
        v6CustomStatus.state.v6Install?.customSkf === true &&
        v6CustomText.status === 0 &&
        /State: +Skill Forge 12 \(BMAD v6 custom module\)/.test(v6CustomText.stdout) &&
        /\n {4}Old SKF: +version unknown\n/.test(v6CustomText.stdout) &&
        !v6CustomText.stdout.includes('npm installer') &&
        v6CustomText.stdout.includes(`npx bmad-module-skill-forge@${PACKAGE_VERSION} install prints the steps to Skill Forge 13 or later`),
      'a BMAD v6 custom module: status says Skill Forge 12 (BMAD v6 custom module), not npm installer, and points to install',
      v6CustomText.output,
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

    // npx skills add installs into .agents/skills/ and, by default, links .claude/skills/<name> to each skill there,
    // the record included; a platform's skills folder can be a link to another's too. The record is one file: status
    // lists it once, under the path with no link in it. Two copies are two records.
    if (IS_WINDOWS) {
      console.log(`${colors.dim}  a linked record: skipped on Windows${colors.reset}`);
    } else {
      const linked = path.join(root, 'linked-record');
      await makeV13Project(linked, { v12: false, setUp: false });
      const claudeRecord = path.join(linked, '.claude', 'skills', 'bmod-skf');
      const agentsRecord = path.join(linked, '.agents', 'skills', 'bmod-skf');
      await fs.move(claudeRecord, agentsRecord);
      await fs.symlink(path.join('..', '..', '.agents', 'skills', 'bmod-skf'), claudeRecord);
      await fs.ensureDir(path.join(linked, '.windsurf'));
      await fs.symlink(path.join('..', '.claude', 'skills'), path.join(linked, '.windsurf', 'skills'));
      const recordPaths = async () => (await getStatus(linked, { resolve: false })).state.records.map((record) => record.path);
      const linkedText = runCli(preload, ['status'], linked, envWithPath(noTools));
      const recordLines = linkedText.stdout.split('\n').filter((line) => /^ {4}Record:/.test(line));
      assert(
        JSON.stringify(await recordPaths()) === '[".agents/skills/bmod-skf/bmod.toml"]' &&
          recordLines.length === 1 &&
          /Record: +\.agents\/skills\/bmod-skf\/bmod\.toml \(version 13\.0\.0\)$/.test(recordLines[0]),
        'a record the skills CLI linked: status lists it once, under .agents/skills/, the path with no link in it',
        linkedText.stdout,
      );
      // Every path has a link (the record lives outside the skills folders): the first one found, once.
      await fs.remove(claudeRecord);
      await fs.move(agentsRecord, path.join(linked, 'vendor', 'bmod-skf'));
      await fs.symlink(path.join('..', '..', 'vendor', 'bmod-skf'), claudeRecord);
      assert(
        JSON.stringify(await recordPaths()) === '[".claude/skills/bmod-skf/bmod.toml"]',
        'a record reached only through links: status lists it once, under the first path found',
        JSON.stringify(await recordPaths()),
      );
      await fs.remove(claudeRecord);
      await fs.copy(path.join(linked, 'vendor', 'bmod-skf'), claudeRecord);
      await fs.copy(path.join(linked, 'vendor', 'bmod-skf'), agentsRecord);
      assert(
        JSON.stringify((await recordPaths()).toSorted()) === '[".agents/skills/bmod-skf/bmod.toml",".claude/skills/bmod-skf/bmod.toml"]',
        'two copies of the record: status lists both, and the linked skills folder neither again',
        JSON.stringify(await recordPaths()),
      );
    }

    // "bmad setup skf" is the next step only for Skill Forge 13 in a BMAD v7 project. BMAD v6's custom-module installer
    // wrote [modules.skf] for Skill Forge 12: in a BMAD v6 project, with Skill Forge 13 installed for the user or not,
    // status points to install (BMAD v7 first, or stay on 12); in a BMAD v7 project without Skill Forge 13, to installing it.
    const v6Home = path.join(root, 'v6-home');
    await fs.outputFile(path.join(v6Home, '.claude', 'skills', 'bmod-skf', 'bmod.toml'), BMOD_SKF_RECORD);
    for (const [label, v7, home] of [
      ['BMAD v6, no Skill Forge 13', false, null],
      ['BMAD v6, Skill Forge 13 in the home folder', false, v6Home],
      ['BMAD v7, no Skill Forge 13', true, null],
    ]) {
      const dir = path.join(root, label.replaceAll(/\W+/g, '-'));
      await fs.outputFile(path.join(dir, '_bmad', '_config', 'manifest.yaml'), 'installation:\n  version: 6.12.0\n');
      await fs.outputFile(
        path.join(dir, '_bmad', 'config.toml'),
        '[modules.skf]\nsidecar_path = "{project-root}/{value}"\nskills_output_folder = "{project-root}/skills"\n',
      );
      await fs.outputFile(path.join(dir, '_bmad', 'skf', 'config.yaml'), 'sidecar_path: "{project-root}/{value}"\n');
      await fs.outputFile(path.join(dir, '.claude', 'skills', 'skf-forger', 'SKILL.md'), '---\nname: skf-forger\n---\n');
      if (v7) await fs.outputFile(path.join(dir, '.claude', 'skills', 'bmod-core-tools', 'bmod.toml'), '[bmod]\ncode = "core-tools"\n');
      const env = { ...envWithPath(noTools), ...(home ? { HOME: home, USERPROFILE: home } : {}) };
      const run = runCli(preload, ['status'], dir, env);
      const install = `npx bmad-module-skill-forge@${PACKAGE_VERSION} install prints the steps`;
      assert(
        run.status === 0 &&
          run.stdout.includes('not set up') &&
          !run.stdout.includes('bmad setup skf') &&
          run.stdout.includes(
            v7 ? `install Skill Forge 13 or later first: ${install}` : `Skill Forge 13 or later needs BMAD v7: ${install}`,
          ),
        `${label}: status does not say to run bmad setup skf, it points to install`,
        run.stdout,
      );
    }

    // Between npx skills add and bmad setup skf: no _bmad/ yet, so the tool list is the record's own copy.
    const { installedRequirements } = require('../tools/cli/lib/tool-check');
    const added = path.join(root, 'added-only');
    const recordList = path.join(added, '.claude', 'skills', 'bmod-skf', 'scripts', 'shared', 'tool-requirements.yaml');
    await fs.outputFile(path.join(added, '.claude', 'skills', 'bmod-skf', 'bmod.toml'), BMOD_SKF_RECORD);
    await fs.copy(TOOL_LIST, recordList);
    assert(
      installedRequirements(added, { homeDir: null }) === recordList,
      "added, not set up: the tool list is the record's copy in the skills folder",
      String(installedRequirements(added, { homeDir: null })),
    );
    const addedText = runCli(preload, ['status'], added, envWithPath(noTools));
    assert(
      /\n {2}Tools\n/.test(addedText.stdout) && !addedText.stdout.includes('Tools: not checked'),
      "added, not set up: status prints the tool report from the record's list",
      addedText.stdout,
    );
    // Installed for the user (npx skills add -g): the home folder's record.
    const globalOnly = path.join(root, 'global-only');
    await fs.ensureDir(globalOnly);
    const globalHome = path.join(root, 'global-home');
    const homeList = path.join(globalHome, '.agents', 'skills', 'bmod-skf', 'scripts', 'shared', 'tool-requirements.yaml');
    await fs.outputFile(path.join(globalHome, '.agents', 'skills', 'bmod-skf', 'bmod.toml'), BMOD_SKF_RECORD);
    await fs.copy(TOOL_LIST, homeList);
    assert(
      installedRequirements(globalOnly, { homeDir: globalHome }) === homeList,
      "installed in the home folder: the tool list is that record's copy",
      String(installedRequirements(globalOnly, { homeDir: globalHome })),
    );
    // A copy without its bmod.toml is no record's; once set up, _bmad/skf/scripts/ comes first.
    await fs.remove(path.join(globalHome, '.agents', 'skills', 'bmod-skf', 'bmod.toml'));
    assert(installedRequirements(globalOnly, { homeDir: globalHome }) === null, 'a bmod-skf/ folder without bmod.toml gives no tool list');
    assert(
      installedRequirements(notSetUp, { homeDir: null }) ===
        path.join(notSetUp, '_bmad', 'skf', 'scripts', 'shared', 'tool-requirements.yaml'),
      "set up: _bmad/skf/scripts/shared/ comes before the record's copy",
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
        bothText.stdout.includes(`Move them into a backup: ${MIGRATE_BY_HAND}`),
        'Skill Forge 13 beside 12: status gives the one migrate command, pinned to this release',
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
        text.status === 1 &&
          [says].flat().every((part) => text.output.includes(part)) &&
          text.output.includes('Nothing was changed.') &&
          !/\n\s+at /.test(text.output),
        `${label}: migrate says why and that nothing was changed, with no stack trace`,
        text.output,
      );
      const after = await projectSnapshot(dir);
      assert(JSON.stringify(after) === JSON.stringify(before), `${label}: nothing in the project changes`, snapshotChanges(before, after));
    };

    await refuses('the fixture alone', (dir) => fs.copy(FIXTURE, dir), {
      reason: 'not-set-up',
      says: 'config resolver _bmad/scripts/resolve_config.py, which bmad setup installs, is missing. Ask the bmad skill to run "bmad setup skf" first',
    });
    // BMAD v6, checked before setup: the bmad skill named by the not-set-up advice does not exist there.
    await refuses(
      'a BMAD v6 project',
      async (dir) => {
        await fs.copy(FIXTURE, dir);
        await fs.outputFile(path.join(dir, '_bmad', '_config', 'manifest.yaml'), 'installation:\n  version: 6.12.0\n');
        // A v6.12 install has resolve_config.py and may hold [modules.skf]: the v6 check comes first all the same.
        await fs.outputFile(path.join(dir, '_bmad', 'scripts', 'resolve_config.py'), STUB_RESOLVER);
        await fs.outputFile(path.join(dir, '_bmad', 'config.toml'), SETUP_CONFIG);
      },
      {
        reason: 'bmad-v6',
        says: [
          'Stay on Skill Forge 12 ("npx bmad-module-skill-forge@12 update"), or move the project to BMAD v7 first',
          `Then "npx bmad-module-skill-forge@${PACKAGE_VERSION} install" prints the Skill Forge steps from there.`,
        ],
      },
    );
    // A Skill Forge 12 custom module of BMAD v6's installer: the refusal says to pin that source, with -y and the
    // project's other modules and IDEs.
    await refuses(
      'a BMAD v6 project with Skill Forge 12 as a custom module',
      async (dir) => {
        await fs.copy(FIXTURE, dir);
        await fs.outputFile(
          path.join(dir, '_bmad', '_config', 'manifest.yaml'),
          'installation:\n  version: 6.12.4\nmodules:\n  - name: core\n  - name: bmm\n  - name: skf\n    source: custom\nides:\n  - claude-code\n',
        );
      },
      {
        reason: 'bmad-v6',
        says:
          'Stay on Skill Forge 12 by pinning its BMAD v6 custom source to v12.0.1: "npx bmad-method@6 install --custom-source ' +
          'https://github.com/armelhbobdad/bmad-module-skill-forge@v12.0.1 --modules bmm --tools claude-code -y"',
      },
    );
    // BMAD v6's custom-module installer writes [modules.skf] for Skill Forge 12: that table is no setup.
    await refuses('a BMAD v6 custom-module table, before bmad setup skf', (dir) => makeV6CustomModuleProject(dir), {
      reason: 'not-set-up',
      says: '_bmad/skf/scripts/skf-preflight.py, which bmad setup skf installs, is missing',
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
      // [modules.skf] with only the record's defaults: bmad setup skf did not write it (skf-preflight.py's rule).
      await refuses(
        'a [modules.skf] with no setup answer',
        async (dir) => {
          await makeV13Project(dir, { setUp: false });
          await fs.outputFile(path.join(dir, '_bmad', 'config.toml'), '[modules.skf]\nhealth_check_repo = "acme-org/skf-fork"\n');
        },
        { reason: 'not-set-up', says: '[modules.skf] holds none of the answers bmad setup skf writes' },
      );
      // TOML allows a table header once: the layer does not parse, so nothing is planned.
      await refuses(
        'a [modules.skf] header written twice',
        async (dir) => {
          await makeV13Project(dir);
          await fs.outputFile(
            path.join(dir, '_bmad', 'custom', 'config.toml'),
            '[modules.skf]\nhealth_check_repo = "a/b"\n\n[modules.skf]\nides = ["cursor"]\n',
          );
        },
        { reason: 'bad-config', says: '_bmad/custom/config.toml is not valid TOML' },
      );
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
        json.status === 1 && migrateJson(json)?.status === 'needs-yes' && migrateJson(json)?.backup === '.skf-v12-backup-<YYYYMMDD-HHMM>',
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
      dryText.stdout.includes('Backup folder: .skf-v12-backup-<YYYYMMDD-HHMM>/ (named for the minute the plan is applied;') &&
        dryText.stdout.includes('Move into .skf-v12-backup-<YYYYMMDD-HHMM>/ (same path inside it):') &&
        dryText.stdout.includes('skills_output_folder = "{project-root}/compiled-skills"') &&
        dryText.stdout.includes('Dry run: nothing was changed.'),
      'dry run: prints the backup folder as the pattern the apply stamps, the restores and that nothing was changed',
      dryText.stdout,
    );
    // The stamp is the minute of the run, so a name a dry run printed is not the one a later --yes makes.
    assert(
      !/\.skf-v12-backup-\d{8}/.test(dryText.stdout),
      'dry run: no stamped backup name, which the apply would not use',
      dryText.stdout,
    );
    const dry = migrateJson(runCli(preload, ['migrate', '--dry-run', '--json'], project));
    assert(dry?.status === 'planned' && dry?.dry_run === true, 'dry run --json: status planned', JSON.stringify(dry));
    assert(dry?.backup === '.skf-v12-backup-<YYYYMMDD-HHMM>', 'dry run --json: backup is the pattern', JSON.stringify(dry?.backup));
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
      JSON.stringify(dry?.agents_left) === JSON.stringify([{ ide: 'cursor', name: 'Cursor', folder: '.cursor/skills' }]),
      'dry run --json: Cursor is named as left with no Skill Forge 13 skills',
      JSON.stringify(dry?.agents_left),
    );
    await checkUniversalFolder(root, preload);
    // The command that adds Skill Forge 13 for those IDEs names the installed record's version, the project's before
    // the home folder's, not this helper's: npx can run another helper than the release installed (#1315).
    const recorded = path.join(root, 'recorded');
    await makeV13Project(recorded);
    const recordFile = path.join(recorded, '.claude', 'skills', 'bmod-skf', 'bmod.toml');
    const setRecord = async (text) =>
      fs.writeFile(
        recordFile,
        (await fs.readFile(path.join(project, '.claude', 'skills', 'bmod-skf', 'bmod.toml'), 'utf8')).replace('version = "13.0.0"', text),
      );
    const recordHome = path.join(root, 'record-home');
    await fs.outputFile(
      path.join(recordHome, '.claude', 'skills', 'bmod-skf', 'bmod.toml'),
      BMOD_SKF_RECORD.replace('version = "13.0.0"', 'version = "13.0.9"'),
    );
    const homeEnv = { ...process.env, HOME: recordHome, USERPROFILE: recordHome };
    const addFor = (version) =>
      `Run ${SKILLS} add "armelhbobdad/bmad-module-skill-forge#v${version}" --skill "*" -p from the project folder to install Skill Forge ${version} for Cursor.`;
    await setRecord('version = "13.0.7"');
    const recordedText = runCli(preload, ['migrate', '--dry-run'], recorded, homeEnv);
    assert(
      recordedText.status === 0 && recordedText.stdout.includes(addFor('13.0.7')),
      "an IDE left without Skill Forge 13: the command names the project record's version, before the home folder's",
      recordedText.stdout,
    );
    await fs.remove(path.join(recorded, '.claude', 'skills', 'bmod-skf'));
    const homeText = runCli(preload, ['migrate', '--dry-run'], recorded, homeEnv);
    assert(
      homeText.status === 0 && homeText.stdout.includes(addFor('13.0.9')),
      "an IDE left without Skill Forge 13, the record in the home folder alone: the command names that record's version",
      homeText.stdout,
    );
    await fs.ensureDir(path.dirname(recordFile));
    await setRecord('version = "13.0.7 && echo nope"');
    const oddText = runCli(preload, ['migrate', '--dry-run'], recorded);
    assert(
      oddText.status === 0 && oddText.stdout.includes(addFor(PACKAGE_VERSION)) && !oddText.stdout.includes('echo nope'),
      "an IDE left without Skill Forge 13, a record version that is no version: the command names this helper's version",
      oddText.stdout,
    );
    // That command installs, so what install says of the security review and of the Node version comes under it.
    const noted = (output) => output.split(reviewNote().join('\n').replaceAll(TERMINAL_ESCAPES, '')).length - 1;
    assert(
      noted(oddText.stdout) === 1 &&
        oddText.stdout.indexOf('Before you answer the skills CLI:') > oddText.stdout.indexOf(addFor(PACKAGE_VERSION)),
      'an IDE left without Skill Forge 13: the note on the security review comes under the command',
      oddText.stdout,
    );
    // Both runs report a Node of their own, so the check holds on whichever one runs the suite.
    const onNode = async (node) => {
      const reports = path.join(root, `node-${node}.js`);
      await fs.writeFile(
        reports,
        `require('./fake-registry.js');\nObject.defineProperty(process, 'versions', { value: { ...process.versions, node: '${node}' } });\n`,
      );
      return runCli(reports, ['migrate', '--dry-run'], recorded);
    };
    const needs =
      'The skills CLI needs Node.js 22.20.0 or later, and this is Node.js 22.12.0: update Node.js before you run its commands.\n';
    const oldText = await onNode('22.12.0');
    const newText = await onNode('22.20.0');
    assert(
      oldText.status === 0 && oldText.stdout.split(needs).length === 2 && oldText.stdout.replace(needs, '') === newText.stdout,
      'an IDE left without Skill Forge 13, on a Node older than the skills CLI needs: one line says so, and nothing else changes',
      oldText.stdout,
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
    // status lists the Skill Forge 12 files a migration would move: exactly the dry run's moves.
    const { getStatus } = require('../tools/cli/commands/status');
    const statusBefore = await getStatus(project, { resolve: false });
    assert(
      JSON.stringify(statusBefore.leftovers.map((entry) => entry.replace(/\/$/, '')).toSorted()) ===
        JSON.stringify(expectedMoves.toSorted()),
      "status lists exactly the dry run's moves as the Skill Forge 12 files",
      statusBefore.leftovers.join(', '),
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
      backups.length === 1 && backups[0] === result?.backup && /^\.skf-v12-backup-\d{8}-\d{4}$/.test(backups[0]),
      'real run: one backup folder, stamped, the one the result names',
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
      statusAfter.stdout.includes('Skill Forge 13 or later (skills CLI)') && !statusAfter.stdout.includes('Skill Forge 12 files'),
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

  const { listOf, normalized, plainTrue, v13Value, withModuleKeys } = require('../tools/cli/lib/migrate');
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
  // The comment over a table migrate adds names what it wrote: a default in place of a value SKF 13 cannot use is no
  // restored Skill Forge 12 setting (#1315).
  const by = `by npx bmad-module-skill-forge migrate (${date}).`;
  for (const [label, sources, expected] of [
    ['Skill Forge 12 values only', ['v12', 'v12'], `# Skill Forge 12 values restored ${by}`],
    ['defaults only', ['default'], `# Values Skill Forge 13 or later cannot use replaced with its defaults ${by}`],
    [
      'both',
      ['v12', 'default'],
      `# Skill Forge 12 values restored, and values Skill Forge 13 or later cannot use replaced with its defaults, ${by}`,
    ],
  ]) {
    const entries = sources.map((source, index) => [index === 0 ? 'sidecar_path' : 'health_check_repo', 'x', source]);
    const written = withModuleKeys(null, entries, { hasTable: false, date });
    assert(written?.startsWith(`${expected}\n[modules.skf]\n`), `withModuleKeys, ${label}: the comment says what was written`, written);
  }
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
      v13Value('health_check_autosubmit', true) === true &&
      v13Value('health_check_autosubmit', 'true') === false &&
      v13Value('health_check_autosubmit', 'yes') === false &&
      v13Value('health_check_repo', ' a/b ') === 'a/b' &&
      JSON.stringify(v13Value('ides', ['claude-code', ' cursor '])) === '["claude-code","cursor"]' &&
      JSON.stringify(v13Value('ides', 'cursor')) === '["cursor"]',
    'v13Value writes folders the SKF 13 way and booleans as true only for the boolean true',
  );
  // As skf-preflight.py's _ides reads it: one comma-separated string is a list.
  assert(
    JSON.stringify(listOf('claude-code, cursor')) === '["claude-code","cursor"]' &&
      JSON.stringify(listOf(['claude-code', 3, ' '])) === '["claude-code"]' &&
      JSON.stringify(listOf(null)) === '[]',
    'listOf splits a comma-separated string and keeps only non-empty strings, as preflight does',
  );
  // SKF 12's health check counted only a plain, lowercase true as on.
  for (const [line, on] of [
    ['health_check_autosubmit: true', true],
    ['health_check_autosubmit: true  # on', true],
    ["'health_check_autosubmit': true", true],
    ['health_check_autosubmit: True', false],
    ['health_check_autosubmit: TRUE', false],
    ['health_check_autosubmit: "true"', false],
    ["health_check_autosubmit: 'true'", false],
    ['health_check_autosubmit: yes', false],
    ['  health_check_autosubmit: true', false],
    ['health_check_autosubmit: true\nhealth_check_autosubmit: false', false],
    ['health_check_autosubmit: false\nhealth_check_autosubmit: true', true],
  ]) {
    assert(plainTrue(`user_name: x\n${line}\n`, 'health_check_autosubmit') === on, `plainTrue reads ${JSON.stringify(line)} as ${on}`);
  }
  assert(
    normalized(root, 'skills_output_folder', 'skills') === normalized(root, 'skills_output_folder', '{project-root}/skills') &&
      normalized(root, 'health_check_autosubmit', 'false') === false &&
      normalized(root, 'health_check_repo', null) === '' &&
      normalized(root, 'ides', null) === '[]' &&
      normalized(root, 'ides', ['a', 'b']) === normalized(root, 'ides', ['b', 'a', 'a']) &&
      normalized(root, 'ides', 'a, b') === normalized(root, 'ides', ['a', 'b']) &&
      normalized(root, 'health_check_autosubmit', 'true') === false,
    'normalized compares a folder by where it resolves, an empty repo as off, a list as a set, and only the boolean true as on',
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
    // A .gitignore that is not UTF-8 keeps every byte: the line is appended, nothing is decoded.
    const latin = path.join(tmp, 'latin1');
    await makeV13Project(latin);
    const latinBytes = Buffer.from('# caf\u00E9 notes\nnode_modules/', 'latin1');
    await fs.writeFile(path.join(latin, '.gitignore'), latinBytes);
    const latinRun = runCli(preload, ['migrate', '--yes', '--json'], latin);
    assert(
      latinRun.status === 0 &&
        Buffer.compare(
          await fs.readFile(path.join(latin, '.gitignore')),
          Buffer.concat([latinBytes, Buffer.from('\n_bmad/_memory/\n')]),
        ) === 0,
      'a Latin-1 .gitignore: its bytes stay as they were, and _bmad/_memory/ is appended on a line of its own',
      latinRun.output,
    );

    // The autosubmit spellings: only a plain true was on in SKF 12, so only it is restored as true.
    for (const [spelling, restored] of [
      ['true', true],
      ['True', false],
      ['TRUE', false],
      ['"true"', false],
    ]) {
      const dir = path.join(tmp, `autosubmit-${spelling.replaceAll(/\W/g, '') || 'q'}-${restored}`);
      await makeV13Project(dir);
      const file = path.join(dir, '_bmad', 'skf', 'config.yaml');
      await fs.writeFile(
        file,
        (await fs.readFile(file, 'utf8')).replace('health_check_autosubmit: true', `health_check_autosubmit: ${spelling}`),
      );
      const plan = migrateJson(runCli(preload, ['migrate', '--dry-run', '--json'], dir));
      const restore = plan?.restores.find((entry) => entry.key === 'health_check_autosubmit');
      assert(
        restored ? restore?.value === true : restore === undefined,
        `health_check_autosubmit: ${spelling}: ${restored ? 'restored as true' : 'not restored, SKF 12 read it as off'}`,
        JSON.stringify(plan?.restores),
      );
    }

    // ides as a comma-separated string, and empty or unfilled folder values.
    const odd = path.join(tmp, 'odd-values');
    await makeV13Project(odd);
    const oddFile = path.join(odd, '_bmad', 'skf', 'config.yaml');
    await fs.writeFile(
      oddFile,
      (await fs.readFile(oddFile, 'utf8'))
        .replace('ides:\n  - claude-code\n  - cursor\n', 'ides: "claude-code, cursor"\n')
        .replace('sidecar_path: _bmad/_memory/forger-sidecar', 'sidecar_path: ""')
        .replace('forge_data_folder: forge-data', 'forge_data_folder: "{project-root}/{value}"'),
    );
    const oddPlan = migrateJson(runCli(preload, ['migrate', '--dry-run', '--json'], odd));
    const oddRestores = Object.fromEntries(oddPlan?.restores.map((entry) => [entry.key, entry.value]) ?? []);
    assert(
      JSON.stringify(oddRestores.ides) === '["claude-code","cursor"]',
      'ides: "claude-code, cursor" is restored as the two-item list preflight reads',
      JSON.stringify(oddPlan?.restores),
    );
    assert(
      !('sidecar_path' in oddRestores) && oddPlan?.notes.some((note) => note.startsWith('sidecar_path is empty')),
      'an empty SKF 12 sidecar_path is not restored, with a note',
      JSON.stringify(oddPlan),
    );
    assert(
      !('forge_data_folder' in oddRestores) &&
        oddPlan?.notes.some(
          (note) => note.startsWith('forge_data_folder in Skill Forge 12') && note.includes('a value Skill Forge 13 or later cannot use'),
        ),
      'an SKF 12 folder holding the unfilled {value} template is not restored, with a note',
      JSON.stringify(oddPlan),
    );

    // _bmad/config.toml holds a list (a hand edit): BMAD appends lists, so only the missing items are written.
    const listed = path.join(tmp, 'listed');
    await makeV13Project(listed);
    await fs.appendFile(path.join(listed, '_bmad', 'config.toml'), 'ides = ["claude-code"]\n');
    const listedPlan = migrateJson(runCli(preload, ['migrate', '--dry-run', '--json'], listed));
    const idesRestore = listedPlan?.restores.find((entry) => entry.key === 'ides');
    assert(
      JSON.stringify(idesRestore?.value) === '["cursor"]',
      'ides over a list in _bmad/config.toml: the restore writes only the item it lacks',
      JSON.stringify(listedPlan?.restores),
    );
    const listedRun = migrateJson(runCli(preload, ['migrate', '--yes', '--json'], listed));
    assert(
      listedRun?.status === 'migrated' && JSON.stringify(listedRun.effective?.ides) === '["claude-code","cursor"]',
      "ides over a list: the migration reads back the SKF 12 list, appended as BMAD 7.2.1's resolver appends",
      JSON.stringify(listedRun),
    );
    // An SKF 12 list without the default: the default stays in the result, and a note says so.
    const narrow = path.join(tmp, 'narrow');
    await makeV13Project(narrow);
    await fs.appendFile(path.join(narrow, '_bmad', 'config.toml'), 'ides = ["claude-code"]\n');
    const narrowFile = path.join(narrow, '_bmad', 'skf', 'config.yaml');
    await fs.writeFile(narrowFile, (await fs.readFile(narrowFile, 'utf8')).replace('  - claude-code\n', ''));
    const narrowRun = migrateJson(runCli(preload, ['migrate', '--yes', '--json'], narrow));
    assert(
      narrowRun?.status === 'migrated' &&
        JSON.stringify(narrowRun.effective?.ides) === '["claude-code","cursor"]' &&
        narrowRun.notes.some((note) => note.startsWith('ides will read ["claude-code","cursor"]')),
      'an SKF 12 list without the default, over a list: the result keeps the default, and a note names the list it reads',
      JSON.stringify(narrowRun),
    );

    // _bmad/custom/config.toml, the layer migrate writes, holds ides itself, over the string bmad setup seeds into
    // _bmad/config.toml: its line is replaced, so it keeps its own items and the missing ones follow.
    const customList = path.join(tmp, 'custom-list');
    await makeV13Project(customList);
    await fs.appendFile(path.join(customList, '_bmad', 'config.toml'), 'ides = "claude-code"\n');
    const customListFile = path.join(customList, '_bmad', 'custom', 'config.toml');
    await fs.outputFile(customListFile, '[modules.skf]\nides = ["claude-code"]\n');
    const customListPlan = migrateJson(runCli(preload, ['migrate', '--dry-run', '--json'], customList));
    assert(
      JSON.stringify(customListPlan?.restores.find((entry) => entry.key === 'ides')?.value) === '["claude-code","cursor"]',
      'ides in the custom layer: the restore writes the items that layer holds, then the missing one',
      JSON.stringify(customListPlan?.restores),
    );
    const customListRun = migrateJson(runCli(preload, ['migrate', '--yes', '--json'], customList));
    assert(
      customListRun?.status === 'migrated' &&
        JSON.stringify(customListRun.effective?.ides) === '["claude-code","cursor"]' &&
        (await fs.readFile(customListFile, 'utf8')).includes('\nides = ["claude-code", "cursor"]\n'),
      'ides in the custom layer: the migration reads back the SKF 12 list, the custom line holding both items',
      JSON.stringify(customListRun),
    );
    const customListAgain = migrateJson(runCli(preload, ['migrate', '--dry-run', '--json'], customList));
    assert(
      customListAgain?.status === 'nothing-to-do',
      'ides in the custom layer: a second run has nothing to do',
      JSON.stringify(customListAgain),
    );
    // The same list over several lines: migrate does not edit it, and the line it says to write keeps the custom item.
    const customLines = path.join(tmp, 'custom-lines');
    await makeV13Project(customLines);
    await fs.appendFile(path.join(customLines, '_bmad', 'config.toml'), 'ides = "claude-code"\n');
    await fs.outputFile(path.join(customLines, '_bmad', 'custom', 'config.toml'), '[modules.skf]\nides = [\n  "claude-code",\n]\n');
    const customLinesRun = migrateJson(runCli(preload, ['migrate', '--yes', '--json'], customLines));
    assert(
      customLinesRun?.status === 'failed' && customLinesRun.message.includes('\n  ides = ["claude-code", "cursor"]'),
      'ides over several lines in the custom layer: the hand edit it asks for keeps the custom item',
      JSON.stringify(customLinesRun),
    );

    // The same through BMAD 7.2.1's own resolver (test/fixtures/bmad-v7) in place of the stand-in, and what
    // skf-preflight.py, and so every workflow, then reads. `layers`: ides in _bmad/config.toml, _bmad/custom/config.toml
    // and _bmad/custom/config.user.toml; Skill Forge 12 had claude-code and cursor unless `old` says otherwise (#1315).
    for (const { label, layers, old = null, wrote, reads, note = null } of [
      { label: 'a list in _bmad/config.toml', layers: ['["claude-code"]'], wrote: '["cursor"]', reads: ['claude-code', 'cursor'] },
      {
        label: 'a list in _bmad/config.toml the Skill Forge 12 list lacks',
        layers: ['["claude-code"]'],
        old: ['cursor'],
        wrote: '["cursor"]',
        reads: ['claude-code', 'cursor'],
        note: 'ides will read ["claude-code","cursor"], not the Skill Forge 12 list ["cursor"]',
      },
      {
        label: 'a list in _bmad/config.toml the user chose',
        layers: ['["windsurf"]'],
        wrote: null,
        reads: ['windsurf'],
        note: 'modules.skf.ides is ["windsurf"], not the default',
      },
      {
        label: 'a list in _bmad/custom/config.toml over the string bmad setup writes',
        layers: ['"claude-code"', '["claude-code"]'],
        wrote: '["claude-code", "cursor"]',
        reads: ['claude-code', 'cursor'],
      },
      {
        label: 'a list in _bmad/custom/config.user.toml',
        layers: ['"claude-code"', null, '["claude-code"]'],
        wrote: '["cursor"]',
        reads: ['cursor', 'claude-code'],
      },
    ]) {
      const dir = path.join(tmp, `real-${label.replaceAll(/\W+/g, '-')}`);
      await makeV13Project(dir);
      for (const name of ['resolve_config.py', 'config_utils.py'])
        await fs.copy(path.join(__dirname, 'fixtures', 'bmad-v7', name), path.join(dir, '_bmad', 'scripts', name));
      const [base, custom, personal] = layers;
      await fs.appendFile(path.join(dir, '_bmad', 'config.toml'), `ides = ${base}\n`);
      const customFile = path.join(dir, '_bmad', 'custom', 'config.toml');
      if (custom) await fs.outputFile(customFile, `[modules.skf]\nides = ${custom}\n`);
      if (personal) await fs.outputFile(path.join(dir, '_bmad', 'custom', 'config.user.toml'), `[modules.skf]\nides = ${personal}\n`);
      if (old) {
        const file = path.join(dir, '_bmad', 'skf', 'config.yaml');
        const text = await fs.readFile(file, 'utf8');
        await fs.writeFile(
          file,
          text.replace('ides:\n  - claude-code\n  - cursor\n', `ides:\n${old.map((ide) => `  - ${ide}\n`).join('')}`),
        );
      }
      const run = migrateJson(runCli(preload, ['migrate', '--yes', '--json'], dir));
      const line = /^ides = (.*)$/m.exec(await fs.readFile(customFile, 'utf8'))?.[1] ?? null;
      const [python, ...lead] = PYTHON;
      const check = spawnSync(
        python,
        [...lead, path.join(dir, '_bmad', 'skf', 'scripts', 'skf-preflight.py'), '--project-root', dir, '--config-only'],
        { encoding: 'utf8' },
      );
      const read = migrateJson(check)?.config?.ides;
      assert(
        run?.status === 'migrated' &&
          line === wrote &&
          JSON.stringify(read) === JSON.stringify(reads) &&
          (note ? run.notes.some((entry) => entry.startsWith(note)) : !run.notes.some((entry) => /\bides\b/.test(entry))),
        `BMAD's own resolver, ${label}: migrate writes ${wrote ?? 'no ides'}, and SKF's preflight reads ${reads.join(' and ')}`,
        `${line} ${JSON.stringify(read)} ${JSON.stringify(run)} ${check.stderr}`,
      );
    }

    // _bmad/custom/config.user.toml sets a key to the default outright, ides as the string the docs give: nothing
    // migrate writes below it would read back, so the value is the user's and the rest of the migration goes on (#1315).
    const personalDefaults = path.join(tmp, 'personal-defaults');
    await makeV13Project(personalDefaults);
    for (const name of ['resolve_config.py', 'config_utils.py'])
      await fs.copy(path.join(__dirname, 'fixtures', 'bmad-v7', name), path.join(personalDefaults, '_bmad', 'scripts', name));
    const personalToml = '[modules.skf]\nhealth_check_autosubmit = false\nides = "claude-code"\n';
    const personalFile = path.join(personalDefaults, '_bmad', 'custom', 'config.user.toml');
    await fs.outputFile(personalFile, personalToml);
    const personalRun = migrateJson(runCli(preload, ['migrate', '--yes', '--json'], personalDefaults));
    const personalNote = (key, value, old) =>
      `modules.skf.${key} is ${value} in _bmad/custom/config.user.toml, which overrides the file migrate writes, so the Skill Forge 12 value ${old} is not restored.`;
    assert(
      personalRun?.status === 'migrated' &&
        JSON.stringify(personalRun.restores.map((entry) => entry.key)) === '["skills_output_folder","health_check_repo"]' &&
        personalRun.notes.includes(personalNote('health_check_autosubmit', 'false', 'true')) &&
        personalRun.notes.includes(personalNote('ides', '"claude-code"', '["claude-code","cursor"]')) &&
        personalRun.effective?.health_check_autosubmit === false &&
        personalRun.effective.ides === 'claude-code' &&
        (await fs.readFile(personalFile, 'utf8')) === personalToml,
      'config.user.toml sets a key to the default: it is not restored, a note says why, and the migration goes on',
      JSON.stringify(personalRun),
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
    // The failed status kills its probes and returns at once. On Windows a
    // killed cmd.exe can hold the ast-grep.cmd stub open a moment longer, and a
    // remove then fails with EBUSY, so this one retries.
    await fsp.rm(root, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 });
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
        run.stderr.includes('Update available') &&
          run.stderr.includes('999.0.0') &&
          run.stderr.includes('Run: npx bmad-module-skill-forge@latest update\n'),
        `the update notice prints after ${command}, and names update`,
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

/**
 * Where a terminal has no Unicode (TERM=linux; on Windows, none of the
 * variables a newer console sets), clack ends a prompt's guide line with an
 * em dash, which SKF prints nowhere. Both prompts of the CLI are answered Yes,
 * with and without Unicode, on a stand-in for a terminal's stdin that types y
 * once the question shows.
 */
async function testPromptsWithoutUnicode() {
  console.log(`${colors.yellow}Test Suite 7b: The Prompts Print No Em Dash, Unicode or Not${colors.reset}\n`);

  const root = await makeTempDir('cli-prompts');
  try {
    const registry = path.join(root, 'fake-registry.js');
    await writeCliPreload(registry, '0.0.1');
    const preload = path.join(root, 'terminal.js');
    await fs.writeFile(
      preload,
      [
        "require('./fake-registry.js');",
        "const { PassThrough } = require('node:stream');",
        'const stdin = Object.assign(new PassThrough(), { isTTY: true, setRawMode: () => stdin });',
        "Object.defineProperty(process, 'stdin', { value: stdin });",
        'const write = process.stdout.write.bind(process.stdout);',
        'process.stdout.write = (chunk, ...rest) => {',
        '  if (String(chunk).includes(process.env.SKF_TEST_QUESTION) && !stdin.asked) {',
        '    stdin.asked = true;',
        "    setTimeout(() => stdin.write('y'), 50);",
        '  }',
        '  return write(chunk, ...rest);',
        '};',
        '',
      ].join('\n'),
    );
    const cli = path.join(__dirname, '..', 'tools', 'cli', 'skf-cli.js');
    const consoles = new Set(['CI', 'WT_SESSION', 'TERMINUS_SUBLIME', 'CONEMUTASK', 'TERM_PROGRAM', 'TERMINAL_EMULATOR', 'TERM']);
    const bare = Object.fromEntries(Object.entries(process.env).filter(([name]) => !consoles.has(name.toUpperCase())));
    for (const [label, term, radio] of [
      ['no Unicode', 'linux', 'Yes / > No'],
      ['Unicode', 'xterm-256color', '\u25CB Yes / \u25CF No'],
    ]) {
      for (const [command, question, done, build] of [
        ['uninstall', 'Proceed with uninstall?', 'SKF uninstalled successfully.', (dir) => installV12(dir)],
        // migrate reads the config with Python, and stops before it asks where there is none.
        ...(PYTHON ? [['migrate', 'Apply this migration?', ' entries moved into .skf-v12-backup-', (dir) => makeV13Project(dir)]] : []),
      ]) {
        const dir = path.join(root, `${command}-${term}`);
        await fs.ensureDir(dir);
        await build(dir);
        const run = spawnSync(process.execPath, ['--require', preload, cli, command], {
          cwd: dir,
          env: { ...bare, TERM: term, SKF_TEST_QUESTION: question },
          encoding: 'utf8',
          timeout: 120_000,
        });
        const output = `${run.stdout}${run.stderr}`.replaceAll(TERMINAL_ESCAPES, '');
        assert(
          run.status === 0 && output.includes(question) && output.includes(radio) && output.includes(done),
          `${command}, ${label}: it asks, takes the answer and finishes`,
          `${run.status} ${run.error || ''} ${output}`,
        );
        assert(!output.includes('\u2014'), `${command}, ${label}: no em dash`, output);
      }
    }
  } catch (error) {
    assert(false, 'prompt test completes without error', error.stack);
  } finally {
    await fs.remove(root);
  }

  console.log('');
}

/** Help names the command people type, not this file. */
function testCliHelpName() {
  console.log(`${colors.yellow}Test Suite 7c: Help Names the Command People Type${colors.reset}\n`);
  const cli = path.join(__dirname, '..', 'tools', 'cli', 'skf-cli.js');
  for (const [args, usage] of [
    [['--help'], 'Usage: bmad-module-skill-forge [options] [command]'],
    [['help', 'pin'], 'Usage: bmad-module-skill-forge pin [options]'],
  ]) {
    const run = spawnSync(process.execPath, [cli, ...args], { encoding: 'utf8', timeout: 120_000 });
    assert(run.status === 0 && run.stdout.startsWith(usage) && !run.stdout.includes('skf-cli'), `${args.join(' ')}: ${usage}`, run.stdout);
  }
  assert(!require('../package.json').description.includes('\u2014'), "the npm package's description has no em dash");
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
    // A Skill Forge 12 or 13.0 list also names the validator and the security scanner SKF has since replaced
    // with checks of its own. Neither has a version_command, so neither gets a row or a probe, and the report
    // never offers to install one.
    const olderList = path.join(FIXTURE_SOURCE, '@_bmad', 'skf', 'shared', 'tool-requirements.yaml');
    const older = yaml.load(await fs.readFile(olderList, 'utf8'));
    const commandless = Object.keys(older.tools).filter((key) => key !== 'tessl' && !older.tools[key].version_command);
    assert(
      commandless.includes('skill_check') && commandless.length === 2,
      'the older list names two tools with no version_command',
      commandless.join(','),
    );
    const olderRows = await checkTools({ projectDir: project, env: envWithPath(stubs), timeoutMs: 10_000, requirements: olderList });
    assert(
      olderRows.map((row) => row.key).join(',') === Object.keys(list.tools).join(','),
      "an older list's tools with no version_command get no row: the report lists the current tools",
      olderRows.map((row) => row.key).join(','),
    );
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
    // 3 s is the probe's own limit; a busy machine adds seconds to it, never the 27 s to the stub's end.
    assert(elapsed < 15_000, `the report waits about 3 s for a tool that hangs, not 30 s (${elapsed} ms)`);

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

async function testTesslVersionFromItsBinary() {
  console.log(`${colors.yellow}Test Suite 14: tessl's Version Comes From the Binary It Installed, Never From a Run${colors.reset}\n`);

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
    // `bin` is the file its package.json declares; `nameless` adds a package.json
    // with no name next to the linked binary, as a `{"type": "module"}` file is.
    const launcher = async (
      dir,
      { name = '@tessl/cli', version = '0.119.0', link = false, bin = 'bin/tessl.js', nameless = false } = {},
    ) => {
      const manifest = JSON.stringify({ name, version, bin: { tessl: bin } });
      if (!link) {
        await writeStub(dir, 'tessl', runs);
        await fs.ensureDir(path.join(dir, 'node_modules', name));
        await fs.writeFile(path.join(dir, 'node_modules', name, 'package.json'), manifest);
        return dir;
      }
      const pkg = path.join(dir, 'lib', 'node_modules', name);
      await writeStub(path.join(pkg, 'bin'), 'tessl.js', runs);
      await fs.writeFile(path.join(pkg, 'package.json'), manifest);
      if (nameless) await fs.writeFile(path.join(pkg, 'bin', 'package.json'), JSON.stringify({ type: 'module' }));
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
        label: 'a package of another name next to the binary is no launcher',
        expected: null,
        setup: async (dir, home) => {
          await native(home, '0.111.0');
          return launcher(path.join(dir, 'npm'), { name: 'tessl-other' });
        },
      },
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
          label: 'a package.json with no name next to the linked launcher is skipped',
          expected: '0.111.0',
          setup: async (dir, home) => {
            await native(home, '0.111.0');
            return launcher(path.join(dir, 'npm'), { link: true, nameless: true });
          },
        },
        {
          label: 'a launcher package that does not declare this binary',
          expected: null,
          setup: async (dir, home) => {
            await native(home, '0.111.0');
            return launcher(path.join(dir, 'npm'), { link: true, bin: 'bin/other.js' });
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
  console.log(`${colors.yellow}Test Suite 15: Uninstall a Skill Forge 12 Install, Through Its Real Action${colors.reset}\n`);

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
        run.output.includes('In a BMAD v7 project, install Skill Forge 13 or later, then move these files into a backup. Run:') &&
        run.output.includes(MIGRATE_BY_HAND),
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
  console.log(`${colors.yellow}Test Suite 16: Uninstall and Status With Folder Values That Start With {project-root}${colors.reset}\n`);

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
  console.log(`${colors.yellow}Test Suite 17: Uninstall Removes Only What the Installer Wrote${colors.reset}\n`);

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
  console.log(`${colors.yellow}Test Suite 18: Uninstall Keeps the User's Files in IDE shared/ and knowledge/ Folders${colors.reset}\n`);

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
  console.log(`${colors.yellow}Test Suite 19: Uninstall With Skill Forge 13 From the Skills CLI${colors.reset}\n`);

  const root = await makeTempDir('skills-cli');
  try {
    const { SkillsCliInstallError } = require('../tools/cli/lib/ide-skills');
    const { readProjectState } = require('../tools/cli/lib/project-state');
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
        alone.output.includes(`: ${SKILLS} remove (pick bmod-skf and the skf-* skills)`) &&
        alone.output.includes('Nothing was changed.'),
      "Skill Forge 13 alone: uninstall names the record, the bmad removal and the skills CLI's remove",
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
        leftovers.output.includes(`Skill Forge 12 files are left too: move them into a backup first. Run ${MIGRATE_BY_HAND}.`),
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
      refused.output.includes('Skill Forge 13 or later is installed or set up for this project:') &&
        refused.output.includes('  .agents/skills/bmod-skf/bmod.toml') &&
        refused.output.includes(`Move the Skill Forge 12 files into a backup instead: run ${MIGRATE_BY_HAND}.`) &&
        refused.output.includes('Nothing was changed.'),
      'Skill Forge 12 beside a 13 record: uninstall names the record and points to migrate',
      refused.output,
    );
    // It names what the removal would delete of Skill Forge 13's: the skill folders and the sidecar, not a module
    // root the project does not have.
    assert(
      refused.output.includes(
        'would delete what Skill Forge 13 or later uses: its skf-* skill folders and the sidecar _bmad/_memory/forger-sidecar/.',
      ) && !refused.output.includes('module root'),
      'Skill Forge 12 beside a 13 record: the refusal names the skill folders and the sidecar, and no module root',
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
    assert((await readProjectState(noRecord, { homeDir: null })).records.length === 0, 'a bmod-skf/ folder without bmod.toml is no record');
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
    const manyRecords = (await readProjectState(many, { homeDir: null })).records.map((record) => record.path);
    const thrown = new SkillsCliInstallError(manyRecords);
    assert(
      thrown.records.toSorted().join(',') === '.claude/skills/bmod-skf/bmod.toml,.cursor/skills/bmod-skf/bmod.toml' &&
        thrown.records.every((record) => thrown.message.includes(`  ${record}\n`)),
      'the refusal names every record found',
      thrown.message,
    );
    assert(!thrown.message.includes('\u2014'), 'the refusal holds no em dash');

    // Over a Skill Forge 12 install, any sign of Skill Forge 13 refuses the removal before it asks: a record in
    // the home folder (npx skills add -g), a [modules.skf] table, or _bmad/skf/scripts/. The refusal names what the
    // removal would delete of Skill Forge 13's, and only that: the sidecar it reads, its module root when it is
    // there. A record in the home folder alone, which the removal leaves, gets the install steps, whose migrate
    // keeps the Skill Forge 12 settings, and the Skill Forge 12 package's uninstall, which does not refuse over it.
    const fakeHome = path.join(root, 'fake-home');
    await fs.outputFile(path.join(fakeHome, '.claude', 'skills', 'bmod-skf', 'bmod.toml'), BMOD_SKF_RECORD);
    const homeBefore = await projectSnapshot(fakeHome);
    const migrateInstead = `Move the Skill Forge 12 files into a backup instead: run ${MIGRATE_BY_HAND}.`;
    for (const [label, add, signal, runEnv, says, saysNot] of [
      [
        'a record in the home folder',
        async () => {},
        '  ~/.claude/skills/bmod-skf/bmod.toml',
        { ...env, HOME: fakeHome, USERPROFILE: fakeHome },
        [
          'Skill Forge 13 or later is installed for the user, in the home folder:',
          'The Skill Forge 12 uninstall would not touch it, but it would delete the Skill Forge 12 settings',
          `which moving this project to Skill Forge 13 or later keeps: "npx bmad-module-skill-forge@${PACKAGE_VERSION} install" prints those steps`,
          `"npx bmad-module-skill-forge@${PACKAGE_VERSION} install" prints those steps, whose "bmad migrate skf" step moves`,
          'To remove Skill Forge 12 alone, run "npx bmad-module-skill-forge@12 uninstall".',
        ],
        ['would delete what Skill Forge 13 or later uses', 'skill folders', 'module root', 'sidecar', migrateInstead],
      ],
      [
        'a [modules.skf] table',
        (dir) => fs.outputFile(path.join(dir, '_bmad', 'config.toml'), SETUP_CONFIG),
        '  [modules.skf] in _bmad/config.toml',
        env,
        ['would delete what Skill Forge 13 or later uses: the sidecar _bmad/_memory/forger-sidecar/.', migrateInstead],
        ['skill folders', 'module root', '@12 uninstall'],
      ],
      [
        "SKF 13's module root",
        (dir) => fs.outputFile(path.join(dir, '_bmad', 'skf', 'scripts', 'skf-preflight.py'), '# SKF 13\n'),
        '  _bmad/skf/scripts/',
        env,
        [
          'would delete what Skill Forge 13 or later uses: its module root _bmad/skf/scripts/ and the sidecar _bmad/_memory/forger-sidecar/.',
          migrateInstead,
        ],
        ['skill folders', '@12 uninstall'],
      ],
    ]) {
      const dir = path.join(root, `v12-and-${label.replaceAll(/\W+/g, '-')}`);
      await fs.ensureDir(dir);
      await installV12(dir, { ides: ['claude-code'] });
      await add(dir);
      const snapshot = await projectSnapshot(dir);
      const run = runCli(preload, ['uninstall'], dir, runEnv);
      assert(
        run.status === 1 && run.output.includes(signal) && run.output.includes('Nothing was changed.'),
        `Skill Forge 12 with ${label}: uninstall exits 1 and names it`,
        `${run.status} ${run.output}`,
      );
      assert(
        says.every((text) => run.output.includes(text)) && !saysNot.some((text) => run.output.includes(text)),
        `Skill Forge 12 with ${label}: the refusal names only what the removal would delete of Skill Forge 13's, and what to run`,
        `${run.status} ${run.output}`,
      );
      assert(
        JSON.stringify(await projectSnapshot(dir)) === JSON.stringify(snapshot),
        `Skill Forge 12 with ${label}: nothing is removed, the sidecar and _bmad/skf/ included`,
      );
    }
    assert(JSON.stringify(await projectSnapshot(fakeHome)) === JSON.stringify(homeBefore), 'the home folder is untouched');
    // In process, the confirm prompt answering yes: the refusal comes first.
    const homeProject = path.join(root, 'v12-and-a-record-in-the-home-folder');
    const savedHome = { HOME: process.env.HOME, USERPROFILE: process.env.USERPROFILE };
    process.env.HOME = fakeHome;
    process.env.USERPROFILE = fakeHome;
    let yes;
    try {
      yes = await runUninstallAction(homeProject, { answer: true });
    } finally {
      process.env.HOME = savedHome.HOME;
      process.env.USERPROFILE = savedHome.USERPROFILE;
    }
    assert(
      JSON.stringify(yes.exits) === '[1]' && yes.confirmCalls.length === 0 && (await fs.pathExists(path.join(homeProject, '_bmad', 'skf'))),
      'Skill Forge 13 in the home folder, answered yes: exit 1 before the prompt, _bmad/skf/ still there',
      `exits ${yes.exits} prompts ${yes.confirmCalls.length} ${yes.output}`,
    );

    // A BMAD v6 project, where Skill Forge 13 cannot be set up and migrate refuses: a record in the home folder,
    // or the [modules.skf] table BMAD v6's custom-module installer wrote for Skill Forge 12, does not stop the
    // removal. It goes on to its plan and prompt.
    const v6Manifest = 'installation:\n  version: 6.12.0\nmodules:\n  - name: skf\n    source: custom\n';
    const v6Table =
      '[core]\nproject_name = "v6"\n\n[modules.skf]\nsidecar_path = "{project-root}/{value}"\nskills_output_folder = "{project-root}/skills"\n';
    for (const [label, add, home] of [
      ['a record in the home folder', async () => {}, fakeHome],
      ["BMAD v6's [modules.skf] table", (dir) => fs.outputFile(path.join(dir, '_bmad', 'config.toml'), v6Table), null],
    ]) {
      const dir = path.join(root, `v6-and-${label.replaceAll(/\W+/g, '-')}`);
      await fs.ensureDir(dir);
      await installV12(dir, { ides: ['claude-code'] });
      await fs.outputFile(path.join(dir, '_bmad', '_config', 'manifest.yaml'), v6Manifest);
      await add(dir);
      const state = await readProjectState(dir, { homeDir: home });
      assert(state.v6Only, `BMAD v6 with ${label}: the project reads as BMAD v6`, JSON.stringify(state.v7Markers));
      const snapshot = await projectSnapshot(dir);
      const saved = { HOME: process.env.HOME, USERPROFILE: process.env.USERPROFILE };
      if (home) {
        process.env.HOME = home;
        process.env.USERPROFILE = home;
      }
      let declined;
      try {
        declined = await runUninstallAction(dir, { answer: false });
      } finally {
        process.env.HOME = saved.HOME;
        process.env.USERPROFILE = saved.USERPROFILE;
      }
      assert(
        JSON.stringify(declined.exits) === '[0]' &&
          declined.confirmCalls.length === 1 &&
          declined.output.includes('The following will be removed:') &&
          !declined.output.includes(' migrate'),
        `BMAD v6 with ${label}: uninstall does not refuse, it shows its plan and asks`,
        `exits ${declined.exits} prompts ${declined.confirmCalls.length} ${declined.output}`,
      );
      assert(
        JSON.stringify(await projectSnapshot(dir)) === JSON.stringify(snapshot),
        `BMAD v6 with ${label}: answered no, nothing is removed`,
      );
    }
    assert(JSON.stringify(await projectSnapshot(fakeHome)) === JSON.stringify(homeBefore), 'BMAD v6: the home folder is untouched');
    // In a BMAD v6 project a record in the project, or _bmad/skf/scripts/, still stops it, and the refusal names the
    // Skill Forge 12 package's uninstall, not migrate, which refuses there.
    for (const [label, add, signal, extra] of [
      [
        'a record in the project',
        async (dir) => {
          await fs.outputFile(path.join(dir, '.agents', 'skills', 'bmod-skf', 'bmod.toml'), BMOD_SKF_RECORD);
          await fs.outputFile(path.join(dir, '.agents', 'skills', 'skf-forger', 'bmod.toml'), '[skill]\nbmod = "skf"\n');
        },
        '  .agents/skills/bmod-skf/bmod.toml',
        `first remove the skills of Skill Forge 13 or later with "${SKILLS} remove" (pick bmod-skf and the skf-* skills), then run "npx bmad-module-skill-forge@12 uninstall".`,
      ],
      [
        "SKF 13's module root",
        (dir) => fs.outputFile(path.join(dir, '_bmad', 'skf', 'scripts', 'skf-preflight.py'), '# SKF 13\n'),
        '  _bmad/skf/scripts/',
        'run "npx bmad-module-skill-forge@12 uninstall", which removes _bmad/skf/ whole, its scripts/ folder included.',
      ],
    ]) {
      const dir = path.join(root, `v6-and-${label.replaceAll(/\W+/g, '-')}`);
      await fs.ensureDir(dir);
      await installV12(dir, { ides: ['claude-code'] });
      await fs.outputFile(path.join(dir, '_bmad', '_config', 'manifest.yaml'), v6Manifest);
      await add(dir);
      const snapshot = await projectSnapshot(dir);
      const run = runCli(preload, ['uninstall'], dir, env);
      assert(
        run.status === 1 &&
          run.output.includes(signal) &&
          run.output.includes('This project uses BMAD v6') &&
          run.output.includes(extra) &&
          !run.output.includes(MIGRATE_CLI),
        `BMAD v6 with ${label}: uninstall exits 1 and names the Skill Forge 12 uninstall, not migrate`,
        `${run.status} ${run.output}`,
      );
      assert(JSON.stringify(await projectSnapshot(dir)) === JSON.stringify(snapshot), `BMAD v6 with ${label}: nothing is removed`);
    }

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

/**
 * Write a preload for the CLI that loads the registry stand-in `registry`,
 * then makes fs-extra fail on cue: `move` from a source path ending in
 * SKF_TEST_FAIL_MOVE (EBUSY, as an editor holding a file open on Windows
 * gives), `open` of a path ending in SKF_TEST_FAIL_APPEND (EACCES), `write` to
 * one ending in SKF_TEST_CUT_APPEND (as a full disk does it: SKF_TEST_ROOM bytes
 * are taken, 7 when unset, then ENOSPC; another process has added
 * SKF_TEST_OTHER_LINE by then, has cut the file to SKF_TEST_SHORTER bytes, or
 * has put a file that holds SKF_TEST_REPLACED in its place), `ftruncate` of one
 * ending in SKF_TEST_FAIL_TRUNCATE (EPERM), `close` of one ending in
 * SKF_TEST_FAIL_CLOSE (EIO, once it is closed),
 * `readdir` of one ending in SKF_TEST_FAIL_READDIR (EACCES, or the code in
 * SKF_TEST_FAIL_READDIR_CODE) and `writeFile` to one ending in
 * SKF_TEST_FAIL_WRITE (EACCES), and `remove` of one whose last name starts
 * with SKF_TEST_FAIL_REMOVE (EBUSY, as a virus scanner holding a file gives
 * on Windows). The CLI loads the same fs-extra, so a command meets the
 * failure in a real run. As the CLI exits, SKF_TEST_LEFT_OPEN gets the paths
 * whose handles were never closed.
 */
async function writeFaultPreload(file, registry) {
  await fs.writeFile(
    file,
    [
      `require(${JSON.stringify(registry)});`,
      `const fs = require(${JSON.stringify(require.resolve('fs-extra'))});`,
      'const fault = (code) => Object.assign(new Error(`${code}: injected by the test`), { code });',
      "const ends = (file, tail) => Boolean(tail) && String(file).replaceAll(String.fromCodePoint(92), '/').endsWith(tail);",
      'const move = fs.move;',
      'fs.move = async (source, ...rest) => {',
      "  if (ends(source, process.env.SKF_TEST_FAIL_MOVE)) throw fault('EBUSY');",
      '  return move.call(fs, source, ...rest);',
      '};',
      'const [open, write, opened] = [fs.open, fs.write, new Map()];',
      'fs.open = async (target, ...rest) => {',
      "  if (ends(target, process.env.SKF_TEST_FAIL_APPEND)) throw fault('EACCES');",
      '  const fd = await open.call(fs, target, ...rest);',
      '  opened.set(fd, target);',
      '  return fd;',
      '};',
      'fs.write = async (fd, data, offset, ...rest) => {',
      '  if (!ends(opened.get(fd), process.env.SKF_TEST_CUT_APPEND)) return write.call(fs, fd, data, offset, ...rest);',
      "  const room = Number(process.env.SKF_TEST_ROOM || '7');",
      '  if (offset < room) return write.call(fs, fd, data, offset, room - offset);',
      "  await fs.appendFile(opened.get(fd), process.env.SKF_TEST_OTHER_LINE || '');",
      '  const { SKF_TEST_SHORTER: shorter, SKF_TEST_REPLACED: replaced } = process.env;',
      '  if (shorter) await fs.truncate(opened.get(fd), Number(shorter));',
      '  if (replaced) {', // the open file is moved aside first: Windows refuses a rename onto it
      '    await fs.rename(opened.get(fd), `${opened.get(fd)}.old`);',
      '    await fs.writeFile(opened.get(fd), replaced);',
      '  }',
      "  throw fault('ENOSPC');",
      '};',
      'const [ftruncate, close] = [fs.ftruncate, fs.close];',
      'fs.ftruncate = async (fd, ...rest) => {',
      "  if (ends(opened.get(fd), process.env.SKF_TEST_FAIL_TRUNCATE)) throw fault('EPERM');",
      '  return ftruncate.call(fs, fd, ...rest);',
      '};',
      'fs.close = async (fd) => {',
      '  const target = opened.get(fd);',
      '  opened.delete(fd);',
      '  await close.call(fs, fd);',
      "  if (ends(target, process.env.SKF_TEST_FAIL_CLOSE)) throw fault('EIO');",
      '};',
      "process.on('exit', () => {",
      '  const { SKF_TEST_LEFT_OPEN: left } = process.env;',
      '  if (left) fs.writeFileSync(left, JSON.stringify([...opened.values()].map(String)));',
      '});',
      'const readdir = fs.readdir;',
      'fs.readdir = async (target, ...rest) => {',
      "  if (ends(target, process.env.SKF_TEST_FAIL_READDIR)) throw fault(process.env.SKF_TEST_FAIL_READDIR_CODE || 'EACCES');",
      '  return readdir.call(fs, target, ...rest);',
      '};',
      'const writeFile = fs.writeFile;',
      'fs.writeFile = async (target, ...rest) => {',
      "  if (ends(target, process.env.SKF_TEST_FAIL_WRITE)) throw fault('EACCES');",
      '  return writeFile.call(fs, target, ...rest);',
      '};',
      "const lastName = (file) => String(file).replaceAll(String.fromCodePoint(92), '/').split('/').filter(Boolean).at(-1) ?? '';",
      'const remove = fs.remove;',
      'fs.remove = async (target, ...rest) => {',
      "  if (process.env.SKF_TEST_FAIL_REMOVE && lastName(target).startsWith(process.env.SKF_TEST_FAIL_REMOVE)) throw fault('EBUSY');",
      '  return remove.call(fs, target, ...rest);',
      '};',
      '',
    ].join('\n'),
  );
}

/** The backup folders in a project, sorted. */
async function backupsIn(dir) {
  return (await fs.readdir(dir)).filter((name) => name.startsWith('.skf-v12-backup-')).sort();
}

async function testMigrateFailures() {
  console.log(`${colors.yellow}Test Suite 20: Migrate Failures Say What Moved, and a Resumed Run Finishes${colors.reset}\n`);

  if (!PYTHON) {
    console.log(`${colors.dim}  skipped, no Python 3.11 or later${colors.reset}\n`);
    return;
  }
  const root = await makeTempDir('migrate-failures');
  try {
    const registry = path.join(root, 'fake-registry.js');
    await writeCliPreload(registry, '0.0.1');
    const preload = path.join(root, 'faults.js');
    await writeFaultPreload(preload, registry);

    // A move that fails mid-run: the IDE moves go first, so the run stops before _bmad/skf/ and the manifest move.
    const project = path.join(root, 'move-fails');
    await makeV13Project(project);
    const plan = migrateJson(runCli(preload, ['migrate', '--dry-run', '--json'], project));
    const order = plan?.moves.map((move) => move.path) ?? [];
    const firstModule = order.findIndex((entry) => entry.startsWith('_bmad/'));
    assert(
      firstModule > 0 &&
        order.slice(0, firstModule).every((entry) => !entry.startsWith('_bmad/')) &&
        order.at(-1) === '_bmad/_config/skf-manifest.yaml',
      'the plan moves the IDE copies first, then _bmad/skf/, then the manifest last',
      order.join(', '),
    );
    const failing = '.cursor/skills/skf-create-skill';
    const failAt = order.indexOf(failing);
    const gitignoreBefore = await fs.readFile(path.join(project, '.gitignore'));
    const failedRun = runCli(preload, ['migrate', '--yes', '--json'], project, { ...process.env, SKF_TEST_FAIL_MOVE: failing });
    const failed = migrateJson(failedRun);
    assert(
      failedRun.status === 1 && failed?.status === 'failed' && failed?.failed?.path === failing && failed.failed.error.includes('EBUSY'),
      'a move that fails: exit 1, status failed, and failed.path names the entry',
      failedRun.output,
    );
    assert(
      JSON.stringify(failed?.moved) === JSON.stringify(order.slice(0, failAt)),
      'a move that fails: moved lists only the entries before it, in order',
      JSON.stringify(failed?.moved),
    );
    const notMoved = order.slice(failAt).filter((entry) => !fs.pathExistsSync(path.join(project, entry)));
    assert(notMoved.length === 0, 'a move that fails: it and every later entry are still in place', notMoved.join(', '));
    assert(
      Buffer.compare(await fs.readFile(path.join(project, '.gitignore')), gitignoreBefore) === 0,
      'a move that fails: .gitignore is untouched',
    );
    const [firstBackup] = await backupsIn(project);
    const failedReport = JSON.parse(await fs.readFile(path.join(project, firstBackup, 'skf-migrate-report.json'), 'utf8'));
    assert(
      failedReport.failed?.path === failing && failedReport.moved.length === failAt,
      'a move that fails: the report in the backup records the failure and the moves',
      JSON.stringify(failedReport),
    );

    // Run again once the cause is gone: the SKF 12 shared/ files left are still told apart and move, and the checks pass.
    const resumed = migrateJson(runCli(preload, ['migrate', '--yes', '--json'], project));
    assert(
      resumed?.status === 'migrated' &&
        resumed.moved.includes(failing) &&
        resumed.moved.includes('.cursor/skills/shared') &&
        resumed.moved.includes('_bmad/skf/shared') &&
        resumed.kept.length === 0,
      'the resumed run moves what was left, the IDE shared/ folder whole, since _bmad/skf/shared/ is still there to compare with',
      JSON.stringify(resumed),
    );
    assert(
      resumed?.checks.no_ide_leftovers === true && resumed.checks.module_folder_holds_only_scripts === true,
      'the resumed run: no SKF 12 file is left',
      JSON.stringify(resumed?.checks),
    );
    assert((await backupsIn(project)).length === 2, 'the resumed run: a second backup folder, beside the first');

    // A read-back that fails (a resolver that skips the custom layer): the file is put back, nothing moves, no backup stays.
    for (const [label, before] of [
      ['no _bmad/custom/config.toml', null],
      ['a _bmad/custom/config.toml already there', '# team overrides\n[core]\nuser_name = "Team"\n'],
    ]) {
      const dir = path.join(root, `readback-${before === null ? 'absent' : 'present'}`);
      await makeV13Project(dir);
      if (before !== null) await fs.outputFile(path.join(dir, '_bmad', 'custom', 'config.toml'), before);
      const snapshot = await projectSnapshot(dir);
      const run = runCli(preload, ['migrate', '--yes', '--json'], dir, { ...process.env, SKIP_LAYER: '_bmad/custom/config.toml' });
      const json = migrateJson(run);
      assert(
        run.status === 1 && json?.status === 'failed' && json.message?.includes('did not read back') && json.moved?.length === 0,
        `a read-back that fails, ${label}: exit 1, status failed, nothing moved`,
        run.output,
      );
      // The backup folder made for the run is removed again: the JSON names none (#1315).
      assert(json?.backup === null, `a read-back that fails, ${label}: the JSON backup is null`, JSON.stringify(json?.backup));
      const after = await projectSnapshot(dir);
      assert(
        JSON.stringify(after) === JSON.stringify(snapshot),
        `a read-back that fails, ${label}: the project is as it was, the config file and the backup folder included`,
        snapshotChanges(snapshot, after),
      );
      const text = runCli(preload, ['migrate', '--yes'], dir, { ...process.env, SKIP_LAYER: '_bmad/custom/config.toml' });
      assert(
        text.status === 1 && text.output.includes('migrate failed before moving any file') && !text.output.includes('holds the original'),
        `a read-back that fails, ${label}: the text says it failed before moving any file`,
        text.output,
      );
    }

    // [modules.skf] as dotted keys: valid TOML that migrate does not edit. Refused before any move, no backup left.
    const dotted = path.join(root, 'dotted');
    await makeV13Project(dotted);
    await fs.outputFile(
      path.join(dotted, '_bmad', 'custom', 'config.toml'),
      'modules.skf.forge_data_folder = "{project-root}/forge-data"\n',
    );
    const dottedBefore = await projectSnapshot(dotted);
    const dottedRun = runCli(preload, ['migrate', '--yes', '--json'], dotted);
    assert(
      dottedRun.status === 1 && migrateJson(dottedRun)?.message?.includes('in a form migrate does not edit'),
      '[modules.skf] as dotted keys: exit 1, the message gives the lines to add by hand',
      dottedRun.output,
    );
    assert(
      migrateJson(dottedRun)?.backup === null,
      '[modules.skf] as dotted keys: the JSON backup is null, as no backup folder is left',
      dottedRun.output,
    );

    const dottedAfter = await projectSnapshot(dotted);
    assert(
      JSON.stringify(dottedAfter) === JSON.stringify(dottedBefore),
      '[modules.skf] as dotted keys: nothing moved, and no empty backup folder is left',
      snapshotChanges(dottedBefore, dottedAfter),
    );

    // The same, and the backup folder cannot be removed (EBUSY): it is still there, so the JSON and the text name it.
    const removeEnv = { ...process.env, SKF_TEST_FAIL_REMOVE: '.skf-v12-backup-' };
    const stuckRun = runCli(preload, ['migrate', '--yes', '--json'], dotted, removeEnv);
    const stuckJson = migrateJson(stuckRun);
    const [stuckFolder] = await backupsIn(dotted);
    assert(
      stuckRun.status === 1 &&
        stuckJson?.status === 'failed' &&
        stuckJson.moved?.length === 0 &&
        /^\.skf-v12-backup-\d{8}-\d{4}$/.test(stuckFolder ?? '') &&
        stuckJson.backup === stuckFolder,
      '[modules.skf] as dotted keys, the backup folder not removed: the JSON backup names the folder still there',
      `${stuckRun.output} on disk: ${stuckFolder}`,
    );
    await fs.remove(path.join(dotted, stuckFolder ?? 'none'));
    const stuckText = runCli(preload, ['migrate', '--yes'], dotted, removeEnv);
    const [stuckTextFolder] = await backupsIn(dotted);
    assert(
      stuckText.status === 1 &&
        Boolean(stuckTextFolder) &&
        stuckText.stderr.includes(
          `The backup folder ${stuckTextFolder}/ could not be removed: nothing was moved into it, so you can delete it.`,
        ),
      '[modules.skf] as dotted keys, the backup folder not removed: the text names the folder and says it can be deleted',
      `${stuckText.output} on disk: ${stuckTextFolder}`,
    );
    await fs.remove(path.join(dotted, stuckTextFolder ?? 'none'));

    // A read-back that fails, then the config file cannot be put back: the backup holds the only original, so it
    // stays, and the JSON names it.
    const keptBackup = path.join(root, 'backup-kept');
    await makeV13Project(keptBackup);
    const keptOriginal = '# team overrides\n[core]\nuser_name = "Team"\n';
    await fs.outputFile(path.join(keptBackup, '_bmad', 'custom', 'config.toml'), keptOriginal);
    const keptEnv = { ...process.env, SKIP_LAYER: '_bmad/custom/config.toml', SKF_TEST_FAIL_WRITE: '_bmad/custom/config.toml' };
    const keptRun = runCli(preload, ['migrate', '--yes', '--json'], keptBackup, keptEnv);
    const keptJson = migrateJson(keptRun);
    const [keptFolder] = await backupsIn(keptBackup);
    assert(
      keptRun.status === 1 &&
        keptJson?.status === 'failed' &&
        keptJson.message?.includes('could not be put back') &&
        keptJson.moved?.length === 0 &&
        /^\.skf-v12-backup-\d{8}-\d{4}$/.test(keptJson.backup ?? '') &&
        keptJson.backup === keptFolder,
      'the config file cannot be put back: the JSON backup names the folder that holds the original',
      keptRun.output,
    );
    assert(
      (await fs.readFile(path.join(keptBackup, keptFolder ?? 'none', '_bmad', 'custom', 'config.toml'), 'utf8').catch(() => null)) ===
        keptOriginal,
      'the config file cannot be put back: the backup folder holds its original',
    );

    // _bmad/skf/ there but out of reach: migrate refuses, changing nothing, since a plan without its entries would
    // leave them and a later run would find nothing to do. status exits 0, names the folder and the error, leaves
    // its entries out of the move list, and gives the folder's permissions as the next step, not setup or migrate,
    // which cannot go on until then (#1315).
    const PERMISSION_FIX =
      'Fix its permissions, for example give it and what it holds back to your user if a sudo run left them owned by root';
    const LOOP_FIX = 'It is a link caught in a loop, so it leads nowhere: delete it';
    const OTHER_FIX = 'Fix the cause of that error';
    // The whole text a command prints: the path out of reach, the error, its fix, and the command to run again.
    const unreadableText = (command, { at = '_bmad/skf/', code = 'EACCES', fix = PERMISSION_FIX } = {}) => {
      const again = command === 'migrate' ? 'migrate' : `npx bmad-module-skill-forge@${PACKAGE_VERSION} ${command}`;
      return `${at} could not be read (${code}), so what it holds is not known. ${fix}, then run ${again} again.`;
    };
    const statusFix = unreadableText('status');
    const migrateFix = unreadableText('migrate');
    const noTools = path.join(root, 'no-tools');
    await fs.ensureDir(noTools);
    // What status must not say for such a folder: the setup step, any migrate command, an entry of _bmad/skf/ to move.
    const wrongAdvice = (output) =>
      ['bmad setup skf', MIGRATE_CLI, 'Move them into a backup', 'could not be listed'].filter((text) => output.includes(text));
    const listsModule = (output) => output.split('\n').some((line) => /^\s+_bmad\/skf\/\S/.test(line.replaceAll(ANSI, '')));
    const refusedUnreadable = (run, message = migrateFix) => {
      const json = migrateJson(run);
      return run.status === 1 && json?.status === 'refused' && json.reason === 'module-unreadable' && json.message === message;
    };
    // install and update: exit 0, the text alone, and no step, since each one writes in _bmad/skf/ or depends on what
    // it holds.
    const STEPS = ['bmad setup', 'bmad migrate', 'npx skills', 'npx bmad-method', '/skf-init-forge', 'skill-forge@12', 'not set up'];
    const fixFirst = (run, command, options) =>
      run.status === 0 && run.stdout.includes(unreadableText(command, options)) && !STEPS.some((text) => run.stdout.includes(text));
    const noPreflight = (dir) => fs.remove(path.join(dir, '_bmad', 'skf', 'scripts', 'skf-preflight.py'));

    // Cannot be listed (fault injected, as a mode 0311 folder gives): the preflight is there, the entries are not seen.
    const unlisted = path.join(root, 'module-unlisted');
    await makeV13Project(unlisted);
    const unlistedEnv = { ...process.env, SKF_TEST_FAIL_READDIR: '_bmad/skf' };
    const unlistedStatus = runCli(preload, ['status'], unlisted, { ...envWithPath(noTools), SKF_TEST_FAIL_READDIR: '_bmad/skf' });
    assert(
      unlistedStatus.status === 0 &&
        !unlistedStatus.output.includes('Failed to read status') &&
        unlistedStatus.stdout.includes(statusFix) &&
        unlistedStatus.stdout.includes('_bmad/_config/skf-manifest.yaml') &&
        wrongAdvice(unlistedStatus.stdout).length === 0 &&
        !listsModule(unlistedStatus.stdout),
      '_bmad/skf/ cannot be listed: status exits 0, lists the rest, names the folder and the permission fix, and gives no setup or migrate step',
      unlistedStatus.output,
    );
    const unlistedBefore = await projectSnapshot(unlisted);
    for (const args of [
      ['migrate', '--dry-run', '--json'],
      ['migrate', '--yes', '--json'],
    ]) {
      const run = runCli(preload, args, unlisted, unlistedEnv);
      assert(refusedUnreadable(run), `_bmad/skf/ cannot be listed: ${args.join(' ')} is refused, reason module-unreadable`, run.output);
    }
    const unlistedText = runCli(preload, ['migrate', '--yes'], unlisted, unlistedEnv);
    assert(
      unlistedText.status === 1 &&
        unlistedText.stderr.includes(`migrate: ${migrateFix}`) &&
        unlistedText.stderr.includes('Nothing was changed.') &&
        !/\n\s+at /.test(unlistedText.output),
      '_bmad/skf/ cannot be listed, as text: migrate names the folder and the fix, changes nothing, and prints no stack trace',
      unlistedText.output,
    );
    assert(
      JSON.stringify(await projectSnapshot(unlisted)) === JSON.stringify(unlistedBefore),
      '_bmad/skf/ cannot be listed: migrate changes nothing',
    );

    // install and update, whatever else the project holds: every state they tell apart gets the fix first (#1315).
    for (const [label, build] of [
      ['Skill Forge 13 set up', (dir) => makeV13Project(dir, { v12: false })],
      ['Skill Forge 13 beside 12', (dir) => makeV13Project(dir)],
      ['Skill Forge 13 not set up', (dir) => makeV13Project(dir, { v12: false }).then(() => noPreflight(dir))],
      ['Skill Forge 12 alone', (dir) => fs.copy(FIXTURE, dir)],
      ['no Skill Forge', (dir) => fs.outputFile(path.join(dir, '_bmad', 'skf', 'notes.md'), 'mine\n')],
      [
        'Skill Forge 12 in a BMAD v6 project',
        async (dir) => {
          await fs.copy(FIXTURE, dir);
          await fs.outputFile(path.join(dir, '_bmad', '_config', 'manifest.yaml'), 'installation:\n  version: 6.12.4\n');
        },
      ],
    ]) {
      const dir = path.join(root, `steps-${label.replaceAll(/\W+/g, '-')}`);
      await build(dir);
      for (const command of ['install', 'update']) {
        const run = runCli(preload, [command], dir, unlistedEnv);
        assert(
          fixFirst(run, command),
          `_bmad/skf/ cannot be listed, ${label}: ${command} names the folder, the fix and ${command} again, and gives no step`,
          run.output,
        );
      }
    }

    // Not listed, and no skf-preflight.py: it was looked for and is missing, which status says beside the folder's fix.
    const missing = path.join(root, 'module-unlisted-no-preflight');
    await makeV13Project(missing, { v12: false });
    await noPreflight(missing);
    const saysMissing = (run) =>
      run.status === 0 &&
      run.stdout.includes('not set up: no _bmad/skf/scripts/skf-preflight.py') &&
      run.stdout.includes('first fix _bmad/skf/ (EACCES), as the files section below says') &&
      !run.stdout.includes('could not be checked') &&
      run.stdout.includes(statusFix) &&
      wrongAdvice(run.stdout).length === 0;
    const missingStatus = runCli(preload, ['status'], missing, { ...envWithPath(noTools), SKF_TEST_FAIL_READDIR: '_bmad/skf' });
    assert(
      saysMissing(missingStatus),
      '_bmad/skf/ cannot be listed and holds no skf-preflight.py: status says it is missing, and that the folder could not be read',
      missingStatus.output,
    );

    // An error that is neither a permission nor a link loop: no command blames the permissions.
    const diskEnv = { ...envWithPath(noTools), SKF_TEST_FAIL_READDIR: '_bmad/skf', SKF_TEST_FAIL_READDIR_CODE: 'EIO' };
    for (const command of ['status', 'install', 'update', 'migrate']) {
      const run = runCli(preload, [command], unlisted, diskEnv);
      assert(
        run.status === (command === 'migrate' ? 1 : 0) &&
          run.output.includes(unreadableText(command, { code: 'EIO', fix: OTHER_FIX })) &&
          !/permission|sudo/i.test(run.output),
        `_bmad/skf/ cannot be listed for another error (EIO): ${command} says to fix its cause, and names no permission`,
        run.output,
      );
    }

    // A link loop (ELOOP), at _bmad/skf or at a path in it: the fix is the link, not a permission (#1315).
    if (IS_WINDOWS) {
      console.log(`${colors.dim}  _bmad/skf, its scripts/ and its skf-preflight.py as a link to itself: skipped on Windows${colors.reset}`);
    } else {
      for (const at of ['_bmad/skf', '_bmad/skf/scripts', '_bmad/skf/scripts/skf-preflight.py']) {
        const looped = path.join(root, `loop-${path.basename(at)}`);
        await makeV13Project(looped, { v12: false });
        const link = path.join(looped, ...at.split('/'));
        await fs.remove(link);
        await fs.symlink(path.basename(at), link);
        for (const command of ['status', 'install', 'update', 'migrate']) {
          const run = runCli(preload, [command], looped, envWithPath(noTools));
          const text = { at, code: 'ELOOP', fix: LOOP_FIX };
          assert(
            run.status === (command === 'migrate' ? 1 : 0) &&
              run.output.includes(unreadableText(command, text)) &&
              !/permission|sudo/i.test(run.output) &&
              (['install', 'update'].includes(command) ? fixFirst(run, command, text) : true),
            `${at} is a link to itself: ${command} names the link and its fix, and no permission`,
            run.output,
          );
        }
        const plan = runCli(preload, ['migrate', '--dry-run', '--json'], looped);
        assert(
          refusedUnreadable(plan, unreadableText('migrate', { at, code: 'ELOOP', fix: LOOP_FIX })),
          `${at} is a link to itself: migrate --json is refused, reason module-unreadable`,
          plan.output,
        );
        // Followed as a user would: rm with the path the text prints, which fails on a link given with a slash after it.
        const printed = /^(\S+) could not be read \(ELOOP\)/m.exec(runCli(preload, ['install'], looped).stdout)?.[1] ?? 'none printed';
        const removal = spawnSync('rm', [printed], { cwd: looped, encoding: 'utf8' });
        const after = runCli(preload, ['install'], looped);
        assert(
          removal.status === 0 && after.stdout.includes('not set up yet') && after.stdout.includes('bmad setup skf'),
          `${at} is a link to itself, then deleted by the path the text prints: install prints the setup step`,
          `rm ${printed}: ${removal.stderr}${after.output}`,
        );
      }
    }

    // The folder lists at first and then does not (planMoves's own guard): still refused, never a plan without it.
    {
      const fsExtra = require('fs-extra');
      const { planMigration } = require('../tools/cli/lib/migrate');
      const readdir = fsExtra.readdir;
      let calls = 0;
      fsExtra.readdir = async (dir, ...rest) => {
        if (String(dir).replaceAll('\\', '/').endsWith('_bmad/skf') && ++calls > 1)
          throw Object.assign(new Error('EACCES: injected by the test'), { code: 'EACCES' });
        return readdir.call(fsExtra, dir, ...rest);
      };
      let refusal = null;
      try {
        await planMigration(unlisted);
      } catch (error) {
        refusal = error;
      } finally {
        fsExtra.readdir = readdir;
      }
      assert(
        calls > 1 && refusal?.name === 'MigrateRefusal' && refusal.code === 'module-unreadable' && refusal.message === migrateFix,
        '_bmad/skf/ cannot be listed when the moves are planned: planMigration refuses',
        `${calls} ${refusal?.stack}`,
      );
    }

    // The same with real permissions, on POSIX as a user other than root: mode 000 (as a root-owned 700 folder left by a
    // sudo run is to its user), where the preflight cannot be found either, and mode 0311, searchable but not listable.
    if (IS_WINDOWS || (typeof process.getuid === 'function' && process.getuid() === 0)) {
      console.log(
        `${colors.dim}  _bmad/skf/ with modes 000 and 0311 (with and without skf-preflight.py), and _bmad/skf/scripts/, _bmad/ and the project folder locked: skipped on Windows and as root${colors.reset}`,
      );
    } else {
      for (const mode of [0o000, 0o311]) {
        const shown = mode.toString(8).padStart(3, '0');
        const locked = path.join(root, `module-mode-${shown}`);
        await makeV13Project(locked);
        const lockedDir = path.join(locked, '_bmad', 'skf');
        const before = await projectSnapshot(locked);
        await fs.chmod(lockedDir, mode);
        const runs = {};
        try {
          runs.status = runCli(preload, ['status'], locked, envWithPath(noTools));
          runs.plan = runCli(preload, ['migrate', '--dry-run', '--json'], locked);
          runs.apply = runCli(preload, ['migrate', '--yes', '--json'], locked);
          runs.again = runCli(preload, ['migrate', '--yes'], locked);
          runs.install = runCli(preload, ['install'], locked);
          runs.update = runCli(preload, ['update'], locked);
        } finally {
          await fs.chmod(lockedDir, 0o755);
        }
        assert(
          fixFirst(runs.install, 'install') && fixFirst(runs.update, 'update'),
          `_bmad/skf/ with mode ${shown}: install and update name the folder and the permission fix, and give no step`,
          runs.install.output + runs.update.output,
        );
        assert(
          runs.status.status === 0 &&
            !runs.status.output.includes('Failed to read status') &&
            runs.status.stdout.includes(statusFix) &&
            runs.status.stdout.includes('.cursor/skills/skf-setup/') &&
            wrongAdvice(runs.status.stdout).length === 0 &&
            !listsModule(runs.status.stdout) &&
            // Mode 000 hides the preflight too: whether Skill Forge 13 is set up is not known, rather than "not set up".
            (mode === 0o000
              ? runs.status.stdout.includes(
                  'not known: _bmad/skf/scripts/skf-preflight.py could not be checked, as _bmad/skf/ could not be read (EACCES)',
                )
              : !runs.status.stdout.includes('not known: ')) &&
            !runs.status.stdout.includes('not set up'),
          `_bmad/skf/ with mode ${shown}: status exits 0, names the folder and the permission fix, and gives no setup or migrate step`,
          wrongAdvice(runs.status.stdout).join(', ') + runs.status.output,
        );
        assert(
          refusedUnreadable(runs.plan) && refusedUnreadable(runs.apply),
          `_bmad/skf/ with mode ${shown}: migrate --dry-run and --yes are refused, reason module-unreadable`,
          runs.plan.output + runs.apply.output,
        );
        assert(
          runs.again.status === 1 && runs.again.stderr.includes(`migrate: ${migrateFix}`) && !runs.again.stdout.includes('Nothing to do'),
          `_bmad/skf/ with mode ${shown}: a later migrate run is refused again, never "Nothing to do"`,
          runs.again.output,
        );
        const after = await projectSnapshot(locked);
        assert(
          JSON.stringify(after) === JSON.stringify(before),
          `_bmad/skf/ with mode ${shown}: migrate changes nothing, and nothing moves out of _bmad/skf/`,
          snapshotChanges(before, after),
        );
      }

      // The path named is the one that cannot be read: the scripts folder alone, or _bmad/ above it (#1315).
      for (const [folder, config] of [
        [
          '_bmad/skf/scripts',
          'not known: _bmad/skf/scripts/skf-preflight.py could not be checked, as _bmad/skf/scripts/ could not be read (EACCES)',
        ],
        ['_bmad', 'missing: first fix _bmad/ (EACCES), as the files section below says'],
      ]) {
        const locked = path.join(root, `locked-${path.basename(folder)}`);
        await makeV13Project(locked, { v12: false });
        const lockedDir = path.join(locked, ...folder.split('/'));
        const at = `${folder}/`;
        const runs = {};
        await fs.chmod(lockedDir, 0o000);
        try {
          for (const command of ['status', 'install', 'update'])
            runs[command] = runCli(preload, [command], locked, command === 'status' ? envWithPath(noTools) : process.env);
          runs.migrate = runCli(preload, ['migrate', '--dry-run', '--json'], locked);
        } finally {
          await fs.chmod(lockedDir, 0o755);
        }
        assert(
          runs.status.status === 0 &&
            runs.status.stdout.includes(unreadableText('status', { at })) &&
            runs.status.stdout.includes(config) &&
            !runs.status.stdout.includes('_bmad/skf/ could not be read') &&
            wrongAdvice(runs.status.stdout).length === 0,
          `${at} cannot be read: status names it, not _bmad/skf/`,
          runs.status.output,
        );
        assert(
          refusedUnreadable(runs.migrate, unreadableText('migrate', { at })),
          `${at} cannot be read: migrate is refused, reason module-unreadable, and names it`,
          runs.migrate.output,
        );
        assert(
          fixFirst(runs.install, 'install', { at }) && fixFirst(runs.update, 'update', { at }),
          `${at} cannot be read: install and update name it, and give no step`,
          runs.install.output + runs.update.output,
        );
      }

      // The project folder itself, which migrate can be given from another folder: named in full, as ./ would be the
      // folder the user is in.
      for (const mode of [0o000, 0o444]) {
        const closed = path.join(root, `project-mode-${mode.toString(8).padStart(3, '0')}`);
        await makeV13Project(closed, { v12: false });
        await fs.chmod(closed, mode);
        let run;
        try {
          run = runCli(preload, ['migrate', '--dry-run', '--json', '--project-root', closed], root);
        } finally {
          await fs.chmod(closed, 0o755);
        }
        assert(
          refusedUnreadable(run, unreadableText('migrate', { at: closed })),
          `the project folder cannot be searched (${path.basename(closed)}), migrate run from another folder: it names the project folder in full`,
          run.output,
        );
      }

      // Mode 0311 again, with no skf-preflight.py: it was looked for and is missing, though the folder cannot be listed.
      const searched = path.join(root, 'module-searched');
      await makeV13Project(searched, { v12: false });
      await noPreflight(searched);
      const searchedDir = path.join(searched, '_bmad', 'skf');
      await fs.chmod(searchedDir, 0o311);
      let searchedStatus;
      try {
        searchedStatus = runCli(preload, ['status'], searched, envWithPath(noTools));
      } finally {
        await fs.chmod(searchedDir, 0o755);
      }
      assert(
        saysMissing(searchedStatus),
        '_bmad/skf/ with mode 311 and no skf-preflight.py: status says it is missing, and that the folder could not be read',
        searchedStatus.output,
      );
    }

    // A plan with nothing to do still prints its warnings, such as a _bmad/skf/ that is a link.
    const { planLines } = require('../tools/cli/commands/migrate');
    const quiet = planLines({ nothingToDo: true, warnings: ['_bmad/skf/ is a link: its entries are left where they are.'] })
      .join('\n')
      .replaceAll(ANSI, '');
    assert(
      quiet.includes('Nothing to do: no Skill Forge 12 files or settings are left in this project.') &&
        quiet.includes('Warning: _bmad/skf/ is a link: its entries are left where they are.'),
      'nothing to do, with a warning: the text plan prints the warning',
      quiet,
    );

    // Every move done, then .gitignore cannot be written: failed, with what moved and a report.
    const ignore = path.join(root, 'gitignore-fails');
    await makeV13Project(ignore);
    await fs.writeFile(path.join(ignore, '.gitignore'), 'node_modules/\n');
    const ignorePlan = migrateJson(runCli(preload, ['migrate', '--dry-run', '--json'], ignore));
    const ignoreRun = runCli(preload, ['migrate', '--yes', '--json'], ignore, { ...process.env, SKF_TEST_FAIL_APPEND: '.gitignore' });
    const ignoreJson = migrateJson(ignoreRun);
    assert(
      ignoreRun.status === 1 &&
        ignoreJson?.status === 'failed' &&
        ignoreJson.failed?.path === '.gitignore' &&
        JSON.stringify(ignoreJson.moved) === JSON.stringify(ignorePlan?.moves.map((move) => move.path)),
      '.gitignore fails after the moves: exit 1, failed names .gitignore, moved lists every move',
      ignoreRun.output,
    );
    const [ignoreBackup] = await backupsIn(ignore);
    const ignoreReport = await fs.readFile(path.join(ignore, ignoreBackup ?? 'none', 'skf-migrate-report.json'), 'utf8').catch(() => null);
    assert(
      ignoreReport !== null && JSON.parse(ignoreReport).failed?.path === '.gitignore',
      '.gitignore fails after the moves: the backup still holds the report',
      String(ignoreReport),
    );
    assert(
      (await fs.readFile(path.join(ignore, '.gitignore'), 'utf8')) === 'node_modules/\n',
      '.gitignore fails after the moves: it keeps its bytes',
    );
    const ignoreText = runCli(preload, ['migrate', '--yes'], ignore);
    assert(
      ignoreText.status === 0 && !ignoreText.output.includes('failed before moving any file'),
      'run again: only the .gitignore line was left, and it is added',
      ignoreText.output,
    );

    // The disk fills inside that line: cut to `_bmad/`, it would keep the whole install out of git.
    const cut = path.join(root, 'gitignore-cut');
    await makeV13Project(cut);
    await fs.writeFile(path.join(cut, '.gitignore'), 'node_modules/');
    const cutRun = runCli(preload, ['migrate', '--yes', '--json'], cut, { ...process.env, SKF_TEST_CUT_APPEND: '.gitignore' });
    const cutJson = migrateJson(cutRun);
    assert(
      cutRun.status === 1 && cutJson?.failed?.path === '.gitignore' && cutJson.failed.error.endsWith('ENOSPC: injected by the test'),
      'the disk fills inside the .gitignore line: exit 1, and failed names .gitignore with the error of the write',
      cutRun.output,
    );
    assert(
      (await fs.readFile(path.join(cut, '.gitignore'), 'utf8')) === 'node_modules/',
      'the disk fills inside the .gitignore line: what was written of it is taken off again',
    );
    // Its part stays when another process wrote after it, or when the file cannot be cut: the error names the line.
    const kept = '; the line `_bmad/_memory/` may be left cut in the file';
    const longer = 'node_modules/\ndist/\nsecrets.env\n';
    const leftOpen = path.join(root, 'left-open.json');
    for (const [what, env, left, note] of [
      ['another process wrote after it', { SKF_TEST_OTHER_LINE: '\nsecrets.env\n' }, 'node_modules/\n_bmad/\nsecrets.env\n', kept],
      ['another process wrote less than its rest', { SKF_TEST_OTHER_LINE: '\nx\n' }, 'node_modules/\n_bmad/\nx\n', kept],
      ['another process made the file shorter', { SKF_TEST_SHORTER: '5' }, 'node_', kept],
      ['another process put a shorter file in its place', { SKF_TEST_REPLACED: 'mine\n' }, 'mine\n', kept],
      ['another process put a longer file in its place', { SKF_TEST_REPLACED: longer }, longer, kept],
      ['another process put a file as long in its place', { SKF_TEST_REPLACED: 'n'.repeat(20) }, 'n'.repeat(20), kept],
      ['the file cannot be cut', { SKF_TEST_FAIL_TRUNCATE: '.gitignore' }, 'node_modules/\n_bmad/', kept],
      [
        'the file cannot be cut nor closed',
        { SKF_TEST_FAIL_TRUNCATE: '.gitignore', SKF_TEST_FAIL_CLOSE: '.gitignore' },
        'node_modules/\n_bmad/',
        kept,
      ],
      ['the file cannot be closed', { SKF_TEST_FAIL_CLOSE: '.gitignore' }, 'node_modules/', ''],
      [
        'another run wrote it whole, this one nothing',
        { SKF_TEST_ROOM: '0', SKF_TEST_OTHER_LINE: '\n_bmad/_memory/\n' },
        'node_modules/\n_bmad/_memory/\n',
        '',
      ],
    ]) {
      await fs.writeFile(path.join(cut, '.gitignore'), 'node_modules/');
      await fs.remove(leftOpen);
      const run = runCli(preload, ['migrate', '--yes', '--json'], cut, {
        ...process.env,
        SKF_TEST_CUT_APPEND: '.gitignore',
        SKF_TEST_LEFT_OPEN: leftOpen,
        ...env,
      });
      assert(
        run.status === 1 && migrateJson(run)?.failed?.error.endsWith(`ENOSPC: injected by the test${note}`),
        `the disk fills inside the .gitignore line, ${what}: the error ${note ? 'names the line that may be cut' : 'is the one of the write'}`,
        run.output,
      );
      assert(
        (await fs.readFile(path.join(cut, '.gitignore'), 'utf8')) === left,
        `the disk fills inside the .gitignore line, ${what}: ${left === 'node_modules/' ? 'its part is taken off' : 'nothing is taken off'}`,
      );
      assert(
        (await fs.readFile(leftOpen, 'utf8').catch(() => '')) === '[]',
        `the disk fills inside the .gitignore line, ${what}: no handle is left open`,
      );
    }
    // The whole line written, and an error only as the file is closed: it is thrown, and the line stays.
    await fs.writeFile(path.join(cut, '.gitignore'), 'node_modules/');
    const closeRun = runCli(preload, ['migrate', '--yes', '--json'], cut, {
      ...process.env,
      SKF_TEST_FAIL_CLOSE: '.gitignore',
      SKF_TEST_LEFT_OPEN: leftOpen,
    });
    assert(
      closeRun.status === 1 && migrateJson(closeRun)?.failed?.error.endsWith('EIO: injected by the test'),
      'the .gitignore line is written and the file cannot be closed: exit 1, with the error of the close',
      closeRun.output,
    );
    assert(
      (await fs.readFile(path.join(cut, '.gitignore'), 'utf8')) === 'node_modules/\n_bmad/_memory/\n' &&
        (await fs.readFile(leftOpen, 'utf8').catch(() => '')) === '[]',
      'the .gitignore line is written and the file cannot be closed: the line stays, and no handle is left open',
    );
    await fs.writeFile(path.join(cut, '.gitignore'), 'node_modules/');
    const cutAgain = runCli(preload, ['migrate', '--yes', '--json'], cut);
    assert(
      cutAgain.status === 0 && (await fs.readFile(path.join(cut, '.gitignore'), 'utf8')) === 'node_modules/\n_bmad/_memory/\n',
      'run again with room on the disk: the .gitignore line is added whole',
      cutAgain.output,
    );
  } catch (error) {
    assert(false, 'migrate failures complete without error', error.stack);
  } finally {
    await fs.remove(root);
  }

  console.log('');
}

async function testMigrateLeftoversAndUserFiles() {
  console.log(`${colors.yellow}Test Suite 21: Migrate Leaves the User's Files and Names What It Cannot Move${colors.reset}\n`);

  if (!PYTHON) {
    console.log(`${colors.dim}  skipped, no Python 3.11 or later${colors.reset}\n`);
    return;
  }
  const root = await makeTempDir('migrate-leftovers');
  try {
    const preload = path.join(root, 'fake-registry.js');
    await writeCliPreload(preload, '0.0.1');

    // A user's file in an IDE shared/ folder: SKF 12's files move one by one around it.
    const notes = path.join(root, 'notes');
    await makeV13Project(notes);
    const userFile = path.join(notes, '.claude', 'skills', 'shared', 'notes.md');
    await fs.outputFile(userFile, 'my own notes\n');
    const plan = migrateJson(runCli(preload, ['migrate', '--dry-run', '--json'], notes));
    const sharedMoves = plan?.moves.filter((move) => move.path.startsWith('.claude/skills/shared')) ?? [];
    assert(
      plan?.kept.includes('.claude/skills/shared/notes.md'),
      "a user's file in shared/: the plan keeps it",
      JSON.stringify(plan?.kept),
    );
    assert(
      sharedMoves.length > 1 &&
        sharedMoves.every((move) => move.kind === 'ide-shared' && move.type === 'file' && move.prune === '.claude/skills/shared'),
      "a user's file in shared/: SKF 12's files there move one by one, each pruning the folder after",
      JSON.stringify(sharedMoves),
    );
    const applied = migrateJson(runCli(preload, ['migrate', '--yes', '--json'], notes));
    assert(applied?.status === 'migrated', "a user's file in shared/: the migration runs", JSON.stringify(applied));
    assert(
      (await fs.readFile(userFile, 'utf8')) === 'my own notes\n' &&
        JSON.stringify(await filesUnder(path.join(notes, '.claude', 'skills', 'shared'))) === '["notes.md"]',
      "a user's file in shared/: it stays, and shared/ holds nothing else (the folders the moves emptied are gone)",
      JSON.stringify(await filesUnder(path.join(notes, '.claude', 'skills', 'shared'))),
    );
    const report = JSON.parse(await fs.readFile(path.join(notes, applied.backup, 'skf-migrate-report.json'), 'utf8'));
    assert(
      report.kept.includes('.claude/skills/shared/notes.md'),
      "a user's file in shared/: the report names it as kept",
      JSON.stringify(report.kept),
    );

    // Skill Forge 10's footprint: knowledge/ beside shared/ in each IDE's skills folder, a copy of _bmad/skf/knowledge/.
    // Claude Code's copies are listed in the manifest and hold a note of the user's; Cursor's are not listed, so their
    // bytes alone say they are SKF's. migrate moves SKF's files and keeps the note, as it does in shared/.
    const v10 = path.join(root, 'v10-knowledge');
    await makeV13Project(v10);
    const written = [
      ...(await addSkf10Knowledge(v10, { folders: ['.claude/skills'] })),
      ...(await addSkf10Knowledge(v10, { folders: ['.cursor/skills'], listed: false })),
    ];
    const cursorKnowledge = path.join(v10, '.cursor', 'skills', 'knowledge');
    const knowledgeNote = path.join(v10, '.claude', 'skills', 'knowledge', 'my-notes.md');
    await fs.outputFile(knowledgeNote, 'my own knowledge notes\n');
    const knowledgeBytes = new Map();
    for (const file of written) knowledgeBytes.set(file, await fs.readFile(path.join(v10, file)));
    const claudeKnowledgeFiles = written.filter((file) => file.startsWith('.claude/'));

    const v10Before = await projectSnapshot(v10);
    const v10Dry = runCli(preload, ['migrate', '--dry-run', '--json'], v10);
    const v10Plan = migrateJson(v10Dry);
    const knowledgeMoves = v10Plan?.moves.filter((move) => move.path.includes('/knowledge')) ?? [];
    assert(
      v10Dry.status === 0 &&
        v10Plan?.status === 'planned' &&
        knowledgeMoves.some(
          (move) => move.path === '.cursor/skills/knowledge' && move.kind === 'ide-knowledge' && move.type === 'folder' && !move.prune,
        ) &&
        JSON.stringify(
          knowledgeMoves
            .filter((move) => move.path.startsWith('.claude/'))
            .map((move) => move.path)
            .toSorted(),
        ) === JSON.stringify(claudeKnowledgeFiles.toSorted()) &&
        knowledgeMoves
          .filter((move) => move.path.startsWith('.claude/'))
          .every((move) => move.kind === 'ide-knowledge' && move.type === 'file' && move.prune === '.claude/skills/knowledge'),
      "SKF 10's knowledge/, --dry-run --json: Cursor's moves whole, Claude Code's file by file around the user's note",
      JSON.stringify(knowledgeMoves),
    );
    assert(
      JSON.stringify(v10Plan?.kept) === '[".claude/skills/knowledge/my-notes.md"]',
      "SKF 10's knowledge/, --dry-run --json: the plan keeps the user's note, and only it",
      JSON.stringify(v10Plan?.kept),
    );
    const v10DryText = runCli(preload, ['migrate', '--dry-run'], v10);
    assert(
      v10DryText.status === 0 &&
        v10DryText.stdout.includes('\n  .cursor/skills/knowledge/\n') &&
        v10DryText.stdout.includes('\n  .claude/skills/knowledge/skf-knowledge-index.csv\n') &&
        v10DryText.stdout.includes('Left in place, not files Skill Forge 12 installed:\n  .claude/skills/knowledge/my-notes.md'),
      "SKF 10's knowledge/, --dry-run: the plan lists the knowledge/ moves and the note it leaves",
      v10DryText.output,
    );
    assert(JSON.stringify(await projectSnapshot(v10)) === JSON.stringify(v10Before), "SKF 10's knowledge/, --dry-run: nothing changes");
    const v10Run = runCli(preload, ['migrate', '--yes', '--json'], v10);
    const v10Applied = migrateJson(v10Run);
    assert(
      v10Run.status === 0 &&
        v10Applied?.status === 'migrated' &&
        v10Applied.checks.no_ide_leftovers === true &&
        JSON.stringify(v10Applied.checks.ide_leftovers) === '[]',
      "SKF 10's knowledge/, --yes: the migration runs and the IDE leftovers check passes",
      v10Run.output,
    );
    const backupHolds = [];
    for (const [file, bytes] of knowledgeBytes) {
      backupHolds.push(
        !(await fs.pathExists(path.join(v10, file))) && (await fs.readFile(path.join(v10, v10Applied.backup, file))).equals(bytes),
      );
    }
    assert(
      backupHolds.length > 0 && backupHolds.every(Boolean),
      "SKF 10's knowledge/, --yes: every knowledge/ copy SKF installed is in the backup, byte for byte, and gone from its skills folder",
      JSON.stringify(backupHolds),
    );
    assert(
      (await fs.readFile(knowledgeNote, 'utf8')) === 'my own knowledge notes\n' &&
        JSON.stringify(await filesUnder(path.join(v10, '.claude', 'skills', 'knowledge'))) === '["my-notes.md"]' &&
        !(await fs.pathExists(cursorKnowledge)),
      "SKF 10's knowledge/, --yes: the user's note stays alone in knowledge/, and Cursor's knowledge/ is gone",
      JSON.stringify(await filesUnder(path.join(v10, '.claude', 'skills', 'knowledge'))),
    );
    const v10Report = JSON.parse(await fs.readFile(path.join(v10, v10Applied.backup, 'skf-migrate-report.json'), 'utf8'));
    assert(
      v10Report.kept.includes('.claude/skills/knowledge/my-notes.md'),
      "SKF 10's knowledge/, --yes: the report names the note as kept",
      JSON.stringify(v10Report.kept),
    );
    const v10Again = runCli(preload, ['migrate', '--dry-run', '--json'], v10);
    assert(
      v10Again.status === 0 && migrateJson(v10Again)?.status === 'nothing-to-do',
      "SKF 10's knowledge/: a second run has nothing to do",
      v10Again.output,
    );
    // A project a migrate of 14.0.2 or earlier left knowledge/ in: it moved _bmad/skf/ and the manifest into the
    // backup, so migrate compares the folder with the backup's _bmad/skf/knowledge/ and moves it as before.
    const { getStatus: statusOf } = require('../tools/cli/commands/status');
    const cursorFiles = [...knowledgeBytes].filter(([file]) => file.startsWith('.cursor/'));
    await fs.copy(path.join(v10, v10Applied.backup, '.cursor', 'skills', 'knowledge'), cursorKnowledge);
    const cursorMove = JSON.stringify([{ path: '.cursor/skills/knowledge', kind: 'ide-knowledge', type: 'folder' }]);
    const leftBehind = runCli(preload, ['migrate', '--dry-run', '--json'], v10);
    const leftBehindJson = migrateJson(leftBehind);
    const leftBehindStatus = await statusOf(v10, { resolve: false });
    assert(
      leftBehind.status === 0 &&
        leftBehindJson?.status === 'planned' &&
        JSON.stringify(leftBehindJson.moves) === cursorMove &&
        JSON.stringify(leftBehindStatus.leftovers) === '[".cursor/skills/knowledge/"]',
      'knowledge/ an earlier migrate left: migrate plans its move, compared with the backup, and status lists the folder',
      `${leftBehind.output}\n${leftBehindStatus.leftovers.join(', ')}`,
    );
    const leftBehindRun = runCli(preload, ['migrate', '--yes', '--json'], v10);
    const leftBehindApplied = migrateJson(leftBehindRun);
    const movedAgain = [];
    for (const [file, bytes] of cursorFiles) {
      movedAgain.push((await fs.readFile(path.join(v10, leftBehindApplied?.backup ?? '-', file)).catch(() => null))?.equals(bytes));
    }
    assert(
      leftBehindRun.status === 0 &&
        leftBehindApplied?.status === 'migrated' &&
        leftBehindApplied.checks.no_ide_leftovers === true &&
        leftBehindApplied.backup !== v10Applied.backup &&
        movedAgain.length > 0 &&
        movedAgain.every(Boolean) &&
        !(await fs.pathExists(cursorKnowledge)) &&
        (await fs.readFile(knowledgeNote, 'utf8')) === 'my own knowledge notes\n',
      'knowledge/ an earlier migrate left, --yes: it moves into a new backup, byte for byte, the checks pass and the note stays',
      leftBehindRun.output,
    );
    // The reference is the newest backup that holds _bmad/skf/knowledge/: the run above made a newer one without it.
    await fs.copy(path.join(v10, leftBehindApplied.backup, '.cursor', 'skills', 'knowledge'), cursorKnowledge);
    const fromOlder = migrateJson(runCli(preload, ['migrate', '--dry-run', '--json'], v10));
    assert(
      fromOlder?.status === 'planned' && JSON.stringify(fromOlder.moves) === cursorMove,
      'knowledge/ an earlier migrate left: the newest backup without _bmad/skf/knowledge/ is passed over for one with it',
      JSON.stringify(fromOlder),
    );
    // With no copy of _bmad/skf/knowledge/ left (the backups deleted), nothing says which files there Skill Forge
    // installed: migrate and status name the whole folder and say why migrate leaves it, never that bytes differ.
    await fs.remove(path.join(v10, v10Applied.backup));
    await fs.remove(path.join(v10, leftBehindApplied.backup));
    const noCopyReason =
      'migrate has no copy of the files Skill Forge installed in .cursor/skills/knowledge/ to compare with, so it leaves that folder: move or delete it yourself if it holds nothing of yours.';
    const noCopy = runCli(preload, ['migrate', '--dry-run', '--json'], v10);
    const noCopyText = runCli(preload, ['migrate', '--dry-run'], v10);
    assert(
      noCopy.status === 1 &&
        migrateJson(noCopy)?.status === 'leftovers' &&
        JSON.stringify(migrateJson(noCopy).leftovers) === '[".cursor/skills/knowledge/"]',
      'knowledge/ with no copy to compare with: migrate reports leftovers naming the folder, not its index alone',
      noCopy.output,
    );
    assert(
      noCopyText.status === 1 &&
        noCopyText.stdout.includes('\n  .cursor/skills/knowledge/\n') &&
        noCopyText.stdout.includes(noCopyReason) &&
        noCopyText.stdout.includes('Until none is left, bmad migrate skf keeps offering this migration.') &&
        !noCopyText.stdout.includes('bytes differ'),
      'knowledge/ with no copy to compare with, as text: migrate names the folder and the reason it leaves it',
      noCopyText.output,
    );
    const noCopyStatus = runCli(preload, ['status'], v10);
    assert(
      noCopyStatus.status === 0 &&
        noCopyStatus.stdout.includes('\n    .cursor/skills/knowledge/\n') &&
        noCopyStatus.stdout.includes(`    ${noCopyReason}`) &&
        !noCopyStatus.stdout.includes('skf-knowledge-index.csv') &&
        !noCopyStatus.stdout.includes('Move them into a backup'),
      'knowledge/ with no copy to compare with: status lists the folder with the same reason, and does not send the user to migrate',
      noCopyStatus.output,
    );

    // An older SKF 12 copy no manifest lists, with other bytes: it stays, the checks say so, and the run exits 1.
    const stale = path.join(root, 'stale');
    await makeV13Project(stale);
    const stalePreflight = path.join(stale, '.agents', 'skills', 'shared', 'scripts', 'skf-preflight.py');
    await fs.outputFile(stalePreflight, '# skf-preflight.py from an older Skill Forge 12\n');
    const first = runCli(preload, ['migrate', '--yes', '--json'], stale);
    const firstJson = migrateJson(first);
    assert(
      first.status === 1 &&
        firstJson?.status === 'migrated' &&
        firstJson.checks.no_ide_leftovers === false &&
        firstJson.checks.ide_leftovers.includes('.agents/skills/shared/scripts/skf-preflight.py'),
      'a check fails: the run exits 1, and the JSON still says migrated, with the check and the file it names',
      first.output,
    );
    for (const args of [
      ['--dry-run', '--json'],
      ['--yes', '--json'],
    ]) {
      const before = await projectSnapshot(stale);
      const again = runCli(preload, ['migrate', ...args], stale);
      const json = migrateJson(again);
      assert(
        again.status === 1 &&
          json?.status === 'leftovers' &&
          JSON.stringify(json.leftovers) === '[".agents/skills/shared/scripts/skf-preflight.py"]' &&
          json.backup === null,
        `a second run, ${args[0]}: status leftovers, exit 1, naming the file, not nothing-to-do`,
        again.output,
      );
      assert(JSON.stringify(await projectSnapshot(stale)) === JSON.stringify(before), `a second run, ${args[0]}: nothing changes`);
    }
    const staleText = runCli(preload, ['migrate', '--yes'], stale);
    assert(
      staleText.status === 1 &&
        staleText.stdout.includes('Nothing left to move, but these Skill Forge 12 files are still here:') &&
        staleText.stdout.includes('  .agents/skills/shared/scripts/skf-preflight.py') &&
        !staleText.stdout.includes('Nothing to do'),
      'a second run, as text: it lists the file and says migrate leaves it',
      staleText.output,
    );
    await fs.remove(path.join(stale, '.agents'));
    const done = runCli(preload, ['migrate', '--dry-run', '--json'], stale);
    assert(
      done.status === 0 && migrateJson(done)?.status === 'nothing-to-do',
      'once the user moved it: nothing to do, exit 0',
      done.output,
    );

    // The skills CLI's symlink layout: each SKF 13 skill in .agents/skills/, linked from .claude/skills/ and
    // .cursor/skills/, and one platform's skills folder a link to another's. migrate never follows a link into an
    // SKF 13 skill, plans a linked folder once, and leaves every link and SKF 13 skill where it is.
    if (IS_WINDOWS) {
      console.log(`${colors.dim}  symlinked skills folders: skipped on Windows${colors.reset}`);
    } else {
      const linked = path.join(root, 'linked');
      await makeV13Project(linked);
      const claude = path.join(linked, '.claude', 'skills');
      const agents = path.join(linked, '.agents', 'skills');
      const skf13 = ['skf-forger', 'skf-init-forge', 'bmod-skf'];
      for (const name of skf13) {
        await fs.move(path.join(claude, name), path.join(agents, name));
        await fs.symlink(path.join('..', '..', '.agents', 'skills', name), path.join(claude, name));
      }
      await fs.remove(path.join(linked, '.cursor', 'skills', 'skf-forger'));
      await fs.symlink(path.join('..', '..', '.agents', 'skills', 'skf-forger'), path.join(linked, '.cursor', 'skills', 'skf-forger'));
      await fs.ensureDir(path.join(linked, '.windsurf'));
      await fs.symlink(path.join('..', '.claude', 'skills'), path.join(linked, '.windsurf', 'skills'));
      const linkedPlan = migrateJson(runCli(preload, ['migrate', '--dry-run', '--json'], linked));
      const planned = linkedPlan?.moves.map((move) => move.path) ?? [];
      assert(
        linkedPlan?.status === 'planned' &&
          planned.includes('.claude/skills/skf-setup') &&
          planned.includes('.cursor/skills/skf-setup') &&
          !planned.some((entry) => entry.startsWith('.agents/') || entry.startsWith('.windsurf/')) &&
          !planned.some((entry) => skf13.some((name) => entry === `.claude/skills/${name}` || entry === `.cursor/skills/${name}`)),
        'symlinked skills folders: the plan moves the SKF 12 copies, no SKF 13 skill or link, and a linked folder once',
        JSON.stringify(planned),
      );
      const linkedRun = runCli(preload, ['migrate', '--yes', '--json'], linked);
      assert(
        linkedRun.status === 0 && migrateJson(linkedRun)?.status === 'migrated',
        'symlinked skills folders: the migration runs',
        linkedRun.output,
      );
      const stays = [];
      for (const name of skf13) {
        stays.push(
          (await fs.pathExists(path.join(agents, name, 'bmod.toml'))) && (await fs.lstat(path.join(claude, name))).isSymbolicLink(),
        );
      }
      stays.push(
        (await fs.lstat(path.join(linked, '.cursor', 'skills', 'skf-forger'))).isSymbolicLink(),
        (await fs.lstat(path.join(linked, '.windsurf', 'skills'))).isSymbolicLink(),
      );
      assert(stays.every(Boolean), 'symlinked skills folders: every SKF 13 skill and every link stays', JSON.stringify(stays));
      const linkedAgain = runCli(preload, ['migrate', '--dry-run', '--json'], linked);
      assert(
        linkedAgain.status === 0 && migrateJson(linkedAgain)?.status === 'nothing-to-do',
        'symlinked skills folders: a second run has nothing to do',
        linkedAgain.output,
      );
    }

    // A backup folder of the same minute is never reused: the next name gets -2, then -3.
    const { applyMigration, planMigration } = require('../tools/cli/lib/migrate');
    const sameMinute = path.join(root, 'same-minute');
    await makeV13Project(sameMinute);
    const now = new Date(2026, 11, 10, 9, 5);
    const taken = '.skf-v12-backup-20261210-0905';
    await fs.ensureDir(path.join(sameMinute, taken));
    const secondPlan = await planMigration(sameMinute, { now });
    await fs.ensureDir(path.join(sameMinute, `${taken}-2`));
    const thirdPlan = await planMigration(sameMinute, { now });
    await fs.remove(path.join(sameMinute, `${taken}-2`));
    assert(
      secondPlan.backup === `${taken}-2` && thirdPlan.backup === `${taken}-3`,
      'a backup folder of the same minute exists: the plan names the next one, -2 then -3',
      `${secondPlan.backup} ${thirdPlan.backup}`,
    );
    const sameMinuteResult = await applyMigration(secondPlan);
    assert(
      sameMinuteResult.failed === null &&
        (await fs.pathExists(path.join(sameMinute, `${taken}-2`, 'skf-migrate-report.json'))) &&
        (await fs.readdir(path.join(sameMinute, taken))).length === 0,
      'a backup folder of the same minute exists: the migration writes into the -2 one and leaves the first as it was',
      JSON.stringify(sameMinuteResult.failed),
    );

    // BMAD v6 wrote [modules.skf] for Skill Forge 12 as a custom module. Before bmad setup skf, status names setup, not migrate.
    const custom = path.join(root, 'v6-custom');
    await makeV6CustomModuleProject(custom);
    const noTools = path.join(root, 'no-tools');
    await fs.ensureDir(noTools);
    const customStatus = runCli(preload, ['status'], custom, envWithPath(noTools));
    assert(
      customStatus.status === 0 &&
        customStatus.stdout.includes('not set up') &&
        customStatus.stdout.includes('Ask the bmad skill to run "bmad setup skf", then run npx bmad-module-skill-forge@') &&
        customStatus.stdout.includes(`then run ${MIGRATE_BY_HAND}`) &&
        !customStatus.stdout.includes('Move them into a backup'),
      'a BMAD v6 custom-module table: status says to run bmad setup skf, then migrate, not to migrate now',
      customStatus.stdout,
    );
    // BMAD v6.12 left "{project-root}/{value}" unfilled: status reads it as unset, so the sidecar is the default.
    assert(
      /Sidecar: +_bmad\/_memory\/forger-sidecar\/ /.test(customStatus.stdout) && !customStatus.stdout.includes('{value}/'),
      'the unfilled {value} sidecar: status shows the default sidecar folder, not {value}/',
      customStatus.stdout,
    );
    // With Python, status reads [modules.skf] through the resolver and marks the template it prints.
    await fs.outputFile(path.join(custom, '_bmad', 'custom', 'config.toml'), '[modules.skf]\nsnippet_skill_root_override = ""\n');
    const resolved = runCli(preload, ['status'], custom);
    // Every value starts in one column, the longest key's included, at least two spaces after its colon.
    const configLines = resolved.stdout.split('\n').filter((line) => /^ {4}[a-z_]+: +\S/.test(line));
    const columns = new Set(configLines.map((line) => line.indexOf(':') + 1 + line.slice(line.indexOf(':') + 1).search(/\S/)));
    assert(
      configLines.some((line) => line.startsWith('    snippet_skill_root_override:  ""')) && configLines.length >= 5 && columns.size === 1,
      'status: the [modules.skf] values line up, snippet_skill_root_override with two spaces after its colon',
      configLines.join('\n'),
    );
    assert(
      resolved.stdout.includes('"{project-root}/{value}"  (a template BMAD v6 left unfilled: read as unset)') &&
        /Sidecar: +_bmad\/_memory\/forger-sidecar\/ /.test(resolved.stdout),
      'the unfilled {value} sidecar, values read: status marks the template and still shows the default sidecar',
      resolved.stdout,
    );
    const install = runCli(preload, ['install'], custom, envWithPath(noTools));
    assert(
      install.stdout.includes('and not set up yet') && install.stdout.includes('bmad setup skf'),
      'a BMAD v6 custom-module table: install prints the setup steps left',
      install.stdout,
    );
    // After bmad setup skf, which keeps the template: SKF 13's preflight halts on it, so migrate puts the default in its place.
    const setUp = path.join(root, 'v6-custom-set-up');
    await makeV6CustomModuleProject(setUp, { setUp: true });
    const setUpPlan = migrateJson(runCli(preload, ['migrate', '--dry-run', '--json'], setUp));
    const sidecarRestore = setUpPlan?.restores.find((restore) => restore.key === 'sidecar_path');
    assert(
      setUpPlan?.status === 'planned' &&
        sidecarRestore?.value === '{project-root}/_bmad/_memory/forger-sidecar' &&
        sidecarRestore.effective === '{project-root}/{value}' &&
        sidecarRestore.unusable === true &&
        sidecarRestore.source === 'default',
      "after setup: the plan restores the default sidecar_path over the template, though SKF 12's value is the same template",
      JSON.stringify(setUpPlan),
    );
    const setUpText = runCli(preload, ['migrate', '--dry-run'], setUp);
    assert(
      setUpText.stdout.includes(
        'Replace these values Skill Forge 13 or later cannot use with its defaults, under [modules.skf] in _bmad/custom/config.toml:\n' +
          '  sidecar_path = "{project-root}/_bmad/_memory/forger-sidecar"  (now "{project-root}/{value}")',
      ) && !setUpText.stdout.includes('Restore these Skill Forge 12 settings'),
      'after setup, as text: the default in place of the template is a value replaced, not a Skill Forge 12 setting restored',
      setUpText.stdout,
    );
    assert(
      JSON.stringify(setUpPlan?.moves.map((move) => move.path).toSorted()) ===
        JSON.stringify(['.claude/skills/skf-setup', '_bmad/skf/config.yaml', '_bmad/skf/module-help.csv']),
      'after setup: the plan moves config.yaml, module-help.csv and the SKF 12 skf-setup copy',
      JSON.stringify(setUpPlan?.moves),
    );
    const applied6 = runCli(preload, ['migrate', '--yes', '--json'], setUp);
    const applied6Json = migrateJson(applied6);
    assert(
      applied6.status === 0 &&
        applied6Json?.status === 'migrated' &&
        applied6Json.effective?.sidecar_path === '{project-root}/_bmad/_memory/forger-sidecar' &&
        applied6Json.checks.preflight_config_ok === true &&
        applied6Json.checks.preflight.status === 'ok',
      "after setup, applied: the sidecar reads back as the default, and preflight's config check passes",
      applied6.output,
    );
    const custom6 = await fs.readFile(path.join(setUp, '_bmad', 'custom', 'config.toml'), 'utf8').catch(() => '');
    assert(
      custom6.startsWith(
        '# Values Skill Forge 13 or later cannot use replaced with its defaults by npx bmad-module-skill-forge migrate (',
      ) && !custom6.includes('Skill Forge 12 values restored'),
      'after setup, applied: the comment in _bmad/custom/config.toml says a default replaced a value, not that SKF 12 values were restored',
      custom6,
    );
    const again6 = runCli(preload, ['migrate', '--dry-run', '--json'], setUp);
    assert(
      again6.status === 0 && migrateJson(again6)?.status === 'nothing-to-do',
      'after setup, a second dry run: nothing to do',
      again6.output,
    );

    // Nothing to restore: the text plan still says the settings were compared, as the JSON's "restores": [] does.
    const fixedSidecar = '[modules.skf]\nsidecar_path = "{project-root}/_bmad/_memory/forger-sidecar"\n';
    const matching = path.join(root, 'v6-custom-matching');
    await makeV6CustomModuleProject(matching, { setUp: true });
    await fs.outputFile(path.join(matching, '_bmad', 'custom', 'config.toml'), fixedSidecar);
    const matchingPlan = migrateJson(runCli(preload, ['migrate', '--dry-run', '--json'], matching));
    const matchingText = runCli(preload, ['migrate', '--dry-run'], matching);
    assert(
      matchingPlan?.restores.length === 0 &&
        matchingText.stdout.includes(
          'Settings: none to restore. Every Skill Forge 12 value already matches [modules.skf], or a note below says why it stays.',
        ),
      'no setting to restore: the text plan says so in a Settings line',
      matchingText.stdout,
    );
    const noConfig = path.join(root, 'v6-custom-no-config');
    await makeV6CustomModuleProject(noConfig, { setUp: true });
    await fs.outputFile(path.join(noConfig, '_bmad', 'custom', 'config.toml'), fixedSidecar);
    await fs.remove(path.join(noConfig, '_bmad', 'skf', 'config.yaml'));
    const noConfigText = runCli(preload, ['migrate', '--dry-run'], noConfig);
    assert(
      noConfigText.stdout.includes('Settings: none to restore, as there is no Skill Forge 12 _bmad/skf/config.yaml to read.'),
      'no SKF 12 config.yaml: the Settings line says there was nothing to read',
      noConfigText.stdout,
    );
    // A config.yaml that is there but does not parse, or cannot be read, is not "no config.yaml": the Settings
    // line says why nothing was restored, and a warning gives the cause.
    const badConfig = path.join(root, 'v6-custom-bad-config');
    await makeV6CustomModuleProject(badConfig, { setUp: true });
    await fs.outputFile(path.join(badConfig, '_bmad', 'custom', 'config.toml'), fixedSidecar);
    await fs.writeFile(path.join(badConfig, '_bmad', 'skf', 'config.yaml'), 'user_name: [unclosed\n');
    const badConfigText = runCli(preload, ['migrate', '--dry-run'], badConfig);
    assert(
      badConfigText.stdout.includes(
        "Settings: none restored, as Skill Forge 12's _bmad/skf/config.yaml does not parse: see the warning below.",
      ) &&
        badConfigText.stdout.includes('Warning: _bmad/skf/config.yaml does not parse') &&
        !badConfigText.stdout.includes('there is no Skill Forge 12'),
      'an SKF 12 config.yaml that does not parse: the Settings line says so, not that there is none',
      badConfigText.stdout,
    );
    if (IS_WINDOWS || (typeof process.getuid === 'function' && process.getuid() === 0)) {
      console.log(`${colors.dim}  unreadable config.yaml: skipped on Windows and as root${colors.reset}`);
    } else {
      const lockedConfig = path.join(root, 'v6-custom-locked-config');
      await makeV6CustomModuleProject(lockedConfig, { setUp: true });
      await fs.outputFile(path.join(lockedConfig, '_bmad', 'custom', 'config.toml'), fixedSidecar);
      const lockedFile = path.join(lockedConfig, '_bmad', 'skf', 'config.yaml');
      await fs.chmod(lockedFile, 0o000);
      let lockedText;
      try {
        lockedText = runCli(preload, ['migrate', '--dry-run'], lockedConfig);
      } finally {
        await fs.chmod(lockedFile, 0o644);
      }
      assert(
        lockedText.stdout.includes(
          "Settings: none restored, as Skill Forge 12's _bmad/skf/config.yaml could not be read: see the warning below.",
        ) &&
          lockedText.stdout.includes('Warning: _bmad/skf/config.yaml could not be read, so none of its values is restored') &&
          !lockedText.stdout.includes('there is no Skill Forge 12'),
        'an SKF 12 config.yaml that cannot be read: the Settings line and a warning say so, not that there is none',
        lockedText.stdout,
      );
    }

    // An empty sidecar_path with no Skill Forge 12 left (a migration an earlier helper ran): migrate repairs it.
    const emptySidecar = path.join(root, 'empty-sidecar-13');
    await makeV13Project(emptySidecar, { v12: false });
    await fs.appendFile(path.join(emptySidecar, '_bmad', 'config.toml'), 'sidecar_path = ""\n');
    const emptyPlan = migrateJson(runCli(preload, ['migrate', '--dry-run', '--json'], emptySidecar));
    assert(
      emptyPlan?.status === 'planned' &&
        JSON.stringify(emptyPlan.restores.map((restore) => [restore.key, restore.value, restore.unusable])) ===
          '[["sidecar_path","{project-root}/_bmad/_memory/forger-sidecar",true]]' &&
        emptyPlan.moves.length === 0,
      'an empty sidecar_path, no SKF 12 files: the plan restores the default sidecar and moves nothing',
      JSON.stringify(emptyPlan),
    );
    const emptyRun = runCli(preload, ['migrate', '--yes', '--json'], emptySidecar);
    assert(
      emptyRun.status === 0 && migrateJson(emptyRun)?.checks.preflight_config_ok === true,
      'an empty sidecar_path, applied: preflight passes',
      emptyRun.output,
    );
    // The same as text, with BMAD v6's unfilled template: no Skill Forge 12 config.yaml, so the default is a
    // replacement, not a Skill Forge 12 setting restored, in the plan, the done line and the comment it writes.
    const templateOnly = path.join(root, 'template-sidecar-13');
    await makeV13Project(templateOnly, { v12: false });
    await fs.appendFile(path.join(templateOnly, '_bmad', 'config.toml'), 'sidecar_path = "{project-root}/{value}"\n');
    const templatePlan = runCli(preload, ['migrate', '--dry-run'], templateOnly);
    assert(
      templatePlan.status === 0 &&
        templatePlan.stdout.includes('Settings: none to restore, as there is no Skill Forge 12 _bmad/skf/config.yaml to read.') &&
        templatePlan.stdout.includes('Replace these values Skill Forge 13 or later cannot use with its defaults, under [modules.skf]') &&
        !templatePlan.stdout.includes('Restore these Skill Forge 12 settings'),
      'no SKF 12 config.yaml, the template sidecar: the plan replaces it with the default and restores no Skill Forge 12 setting',
      templatePlan.stdout,
    );
    const templateRun = runCli(preload, ['migrate', '--yes'], templateOnly);
    assert(
      templateRun.status === 0 &&
        templateRun.stdout.includes(
          '1 value Skill Forge 13 or later cannot use replaced with its default in _bmad/custom/config.toml, read back through resolve_config.py.',
        ) &&
        !templateRun.stdout.includes('settings restored'),
      'no SKF 12 config.yaml, the template sidecar, applied: the done line says a value was replaced, not settings restored',
      templateRun.output,
    );
    const templateConfig = await fs.readFile(path.join(templateOnly, '_bmad', 'custom', 'config.toml'), 'utf8').catch(() => '');
    assert(
      templateConfig.startsWith(
        '# Values Skill Forge 13 or later cannot use replaced with its defaults by npx bmad-module-skill-forge migrate (',
      ),
      'no SKF 12 config.yaml, the template sidecar, applied: the comment it writes names a replacement',
      templateConfig,
    );

    // The unusable value sits in config.user.toml, above the layer migrate writes: nothing to migrate, but SKF cannot start.
    const userLayer = path.join(root, 'user-layer');
    await makeV13Project(userLayer, { v12: false });
    await fs.outputFile(path.join(userLayer, '_bmad', 'custom', 'config.user.toml'), '[modules.skf]\nsidecar_path = ""\n');
    const userRun = runCli(preload, ['migrate', '--dry-run', '--json'], userLayer);
    const userJson = migrateJson(userRun);
    assert(
      userRun.status === 1 &&
        userJson?.status === 'config-error' &&
        userJson.preflight?.code === 'SIDECAR_UNDEFINED' &&
        userJson.restores.length === 0 &&
        userJson.notes.some((note) =>
          note.includes('in _bmad/custom/config.user.toml, a value Skill Forge 13 or later cannot use: set it there'),
        ),
      'an empty sidecar_path in config.user.toml: config-error, exit 1, preflight code, and a note to fix it there, not nothing-to-do',
      userRun.output,
    );
    const userText = runCli(preload, ['migrate', '--dry-run'], userLayer);
    assert(
      userText.status === 1 &&
        userText.stdout.includes('Nothing left to migrate, but Skill Forge 13 or later cannot start') &&
        userText.stdout.includes('SIDECAR_UNDEFINED: Cannot initialize.'),
      'config-error, as text: it says SKF cannot start and gives the preflight code and message',
      userText.output,
    );
    // The preflight message migrate relays names the file that can fix a value there: neither the line in
    // _bmad/custom/config.toml nor migrate reaches past config.user.toml (#1315).
    const userRemedy =
      'If _bmad/custom/config.user.toml sets sidecar_path, set it there instead: that file overrides the others, and the migration does not write it.';
    assert(
      userText.stdout.includes(userRemedy) && userJson?.preflight?.error?.endsWith(userRemedy),
      'config-error, a value in config.user.toml: the relayed preflight remedy says to set it in that file',
      userText.stdout,
    );
    // status's hint follows what migrate does: a value in config.user.toml is the user's to fix there, and migrate
    // puts the Skill Forge 12 value, when usable, or else the default in place of one in a lower layer.
    const { getStatus, statusLines } = require('../tools/cli/commands/status');
    const statusText = async (dir) =>
      statusLines(await getStatus(dir))
        .join('\n')
        .replaceAll(ANSI, '');
    const userHint = await statusText(userLayer);
    assert(
      userHint.includes('Set sidecar_path yourself in _bmad/custom/config.user.toml: migrate does not write that file') &&
        !userHint.includes('migrate --dry-run'),
      'an empty sidecar_path in config.user.toml: status says to fix it there, not to run migrate',
      userHint,
    );
    const lowerLayer = path.join(root, 'lower-layer');
    await makeV13Project(lowerLayer, { v12: false });
    await fs.appendFile(path.join(lowerLayer, '_bmad', 'config.toml'), 'sidecar_path = ""\n');
    const lowerHint = await statusText(lowerLayer);
    assert(
      lowerHint.includes(
        `Run ${MIGRATE_BY_HAND}: it replaces each such value with the Skill Forge 12 value when that one is usable, else with the default.`,
      ) && !lowerHint.includes('config.user.toml'),
      'an empty sidecar_path in _bmad/config.toml: status says migrate replaces it with the Skill Forge 12 value or the default',
      lowerHint,
    );
    // skf-preflight.py's remedy and the docs (test/test-skf-user-docs.py's MIGRATE_DRY_RUN, which pins the docs to it)
    // give one migrate command: the form steps.js builds, which status gives above, so none can drift (#1315). Being
    // text, they name the major the tree is released as: this package's, or the next one while that major's release
    // is pending, since its docs merge before the release bumps package.json. A pending major is one whose lead
    // fragment, changes/lead-<major>-0-0.yaml, is in the tree; released fragments stay in changes/, so once
    // package.json holds that major no lead names the one after it and the pin must be this package's again.
    // steps.js gives the same words at that major.
    const { preflightConfig } = require('../tools/cli/lib/python');
    const lowerPreflight = preflightConfig(PYTHON, lowerLayer);
    const docsDryRun = docsConstant('MIGRATE_DRY_RUN');
    const docsForm = `${docsDryRun}, then the same with --yes, from the project folder`;
    const docsMajor = Number(/^npx bmad-module-skill-forge@(\d+) migrate --dry-run$/.exec(docsDryRun ?? '')?.[1]);
    const packageMajor = Number(PACKAGE_VERSION.split('.')[0]);
    const nextMajorPending = fs.existsSync(path.join(__dirname, '..', 'changes', `lead-${packageMajor + 1}-0-0.yaml`));
    const { commands: stepCommands } = require('../tools/cli/lib/steps');
    assert(
      (docsMajor === packageMajor || (nextMajorPending && docsMajor === packageMajor + 1)) &&
        stepCommands(`${docsMajor}.0.0`).migrateByHand === docsForm &&
        stepCommands().migrateByHand === MIGRATE_BY_HAND &&
        lowerPreflight.code === 'SIDECAR_UNDEFINED' &&
        lowerPreflight.error?.includes(
          `under [modules.skf] in _bmad/custom/config.toml, or run Skill Forge's migration (${docsForm}), and retry.`,
        ),
      "the docs' migrate command (MIGRATE_DRY_RUN), then --yes, from the project folder, at this package's major or a pending next one: steps.js builds it at that major, and skf-preflight.py's remedy gives it",
      JSON.stringify({ docsDryRun, packageMajor, nextMajorPending, preflight: lowerPreflight.error }),
    );
    // uninstall gives the helper's form as well: beside a Skill Forge 13 install with Skill Forge 12 files left, and in
    // its refusal to remove a Skill Forge 12 install that Skill Forge 13 uses. No bare migrate command is left to drift
    // (#1315).
    const driftRefused = path.join(root, 'drift-uninstall-refused');
    await makeV13Project(driftRefused);
    const driftRefusedRun = runCli(preload, ['uninstall'], driftRefused);
    const driftLeft = path.join(root, 'drift-uninstall-left');
    await makeV13Project(driftLeft);
    await fs.remove(path.join(driftLeft, '_bmad', '_config', 'skf-manifest.yaml'));
    const driftLeftRun = runCli(preload, ['uninstall'], driftLeft);
    const { SkillsCliInstallError } = require('../tools/cli/lib/ide-skills');
    const driftRefusal = new SkillsCliInstallError(['.claude/skills/bmod-skf/bmod.toml']).message;
    const bareMigrate = (output) => /bmad-module-skill-forge(?:@\S+)? migrate/.test(output.replaceAll(MIGRATE_BY_HAND, ''));
    assert(
      driftRefusedRun.status === 1 &&
        driftRefusedRun.output.includes(`Move the Skill Forge 12 files into a backup instead: run ${MIGRATE_BY_HAND}.`) &&
        driftLeftRun.status === 0 &&
        driftLeftRun.output.includes(`Skill Forge 12 files are left too: move them into a backup first. Run ${MIGRATE_BY_HAND}.`) &&
        driftRefusal.includes(`run ${MIGRATE_BY_HAND}.`) &&
        driftRefusal.includes(`ask the bmad skill to remove module skf, then run "${SKILLS} remove".`) &&
        ![driftRefusedRun.output, driftLeftRun.output, driftRefusal].some(bareMigrate),
      "the helper's migrate command, the docs' form at this package's major: uninstall and its refusal give it, and no other migrate command",
      `${driftRefusedRun.output}\n${driftLeftRun.output}\n${driftRefusal}`,
    );
    // The same, with Skill Forge 12 files to move: the migration runs, and its preflight check fails, so it exits 1.
    const userV12 = path.join(root, 'user-layer-v12');
    await makeV13Project(userV12);
    await fs.outputFile(path.join(userV12, '_bmad', 'custom', 'config.user.toml'), '[modules.skf]\nsidecar_path = ""\n');
    const userV12Run = runCli(preload, ['migrate', '--yes', '--json'], userV12);
    const userV12Json = migrateJson(userV12Run);
    assert(
      userV12Run.status === 1 &&
        userV12Json?.status === 'migrated' &&
        userV12Json.checks.preflight_config_ok === false &&
        userV12Json.checks.preflight.code === 'SIDECAR_UNDEFINED',
      'a migration that leaves a config SKF cannot start with: migrated, exit 1, the preflight check false with its code',
      userV12Run.output,
    );
  } catch (error) {
    assert(false, 'migrate leftovers complete without error', error.stack);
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
    await testPromptsWithoutUnicode();
    testCliHelpName();
    await testCliStartsNoProbeWithoutReport();
    await testToolReport();
    await testToolReportHangingStub();
    await testToolReportIgnoresProjectBinaries();
    await testToolReportWindowsShims();
    await testCompareVersions();
    await testTesslVersionFromItsBinary();
    await testUninstallCleansUp();
    await testProjectRootFolderValues();
    await testUninstallGuardedRemoval();
    await testIdeSkillFoldersKeepUserFiles();
    await testUninstallWithSkillsCliInstall();
    await testMigrateFailures();
    await testMigrateLeftoversAndUserFiles();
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
