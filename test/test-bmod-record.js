/**
 * Tests for the module record, skills/bmod-skf/, and what must stay in step with it
 *
 * - `[bmod] scripts` lists every file under skills/bmod-skf/scripts/, as
 *   tools/gen-bmod-scripts.js writes it (`--check` passes), and the generator
 *   itself, on throwaway records: where it puts the list, a second run that
 *   changes nothing, and what `--check` refuses.
 * - .claude-plugin/marketplace.json lists the record and every member of
 *   `[bmod] skills`, and carries the package.json version.
 * - tools/cli/lib/v13-defaults.js, the copy of the record's defaults the npm
 *   CLI carries, equals the record's question defaults and config defaults,
 *   all 7 keys. `ides` is compared after the normalization skf-preflight.py's
 *   `_ides` applies (a list of names, or one comma-separated string), because
 *   BMAD's bmod.toml takes no list as a default while the CLI keeps one.
 * - The install messages, and migration-1.toml, the SKF 12 to 13 migration
 *   `bmad migrate skf` runs: it has every key BMAD's knowledge.py reads, its
 *   guide runs the helper CLI's `migrate` with flags the CLI has, its detect
 *   signals are the ones the CLI finds on test/fixtures/v12-install, and on
 *   that fixture, set up with BMAD's own resolver (test/fixtures/bmad-v7),
 *   every checklist item holds after `migrate --yes --json`.
 *
 * Usage: node test/test-bmod-record.js
 */

const assert = require('node:assert');
const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const { parseToml } = require('../tools/layout.js');
const { declaredScripts, scriptFiles, withScripts } = require('../tools/gen-bmod-scripts.js');

const REPO = path.join(__dirname, '..');
const RECORD_DIR = path.join(REPO, 'skills', 'bmod-skf');
const GENERATOR = path.join(REPO, 'tools', 'gen-bmod-scripts.js');

let passed = 0;
let failed = 0;
let skipped = 0;
const tmpRoots = [];
const tests = [];

/** Queue a test; `fn` may be async. The queue runs in order at the end of the file. */
function test(name, fn) {
  tests.push({ name, fn });
}

/** A test that cannot run here, said so in the output and counted apart. */
function skip(name, reason) {
  skipped += 1;
  console.log(`\u001B[33m-\u001B[0m ${name} (skipped: ${reason})`);
}

async function runTests() {
  for (const { name, fn } of tests) {
    try {
      const result = await fn();
      if (result && result.skipped) {
        skip(name, result.skipped);
        continue;
      }
      passed += 1;
      console.log(`\u001B[32m✓\u001B[0m ${name}`);
    } catch (error) {
      failed += 1;
      console.log(`\u001B[31m✗\u001B[0m ${name}`);
      console.log(`  ${error.message}`);
    }
  }
}

function record() {
  return parseToml(fs.readFileSync(path.join(RECORD_DIR, 'bmod.toml'), 'utf8')).bmod;
}

function runGenerator(...args) {
  return spawnSync(process.execPath, [GENERATOR, ...args], { encoding: 'utf8' });
}

/** A throwaway checkout holding skills/bmod-skf/ with this bmod.toml and these files under scripts/. */
function makeRoot(bmodToml, files) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'skf-bmod-record-'));
  tmpRoots.push(root);
  const recordDir = path.join(root, 'skills', 'bmod-skf');
  fs.mkdirSync(recordDir, { recursive: true });
  fs.writeFileSync(path.join(recordDir, 'bmod.toml'), bmodToml);
  for (const file of files) {
    const full = path.join(recordDir, ...file.split('/'));
    fs.mkdirSync(path.dirname(full), { recursive: true });
    fs.writeFileSync(full, `${file}\n`);
  }
  return root;
}

const TOY_RECORD = [
  '[bmod]',
  'code = "toy"',
  'skills = ["toy-a"]',
  'required_skills = [',
  '  { skill = "bmad", version = "7.2.1", source = "github:bmad-code-org/BMAD-METHOD/skills/core-tools" },',
  ']',
  'pre_install_message = ""',
  '',
  '[bmod.config_defaults]',
  'flag = true',
  '',
].join('\n');

// --- [bmod] scripts ---

test('gen-bmod-scripts --check passes on this checkout', () => {
  const run = runGenerator('--check');
  assert.strictEqual(run.status, 0, `${run.stdout}${run.stderr}`);
});

test('[bmod] scripts lists every file under skills/bmod-skf/scripts/, sorted, and each exists', () => {
  const declared = record().scripts;
  assert.deepStrictEqual(declared, scriptFiles(RECORD_DIR));
  assert.deepStrictEqual(declared, [...declared].sort());
  for (const file of declared) {
    assert.ok(file.startsWith('scripts/') && !file.includes('__pycache__') && !file.endsWith('.pyc'), file);
    assert.ok(fs.statSync(path.join(RECORD_DIR, ...file.split('/'))).isFile(), file);
  }
  for (const needed of ['scripts/skf-preflight.py', 'scripts/schemas', 'scripts/shared/', 'scripts/knowledge/', 'scripts/forger/']) {
    assert.ok(
      declared.some((file) => file === needed || file.startsWith(needed.endsWith('/') ? needed : `${needed}/`)),
      `nothing declared under ${needed}`,
    );
  }
});

