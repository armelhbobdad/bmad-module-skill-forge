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

for (const root of tmpRoots) fs.rmSync(root, { recursive: true, force: true });

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