test('the generator puts the list after required_skills, and a second run changes nothing', () => {
  const root = makeRoot(TOY_RECORD, ['scripts/b.py', 'scripts/a.py', 'scripts/shared/x.md', 'scripts/__pycache__/a.cpython-311.pyc']);
  const first = runGenerator('--root', root);
  assert.strictEqual(first.status, 0, `${first.stdout}${first.stderr}`);
  const manifest = path.join(root, 'skills', 'bmod-skf', 'bmod.toml');
  const written = fs.readFileSync(manifest, 'utf8');
  assert.ok(
    written.includes(']\nscripts = [\n  "scripts/a.py",\n  "scripts/b.py",\n  "scripts/shared/x.md",\n]\npre_install_message = ""'),
    written,
  );
  assert.deepStrictEqual(parseToml(written).bmod.scripts, ['scripts/a.py', 'scripts/b.py', 'scripts/shared/x.md']);
  assert.strictEqual(parseToml(written).bmod.config_defaults.flag, true);
  const second = runGenerator('--root', root);
  assert.strictEqual(second.status, 0, `${second.stdout}${second.stderr}`);
  assert.strictEqual(fs.readFileSync(manifest, 'utf8'), written);
  assert.strictEqual(runGenerator('--root', root, '--check').status, 0);
});

test('--check refuses a file the list leaves out, a listed file that is gone, and an unsorted list', () => {
  const root = makeRoot(TOY_RECORD, ['scripts/a.py', 'scripts/b.py']);
  assert.strictEqual(runGenerator('--root', root).status, 0);
  const recordDir = path.join(root, 'skills', 'bmod-skf');
  const manifest = path.join(recordDir, 'bmod.toml');

  fs.writeFileSync(path.join(recordDir, 'scripts', 'c.py'), 'c\n');
  let run = runGenerator('--root', root, '--check');
  assert.strictEqual(run.status, 1);
  assert.match(run.stderr, /not declared: scripts\/c\.py/);

  fs.rmSync(path.join(recordDir, 'scripts', 'c.py'));
  fs.rmSync(path.join(recordDir, 'scripts', 'b.py'));
  run = runGenerator('--root', root, '--check');
  assert.strictEqual(run.status, 1);
  assert.match(run.stderr, /declared, but no such file: scripts\/b\.py/);

  fs.writeFileSync(path.join(recordDir, 'scripts', 'b.py'), 'b\n');
  fs.writeFileSync(manifest, withScripts(fs.readFileSync(manifest, 'utf8'), ['scripts/b.py', 'scripts/a.py']));
  run = runGenerator('--root', root, '--check');
  assert.strictEqual(run.status, 1);
  assert.match(run.stderr, /the list is not sorted/);
});

test('the generator replaces a one-line list, and refuses a record without required_skills', () => {
  const oneLine = TOY_RECORD.replace('pre_install_message', 'scripts = ["scripts/old.py"]\npre_install_message');
  assert.deepStrictEqual(declaredScripts(oneLine), ['scripts/old.py']);
  const replaced = withScripts(oneLine, ['scripts/new.py']);
  assert.deepStrictEqual(parseToml(replaced).bmod.scripts, ['scripts/new.py']);
  assert.ok(!replaced.includes('old.py'), replaced);
  assert.throws(() => withScripts('[bmod]\ncode = "toy"\n', []), /no required_skills line/);
  assert.strictEqual(runGenerator('--bogus').status, 2);
});

// --- .claude-plugin/marketplace.json ---

test('marketplace.json lists the record and every [bmod] skills member, and nothing else', () => {
  const marketplace = JSON.parse(fs.readFileSync(path.join(REPO, '.claude-plugin', 'marketplace.json'), 'utf8'));
  assert.strictEqual(marketplace.plugins.length, 1);
  const expected = ['./skills/bmod-skf', ...record().skills.map((skill) => `./skills/${skill}`)];
  assert.deepStrictEqual(marketplace.plugins[0].skills, expected);
});

test('marketplace.json carries the package.json version', () => {
  const marketplace = JSON.parse(fs.readFileSync(path.join(REPO, '.claude-plugin', 'marketplace.json'), 'utf8'));
  const { version } = JSON.parse(fs.readFileSync(path.join(REPO, 'package.json'), 'utf8'));
  assert.strictEqual(marketplace.plugins[0].version, version);
});

// --- tools/cli/lib/v13-defaults.js ---

/** skf-preflight.py's `_ides`: a list of names, or one comma-separated string; [] otherwise. */
function normalizeIdes(value) {
  const items = typeof value === 'string' ? value.split(',') : Array.isArray(value) ? value : [];
  return items.filter((item) => typeof item === 'string' && item.trim()).map((item) => item.trim());
}

test("v13-defaults.js equals the record's question defaults and config defaults, all 7 keys", () => {
  const defaults = require('../tools/cli/lib/v13-defaults.js');
  const bmod = record();
  const questions = Object.fromEntries(bmod.config_questions.map((question) => [question.key, question.default]));
  const configDefaults = { ...bmod.config_defaults };
  assert.deepStrictEqual(Object.keys(questions), Object.keys(defaults.CONFIG_QUESTIONS));
  assert.deepStrictEqual(questions, { ...defaults.CONFIG_QUESTIONS });
  assert.deepStrictEqual(Object.keys(configDefaults), Object.keys(defaults.CONFIG_DEFAULTS));
  const comparable = (table) => ({ ...table, ides: normalizeIdes(table.ides) });
  assert.deepStrictEqual(comparable(configDefaults), comparable(defaults.CONFIG_DEFAULTS));
  assert.strictEqual(Object.keys(defaults.MODULE_DEFAULTS).length, 7);
  assert.strictEqual(typeof configDefaults.ides, 'string', 'BMAD takes no list as a [bmod.config_defaults] value');
});

test('the record names the module code, update source and bmad requirement the CLI carries', () => {
  const defaults = require('../tools/cli/lib/v13-defaults.js');
  const bmod = record();
  assert.strictEqual(bmod.code, defaults.MODULE_CODE);
  assert.strictEqual(bmod.update_source, defaults.UPDATE_SOURCE);
  assert.deepStrictEqual(bmod.required_skills, [{ ...defaults.REQUIRED_BMAD }]);
});

test('help/routing.toml routes to Skill Forge skills, and each slot hands off to another module', () => {
  const routing = parseToml(fs.readFileSync(path.join(RECORD_DIR, 'help', 'routing.toml'), 'utf8'));
  const members = new Set(record().skills);
  assert.ok(routing.routes.length > 0, 'no [[routes]]');
  for (const route of routing.routes) {
    for (const skill of [route.recommend, ...(route.alt || [])]) {
      assert.ok(members.has(skill), `route "${route.when}" names ${skill}, not a [bmod] skills member`);
    }
  }
  // knowledge.py renders a slot as From skf, Target <module>, Recommend <skill>: the skill is the target module's.
  for (const slot of routing.slots || []) {
    assert.ok(slot.module && slot.module !== 'skf', `slot "${slot.when}" must name another module`);
    assert.ok(!members.has(slot.recommend), `slot "${slot.when}" recommends Skill Forge's own ${slot.recommend}`);
  }
});

// --- install messages and migration-1.toml ---

const MIGRATION_FILE = path.join(RECORD_DIR, 'migration-1.toml');
const FIXTURE_SOURCE = path.join(REPO, 'test', 'fixtures', 'v12-install');
const BMAD_V7_FIXTURE = path.join(REPO, 'test', 'fixtures', 'bmad-v7');
const CLI = path.join(REPO, 'tools', 'cli', 'skf-cli.js');
const EM_DASH = String.fromCodePoint(0x20_14);

function migration() {
  return parseToml(fs.readFileSync(MIGRATION_FILE, 'utf8')).migration;
}

test('the install messages name bmad migrate skf for SKF 12 and skf-init-forge after setup, with no em dash', () => {
  const bmod = record();
  assert.match(bmod.pre_install_message, /Skill Forge 12/);
  assert.match(bmod.pre_install_message, /`bmad migrate skf`/);
  // BMAD shows pre_install_message before an update, not on the npx skills add, then bmad setup skf path SKF 12
  // users take: the advice to accept setup's defaults is in the migration's summary and the helper's steps.
  assert.match(migration().summary, /Accept the defaults `bmad setup skf` proposes/);
  // bmad setup prints post_install_message once it has set the module up, so the migration is named there too.
  assert.match(bmod.post_install_message, /Coming from Skill Forge 12\? Run `bmad migrate skf` first/);
  assert.match(bmod.post_install_message, /skf-init-forge \(Ferris menu SF\)/);
  assert.ok(bmod.skills.includes('skf-init-forge'), 'skf-init-forge is not a [bmod] skills member');
  for (const key of ['pre_install_message', 'post_install_message']) assert.ok(!bmod[key].includes(EM_DASH), `${key} holds an em dash`);
});

// knowledge.py (BMAD v7.2.1 and v7.3.0) lists a migration-<n>.toml only when [migration] has these as non-empty
// strings and `checklist` as a non-empty list of non-empty strings, `module` is the record's code, and
// no other migration of the record has the same <n>. `target` and `precautions` are keys this one defines.
test('migration-1.toml parses and has every key bmad migrate reads, for this record, from 12 to 13', () => {
  const text = fs.readFileSync(MIGRATION_FILE, 'utf8');
  assert.ok(!text.includes(EM_DASH), 'migration-1.toml holds an em dash');
  const table = migration();
  for (const key of ['module', 'from', 'to', 'title', 'summary', 'detect', 'guide', 'target', 'precautions']) {
    assert.ok(typeof table[key] === 'string' && table[key].trim() !== '', `[migration] ${key} is missing or empty`);
  }
  assert.ok(
    Array.isArray(table.checklist) &&
      table.checklist.length > 0 &&
      table.checklist.every((item) => typeof item === 'string' && item.trim()),
    '[migration] checklist must be a non-empty list of non-empty strings',
  );
  assert.strictEqual(table.module, record().code);
  assert.strictEqual(table.from, '12');
  assert.strictEqual(table.to, '13');
  const numbers = fs
    .readdirSync(RECORD_DIR)
    .filter((name) => name.startsWith('migration'))
    .map((name) => {
      assert.match(name, /^migration-[0-9]+\.toml$/, `${name}: a migration file must be named migration-<n>.toml`);
      return Number(name.slice('migration-'.length, -'.toml'.length));
    });
  assert.strictEqual(new Set(numbers).size, numbers.length, 'two migration files share a number');
});

// `target` and the manual fallback replace a value SKF 13 cannot use whatever it is, and migrate does too; a
// precaution limiting config writes to keys still at their default would forbid that repair.
test('the precaution on config writes allows the repair of a value SKF 13 cannot use, as target requires', () => {
  const table = migration();
  assert.match(table.target, /one SKF 13 cannot use/, '`target` no longer asks for the repair');
  const rule = table.precautions.split('\n').find((line) => line.includes('Write config only'));
  assert.ok(rule, 'the precautions hold no rule on config writes');
  assert.match(rule, /still equals the SKF 13 default, or is one SKF 13 cannot use/, `the rule forbids the repair: ${rule}`);
  assert.match(rule, /`target`/, 'the rule does not point to `target` for the repair');
});

/** The bmad skill's scripts folder (BMAD v7 core tools) on this machine, or null: CI has none. */
function bmadScripts() {
  const roots = [
    path.join(REPO, '.claude', 'skills'),
    path.join(os.homedir(), '.claude', 'skills'),
    path.join(os.homedir(), '.agents', 'skills'),
  ];
  for (const root of roots) {
    const scripts = path.join(root, 'bmad', 'scripts');
    if (fs.existsSync(path.join(scripts, 'knowledge.py')) && fs.existsSync(path.join(scripts, 'validate_manifests.py'))) return scripts;
  }
  return null;
}

test("BMAD's knowledge.py lists migration-1.toml with no problem, and validate_manifests accepts the record", () => {
  const scripts = bmadScripts();
  if (!scripts) return { skipped: 'no bmad skill installed here' };
  const uv = spawnSync('uv', ['--version'], { encoding: 'utf8' });
  if (uv.error || uv.status !== 0) return { skipped: 'uv not found' };
  const knowledge = spawnSync('uv', ['run', '--quiet', path.join(scripts, 'knowledge.py'), '--root', path.join(REPO, 'skills')], {
    encoding: 'utf8',
    timeout: 120_000,
  });
  assert.strictEqual(knowledge.status, 0, knowledge.stderr);
  const report = JSON.parse(knowledge.stdout);
  const table = migration();
  assert.deepStrictEqual(
    report.migrations.map(({ module, path: file, from, to, title }) => ({ module, file, from, to, title })),
    [{ module: 'skf', file: 'migration-1.toml', from: table.from, to: table.to, title: table.title }],
  );
  assert.deepStrictEqual(
    report.problems.filter((problem) => problem.kind === 'migration'),
    [],
  );
  const validate = spawnSync('uv', ['run', '--quiet', path.join(scripts, 'validate_manifests.py'), '--project-root', REPO], {
    encoding: 'utf8',
    timeout: 120_000,
  });
  assert.strictEqual(validate.status, 0, `${validate.stdout}${validate.stderr}`);
});

/** Every `npx <package> migrate ...` command a text names in backticks: [package spec, the rest]. */
function migrateCommands(text) {
  return [...text.matchAll(/`npx (\S+) migrate([^`]*)`/g)].map((match) => [match[1], match[2]]);
}

test("the guide runs the helper CLI's migrate, pinned to the installed record's version, with flags it has: a dry run, then --yes", () => {
  const pkg = JSON.parse(fs.readFileSync(path.join(REPO, 'package.json'), 'utf8'));
  const migrateCommand = require('../tools/cli/commands/migrate.js');
  assert.strictEqual(migrateCommand.command, 'migrate');
  assert.ok(pkg.bin[pkg.name], `package.json bin has no ${pkg.name}`);
  assert.match(fs.readFileSync(CLI, 'utf8'), /require\('\.\/commands\/migrate'\)/, 'skf-cli.js does not load the migrate command');
  const flags = new Set(migrateCommand.options.map(([spec]) => spec.split(' ')[0]));
  const table = migration();

  // @13 finds nothing while only 13.0.0 prereleases are published: the helper is pinned to the record's version.
  const commands = migrateCommands(`${table.summary}\n${table.guide}`);
  assert.ok(commands.length > 0, 'the migration names no npx migrate command');
  for (const [spec] of commands) {
    assert.strictEqual(spec, `${pkg.name}@<version>`, `the migration names npx ${spec}, not ${pkg.name}@<version>`);
  }
  assert.match(table.guide, /`<version>` is the installed record's version \(`version` under `\[bmod\]`/);
  assert.match(table.summary, /at the installed record's version/);
  // The commands the guide runs, as opposed to the ones it only names.
  const runs = migrateCommands(table.guide).filter(([, rest]) => rest.trim() !== '');
  assert.ok(runs.length >= 2, 'the guide names no dry run and real run of migrate');
  for (const [spec, rest] of runs) {
    assert.match(rest, /^ --project-root "\{project-root\}"/, `npx ${spec} migrate${rest}: the project root comes first, quoted`);
  }
  const dryRun = runs.findIndex(([, rest]) => / --dry-run\b/.test(rest));
  const apply = runs.findIndex(([, rest]) => / --yes\b/.test(rest));
  assert.ok(dryRun !== -1 && apply !== -1 && dryRun < apply, 'the guide must run migrate with --dry-run before --yes');
  assert.ok(!/ --yes\b/.test(runs[dryRun][1]), 'the dry run must not pass --yes');

  // Every flag the guide or the checklist passes to migrate is one the CLI defines.
  const used = [table.guide, ...table.checklist].flatMap((text) =>
    [...text.matchAll(/migrate((?: --[a-z-]+(?: "[^"]*")?)+)/g)].map((match) => match[1]),
  );
  assert.ok(used.length >= runs.length);
  for (const args of used) {
    for (const flag of args.match(/--[a-z-]+/g))
      assert.ok(flags.has(flag), `migrate has no ${flag} option (it has ${[...flags].join(', ')})`);
  }
});

/** Copy test/fixtures/v12-install into `dest` as the project it stands for: each leading @ of a name dropped. */
function copyFixture(dest) {
  const walk = (rel) => {
    for (const entry of fs.readdirSync(path.join(FIXTURE_SOURCE, rel), { withFileTypes: true })) {
      const entryRel = path.join(rel, entry.name);
      if (entry.isDirectory()) {
        walk(entryRel);
        continue;
      }
      const target = entryRel
        .split(path.sep)
        .map((segment) => segment.replace(/^@/, ''))
        .join(path.sep);
      fs.mkdirSync(path.dirname(path.join(dest, target)), { recursive: true });
      fs.copyFileSync(path.join(FIXTURE_SOURCE, entryRel), path.join(dest, target));
    }
  };
  walk('');
}

/**
 * Give the copy of the fixture at `project` the knowledge/ folder the Skill Forge 10 and 11 npm installer also copied
 * into the Claude Code skills folder: the same files as _bmad/skf/knowledge/.
 */
function addSkf10Knowledge(project) {
  const source = path.join(project, '_bmad', 'skf', 'knowledge');
  const target = path.join(project, '.claude', 'skills', 'knowledge');
  fs.mkdirSync(target, { recursive: true });
  for (const name of fs.readdirSync(source)) fs.copyFileSync(path.join(source, name), path.join(target, name));
}

/** A TOML value for a string or a boolean. */
function tomlValue(value) {
  return typeof value === 'boolean' ? String(value) : JSON.stringify(value);
}

/**
 * Make the SKF 12 project at `project` an SKF 13 project, as `npx skills add` and `bmad setup skf` would:
 * BMAD's resolver in _bmad/scripts/, [core] and, when `setUp`, [modules.skf] in _bmad/config.toml holding
 * each question's default and each config default of the record, skf-preflight.py in the module root, and
 * the SKF 13 skf-forger (which carries a bmod.toml) in place of the Claude Code copy SKF 12 installed.
 */
function makeV13(project, { setUp = true } = {}) {
  const scripts = path.join(project, '_bmad', 'scripts');
  fs.mkdirSync(scripts, { recursive: true });
  for (const name of ['resolve_config.py', 'config_utils.py']) fs.copyFileSync(path.join(BMAD_V7_FIXTURE, name), path.join(scripts, name));
  const bmod = record();
  const lines = ['[core]', 'project_name = "acme-app"', 'output_folder = "{project-root}/_bmad-output"', ''];
  if (setUp) {
    lines.push('[modules.skf]');
    for (const question of bmod.config_questions) lines.push(`${question.key} = ${tomlValue(question.default)}`);
    for (const [key, value] of Object.entries(bmod.config_defaults)) lines.push(`${key} = ${tomlValue(value)}`);
  }
  fs.writeFileSync(path.join(project, '_bmad', 'config.toml'), `${lines.join('\n')}\n`);
  const moduleRoot = path.join(project, '_bmad', 'skf', 'scripts');
  fs.mkdirSync(moduleRoot, { recursive: true });
  fs.copyFileSync(path.join(RECORD_DIR, 'scripts', 'skf-preflight.py'), path.join(moduleRoot, 'skf-preflight.py'));
  const forger = path.join(project, '.claude', 'skills', 'skf-forger');
  fs.rmSync(forger, { recursive: true, force: true });
  fs.mkdirSync(forger, { recursive: true });
  for (const name of ['SKILL.md', 'bmod.toml']) fs.copyFileSync(path.join(REPO, 'skills', 'skf-forger', name), path.join(forger, name));
}

/** Every file and folder under `dir`, keyed by its path from `dir`: a file maps to its bytes as base64, a folder to '/'. */
function snapshot(dir, prefix = '') {
  const out = {};
  for (const entry of fs.readdirSync(path.join(dir, prefix), { withFileTypes: true })) {
    const rel = prefix ? `${prefix}/${entry.name}` : entry.name;
    if (entry.isDirectory()) {
      out[`${rel}/`] = '/';
      Object.assign(out, snapshot(dir, rel));
    } else {
      out[rel] = fs.readFileSync(path.join(dir, rel)).toString('base64');
    }
  }
  return out;
}

/** Run `migrate` of the helper CLI on `project` with `args` and `--json`; the registry check fails at once, with no network. */
function runMigrate(root, project, ...args) {
  const preload = path.join(root, 'offline.js');
  if (!fs.existsSync(preload)) {
    fs.writeFileSync(
      preload,
      [
        "const https = require('node:https');",
        "const { EventEmitter } = require('node:events');",
        'https.get = () => {',
        '  const request = new EventEmitter();',
        '  request.destroy = () => {};',
        "  process.nextTick(() => request.emit('error', new Error('offline in tests')));",
        '  return request;',
        '};',
        '',
      ].join('\n'),
    );
  }
  // No Skill Forge in the home folder of whoever runs the tests reaches the plan: os.homedir() reads one of the two.
  const home = path.join(root, 'home');
  fs.mkdirSync(home, { recursive: true });
  const run = spawnSync(process.execPath, ['--require', preload, CLI, 'migrate', '--project-root', project, ...args, '--json'], {
    cwd: root,
    env: { ...process.env, HOME: home, USERPROFILE: home },
    encoding: 'utf8',
    timeout: 120_000,
  });
  let json = null;
  try {
    json = JSON.parse(run.stdout);
  } catch {
    // Left null: the assertion that reads it says what the CLI printed.
  }
  return { status: run.status, json, output: `${run.stdout}${run.stderr}` };
}

/** Run a Python script with the interpreter the CLI uses; returns the parsed JSON it prints. */
function runPython(python, script, args) {
  const [command, ...lead] = python;
  const run = spawnSync(command, [...lead, script, ...args], { encoding: 'utf8', timeout: 120_000 });
  assert.ok(!run.error, `${path.basename(script)} did not start: ${run.error?.message}`);
  try {
    return { status: run.status, json: JSON.parse(run.stdout) };
  } catch {
    throw new Error(`${path.basename(script)} printed no JSON (exit ${run.status}): ${run.stdout}${run.stderr}`);
  }
}

/** The Python 3.11 or later the CLI finds, or null. */
function python() {
  return require('../tools/cli/lib/python.js').findPython();
}

test('the detect signals are the ones the CLI finds on test/fixtures/v12-install, in the skills folders it knows', async () => {
  const { readProjectState, skillsFolders } = require('../tools/cli/lib/project-state.js');
  const detect = migration().detect;
  for (const signal of [
    '`{project-root}/_bmad/skf/config.yaml`',
    '`{project-root}/_bmad/_config/skf-manifest.yaml`',
    '`{project-root}/_bmad/skf/shared/`',
    '`shared/scripts/skf-preflight.py`',
    '`knowledge/skf-knowledge-index.csv`',
    '`skf-*`',
    '`bmod.toml`',
  ]) {
    assert.ok(detect.includes(signal), `detect does not name ${signal}`);
  }
  const folders = skillsFolders();
  for (const folder of detect.match(/`\.[a-z]+\/skills\/`/g)) {
    assert.ok(folders.includes(folder.slice(1, -2)), `detect names ${folder}, which is no platform's skills folder`);
  }

  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'skf-migration-detect-'));
  tmpRoots.push(root);
  const project = path.join(root, 'acme-app');
  copyFixture(project);
  addSkf10Knowledge(project);
  makeV13(project);
  const signals = (await readProjectState(project, { homeDir: null })).v12Signals;
  for (const signal of [
    '_bmad/skf/config.yaml',
    '_bmad/_config/skf-manifest.yaml',
    '_bmad/skf/shared/',
    '.claude/skills/shared/scripts/skf-preflight.py',
    '.claude/skills/knowledge/skf-knowledge-index.csv',
    '.claude/skills/skf-setup/',
    '.cursor/skills/skf-forger/',
  ]) {
    assert.ok(signals.includes(signal), `the CLI finds no ${signal} on the fixture: ${signals.join(', ')}`);
  }
  assert.ok(!signals.includes('.claude/skills/skf-forger/'), 'an SKF 13 skill, which carries a bmod.toml, is no signal');
});

test('the guide gives an IDE left without SKF 13 the command migrate prints for it', () => {
  const { addAgainCommand } = require('../tools/cli/lib/steps.js');
  const relay = migration()
    .guide.split('\n')
    .find((line) => line.includes('`agents_left` entry'));
  const command = addAgainCommand('<version>', 'project');
  assert.match(command, / -p$/, 'migrate names no scope, so the skills CLI asks for one');
  assert.ok(relay.includes(`\`${command}\``), `the guide does not give ${command}`);
  // -p installs into the folder the command runs in, and the skills CLI picks the agents chosen last, not the one left.
  const told = relay.slice(relay.indexOf(command));
  assert.ok(
    told.includes('to run from the project folder, choosing that agent '),
    'the guide does not say where to run it and what to pick',
  );
  assert.ok(relay.includes('For iFlow, say that the skills CLI cannot add SKF.'), 'the guide gives iFlow a command that cannot add it');
  assert.ok(
    relay.includes(
      'For each entry except iFlow, and except Kiro when `bmod-skf/bmod.toml` is in `.agents/skills` of the project or of the home folder, give the user',
    ),
    'the guide gives Kiro a command that migrate does not, with Skill Forge in one of the two .agents/skills',
  );
});

test('migrate refuses and changes nothing when [modules.skf] is missing, as the precautions say', () => {
  const py = python();
  if (!py) return { skipped: 'no Python 3.11 or later' };
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'skf-migration-refuses-'));
  tmpRoots.push(root);
  const project = path.join(root, 'acme-app');
  copyFixture(project);
  makeV13(project, { setUp: false });
  const before = snapshot(project);
  const run = runMigrate(root, project, '--yes');
  assert.strictEqual(run.status, 1, run.output);
  assert.strictEqual(run.json?.status, 'refused', run.output);
  assert.strictEqual(run.json.reason, 'not-set-up');
  assert.match(run.json.message, /bmad setup skf/);
  assert.ok(migration().precautions.includes('`reason` `not-set-up`'), 'the precautions do not name the refusal');
  assert.deepStrictEqual(snapshot(project), before, 'a refused migrate changed the project');
});

test('on test/fixtures/v12-install, every checklist item holds after migrate --yes --json', () => {
  const py = python();
  if (!py) return { skipped: 'no Python 3.11 or later' };
  const { readProjectState } = require('../tools/cli/lib/project-state.js');
  const { normalized } = require('../tools/cli/lib/migrate.js');
  const table = migration();
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'skf-migration-checklist-'));
  tmpRoots.push(root);
  const project = path.join(root, 'acme-app');
  copyFixture(project);
  // Skill Forge 10 and 11 left knowledge/ there too: the checklist holds for that footprint as well.
  addSkf10Knowledge(project);
  makeV13(project);

  // Step 2: the dry run prints the plan, with every key the guide reads from it, and changes nothing.
  const before = snapshot(project);
  const dry = runMigrate(root, project, '--dry-run');
  assert.strictEqual(dry.status, 0, dry.output);
  assert.strictEqual(dry.json?.status, 'planned', dry.output);
  assert.deepStrictEqual(snapshot(project), before, 'the dry run changed the project');
  const planKeys = /one object \(([^)]*)\)/.exec(table.guide);
  assert.ok(planKeys, 'the guide lists no keys of the --json plan');
  for (const key of planKeys[1].match(/`[a-z_]+`/g).map((quoted) => quoted.slice(1, -1))) {
    assert.ok(Object.hasOwn(dry.json, key), `the --json plan has no ${key}`);
  }
  // The fixture's config.yaml changed four settings that are still at their SKF 13 default here.
  assert.deepStrictEqual(
    dry.json.restores.map((restore) => restore.key),
    ['skills_output_folder', 'health_check_repo', 'health_check_autosubmit', 'ides'],
  );
  assert.ok(
    dry.json.agents_left.some((agent) => agent.ide === 'cursor'),
    'Cursor is left with no SKF 13 skill',
  );

  // Step 3: the real run.
  const real = runMigrate(root, project, '--yes');
  assert.strictEqual(real.status, 0, real.output);
  const result = real.json;
  assert.strictEqual(result?.status, 'migrated', real.output);
  for (const key of ['moved', 'effective', 'checks']) assert.ok(Object.hasOwn(result, key), `the --json result has no ${key}`);
  const backup = path.join(project, result.backup);

  // Each item's proof, found by what the item says.
  const proofs = [
    {
      says: /resolve_config\.py.*--key modules\.skf/,
      prove() {
        const resolved = runPython(py, path.join(project, '_bmad', 'scripts', 'resolve_config.py'), [
          '--project-root',
          project,
          '--key',
          'modules.skf',
        ]);
        assert.strictEqual(resolved.status, 0);
        const skf = resolved.json['modules.skf'];
        assert.ok(result.restores.length > 0, 'nothing was restored');
        for (const restore of result.restores) {
          const want = normalized(project, restore.key, restore.value);
          assert.deepStrictEqual(normalized(project, restore.key, skf[restore.key]), want, `resolve_config.py reads ${restore.key}`);
          assert.deepStrictEqual(normalized(project, restore.key, result.effective[restore.key]), want, `effective reads ${restore.key}`);
        }
      },
    },
    {
      says: /`_bmad\/skf\/` holds only `scripts\/`/,
      prove() {
        assert.strictEqual(result.checks.module_folder_holds_only_scripts, true);
        assert.deepStrictEqual(fs.readdirSync(path.join(project, '_bmad', 'skf')), ['scripts']);
      },
    },
    {
      says: /skf-manifest\.yaml/,
      prove() {
        assert.strictEqual(result.checks.no_skf_manifest, true);
        assert.ok(!fs.existsSync(path.join(project, '_bmad', '_config', 'skf-manifest.yaml')));
        assert.ok(fs.existsSync(path.join(backup, '_bmad', '_config', 'skf-manifest.yaml')));
      },
    },
    {
      says: /shared\/scripts\/skf-preflight\.py/,
      prove() {
        assert.strictEqual(result.checks.no_ide_leftovers, true);
        assert.deepStrictEqual(result.checks.ide_leftovers, []);
        for (const folder of ['.claude/skills', '.cursor/skills']) {
          const dir = path.join(project, folder);
          if (!fs.existsSync(dir)) continue;
          assert.ok(!fs.existsSync(path.join(dir, 'shared', 'scripts', 'skf-preflight.py')), `${folder}/shared/ is left`);
          assert.ok(!fs.existsSync(path.join(dir, 'knowledge')), `${folder}/knowledge/ is left`);
          for (const name of fs.readdirSync(dir).filter((entry) => entry.startsWith('skf-'))) {
            assert.ok(fs.existsSync(path.join(dir, name, 'bmod.toml')), `${folder}/${name} is an SKF 12 copy`);
          }
        }
      },
    },
    {
      says: /backup folder exists/,
      prove() {
        assert.strictEqual(result.checks.backup_ignores_itself, true);
        assert.ok(fs.readFileSync(path.join(backup, '.gitignore'), 'utf8').split(/\r?\n/).includes('*'));
        assert.ok(result.moved.length > 0, 'nothing was moved');
        for (const moved of result.moved) assert.ok(fs.existsSync(path.join(backup, moved)), `${moved} is not in the backup`);
      },
    },
    {
      says: /skf-preflight\.py" --project-root .* --config-only/,
      prove() {
        const preflight = runPython(py, path.join(project, '_bmad', 'skf', 'scripts', 'skf-preflight.py'), [
          '--project-root',
          project,
          '--config-only',
        ]);
        assert.strictEqual(preflight.status, 0, JSON.stringify(preflight.json));
        assert.strictEqual(preflight.json.status, 'ok');
        assert.deepStrictEqual(
          preflight.json.warnings.filter((warning) => warning.includes('SKF 12')),
          [],
        );
      },
    },
    {
      says: /"status": "nothing-to-do"/,
      async prove() {
        const second = runMigrate(root, project, '--dry-run');
        assert.strictEqual(second.status, 0, second.output);
        assert.strictEqual(second.json?.status, 'nothing-to-do', second.output);
        assert.deepStrictEqual((await readProjectState(project, { homeDir: null })).v12Signals, []);
      },
    },
  ];

  const pending = [];
  for (const item of table.checklist) {
    const matched = proofs.filter((proof) => proof.says.test(item));
    assert.strictEqual(matched.length, 1, `checklist item ${JSON.stringify(item)} matches ${matched.length} proofs, not 1`);
    pending.push(matched[0].prove());
  }
  assert.strictEqual(
    new Set(table.checklist.map((item) => proofs.find((proof) => proof.says.test(item)))).size,
    proofs.length,
    'a proof checks no item',
  );
  return Promise.all(pending).then(() => {});
});

(async () => {
  await runTests();
  for (const root of tmpRoots) fs.rmSync(root, { recursive: true, force: true });
  console.log(`\n${passed} passed, ${failed} failed${skipped > 0 ? `, ${skipped} skipped` : ''}`);
  if (failed > 0) process.exit(1);
})();
