/**
 * SKF Migrate - Converts a Skill Forge 12 install in a project where Skill
 * Forge 13 is installed and set up (`bmad setup skf` wrote [modules.skf]).
 *
 * planMigration() only reads. applyMigration() then, in this order:
 *   1. makes the backup folder .skf-v12-backup-<YYYYMMDD-HHMM>/, holding a
 *      .gitignore of `*`, so it ignores itself;
 *   2. restores each SKF 12 config.yaml value whose key still has its SKF 13
 *      default (TEA's rule: a value the user changed is never overwritten),
 *      writing it under [modules.skf] in _bmad/custom/config.toml, and reads
 *      every restored value back through _bmad/scripts/resolve_config.py,
 *      putting the file back as it was when one does not read back;
 *   3. moves every entry of _bmad/skf/ but scripts/, _bmad/_config/
 *      skf-manifest.yaml and _skf-learn/ into the backup;
 *   4. moves, from every platform's skills folder, each skf-* folder without
 *      a bmod.toml (an SKF 12 copy; every SKF 13 skill has one) and the files
 *      SKF 12 installed in its shared/ folder into the backup;
 *   5. keeps the sidecar, and adds its _bmad/_memory/ entry to .gitignore.
 *
 * Nothing is deleted: every file moves into the backup at its path from the
 * project root (the only removals are folders a move left empty inside an
 * IDE shared/ folder). It never runs bmad setup, and writes config only under
 * [modules.skf]. A second run finds nothing to move or restore.
 */

const path = require('node:path');
const fs = require('fs-extra');
const yaml = require('js-yaml');
const { classifySupportFolder, loadPlatforms, removeEmptyFolders } = require('./ide-skills');
const { readManifest } = require('./manifest');
const { PROJECT_ROOT_RE } = require('./project-folders');
const {
  CONFIG_LAYERS,
  RESOLVER,
  SIDECAR_DIR,
  V12_CONFIG,
  V12_LEARNING,
  V12_MANIFEST,
  V12_MODULE_DIR,
  V13_SCRIPTS,
  isFile,
  posix,
  readProjectState,
  skillsFolders,
} = require('./project-state');
const { findPython, readTomlFiles, resolveConfig } = require('./python');
const { FOLDER_KEYS, LIST_KEYS, MODULE_CODE, MODULE_DEFAULTS } = require('./v13-defaults');

const BACKUP_PREFIX = '.skf-v12-backup-';
const CUSTOM_CONFIG = path.join('_bmad', 'custom', 'config.toml');
const GITIGNORE_ENTRY = '_bmad/_memory/';
// Lines that already keep the sidecar out of git.
const GITIGNORE_COVERS = new Set([
  '_bmad/_memory/',
  '_bmad/_memory',
  '/_bmad/_memory/',
  '/_bmad/_memory',
  '_bmad/',
  '_bmad',
  '/_bmad/',
  '/_bmad',
]);
const REPORT_FILE = 'skf-migrate-report.json';

const SETUP_FIRST =
  'Skill Forge 13 is not set up in this project: no [modules.skf] table in _bmad/config.toml or _bmad/custom/config*.toml. ' +
  'Ask the bmad skill to run "bmad setup skf" first, then run migrate again.';

/** A refusal: migrate exits 1 and changes nothing. */
class MigrateRefusal extends Error {
  constructor(code, message) {
    super(message);
    this.name = 'MigrateRefusal';
    this.code = code;
  }
}

/** YYYYMMDD-HHMM in local time. */
function stamp(now) {
  const pad = (value) => String(value).padStart(2, '0');
  return `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}`;
}

/** The first backup folder name that does not exist yet: the minute's, then -2, -3 and on. */
async function backupName(projectDir, now) {
  const base = `${BACKUP_PREFIX}${stamp(now)}`;
  for (let index = 1; ; index++) {
    const name = index === 1 ? base : `${base}-${index}`;
    if (!(await fs.pathExists(path.join(projectDir, name)))) return name;
  }
}

/** A list value as a list of trimmed, non-empty strings: one string becomes a list of one. */
function listOf(value) {
  if (value === null || value === undefined) return [];
  return (Array.isArray(value) ? value : [value]).map((item) => String(item).trim()).filter((item) => item !== '');
}

/**
 * A config value as SKF reads it, to compare: a folder as an absolute path, a
 * boolean as true only for true, a list as its trimmed items in order, any
 * other value as its trimmed text (an empty or null health_check_repo turns
 * the health check off).
 */
function normalized(projectDir, key, value) {
  if (LIST_KEYS.includes(key)) return JSON.stringify(listOf(value));
  if (FOLDER_KEYS.includes(key)) {
    if (value === null || value === undefined || String(value).trim() === '') return '';
    const rest = String(value).trim().replace(PROJECT_ROOT_RE, '');
    return path.resolve(projectDir, rest);
  }
  if (typeof MODULE_DEFAULTS[key] === 'boolean') return value === true || String(value).trim().toLowerCase() === 'true';
  return value === null || value === undefined ? '' : String(value).trim();
}

/** A config.yaml value written the SKF 13 way: a folder relative to the project gets `{project-root}/`. */
function v13Value(key, value) {
  if (LIST_KEYS.includes(key)) return listOf(value);
  if (typeof MODULE_DEFAULTS[key] === 'boolean') return value === true || String(value).trim().toLowerCase() === 'true';
  if (value === null || value === undefined) return '';
  const text = String(value).trim();
  if (!FOLDER_KEYS.includes(key) || text === '' || PROJECT_ROOT_RE.test(text) || path.isAbsolute(text) || /^[A-Za-z]:[/\\]/.test(text))
    return text;
  return `{project-root}/${text.replace(/^\.[/\\]/, '').replaceAll('\\', '/')}`;
}

/** A TOML value: a basic string (JSON's escapes are TOML's), a boolean, or an array of strings. */
function tomlValue(value) {
  if (Array.isArray(value)) return `[${value.map((item) => JSON.stringify(item)).join(', ')}]`;
  return typeof value === 'boolean' ? String(value) : JSON.stringify(value);
}

const TABLE_HEADER = new RegExp(
  String.raw`^\s*\[\s*(?:modules|"modules"|'modules')\s*\.\s*(?:${MODULE_CODE}|"${MODULE_CODE}"|'${MODULE_CODE}')\s*\]\s*(?:#.*)?$`,
);

/**
 * `text` (null for a file that does not exist) with each [key, value] set in
 * its [modules.skf] table: an existing one-line key is replaced, a new key is
 * added at the end of the table, and a file without the table gets it at the
 * end. Every other line stays as it is. Returns null when the table cannot be
 * edited line by line: held as dotted keys or an inline table, its header
 * written twice, or a key holding a multi-line value or an inline table.
 */
function withModuleKeys(text, entries, { hasTable, date }) {
  const lines = entries.map(([key, value]) => `${key} = ${tomlValue(value)}`);
  const comment = `# Skill Forge 12 values restored by npx bmad-module-skill-forge migrate (${date}).`;
  if (text === null) return `${comment}\n[modules.${MODULE_CODE}]\n${lines.join('\n')}\n`;
  const eol = text.includes('\r\n') ? '\r\n' : '\n';
  const all = text.split(/\r?\n/);
  const headers = all.flatMap((line, index) => (TABLE_HEADER.test(line) ? [index] : []));
  if (headers.length > 1) return null;
  if (headers.length === 0) {
    if (hasTable) return null;
    const body = text.length === 0 || text.endsWith('\n') ? text : `${text}${eol}`;
    return `${body}${body.length > 0 ? eol : ''}${comment}${eol}[modules.${MODULE_CODE}]${eol}${lines.join(eol)}${eol}`;
  }
  const start = headers[0];
  let end = all.length;
  for (let index = start + 1; index < all.length; index++) {
    if (/^\s*\[/.test(all[index])) {
      end = index;
      break;
    }
  }
  const added = [];
  for (const [key, value] of entries) {
    const keyLine = new RegExp(String.raw`^(\s*)(?:${key}|"${key}"|'${key}')\s*=\s*(.*)$`);
    const at = all.findIndex((line, index) => index > start && index < end && keyLine.test(line));
    if (at === -1) {
      added.push(`${key} = ${tomlValue(value)}`);
      continue;
    }
    const [, indent, rest] = keyLine.exec(all[at]);
    const written = rest.trim();
    // A multi-line string, an inline table, or an array that goes on past its line.
    if (/^("""|''')/.test(written) || written.startsWith('{') || (written.startsWith('[') && !/\]\s*(?:#.*)?$/.test(written))) return null;
    all[at] = `${indent}${key} = ${tomlValue(value)}`;
  }
  if (added.length > 0) {
    let last = end - 1;
    while (last > start && all[last].trim() === '') last--;
    all.splice(last + 1, 0, ...added);
  }
  return all.join(eol);
}

/** The value at `keys` in a parsed TOML or JSON object, or undefined. */
function lookup(data, keys) {
  let current = data;
  for (const key of keys) {
    if (!current || typeof current !== 'object' || !(key in current)) return;
    current = current[key];
  }
  return current;
}

/** Whether .gitignore already keeps the sidecar out of git. */
async function gitignoreCovers(projectDir) {
  const text = await fs.readFile(path.join(projectDir, '.gitignore'), 'utf8').catch(() => null);
  return text !== null && text.split(/\r?\n/).some((line) => GITIGNORE_COVERS.has(line.trim()));
}

/** The platform display name and skills folder of each IDE code, from platform-codes.yaml. */
function platformsByCode() {
  return new Map(
    Object.entries(loadPlatforms().platforms).map(([code, platform]) => [
      code,
      { name: platform.name, folder: platform.installer?.target_dir },
    ]),
  );
}

/**
 * The entries of _bmad/skf/ that move, the manifest and the learning folder,
 * and every IDE skills folder's SKF 12 entries, each as a move, plus the
 * entries kept in the shared/ folders SKF files move out of.
 */
async function planMoves(projectDir, manifest) {
  const moves = [];
  const kept = [];
  const warnings = [];
  const moduleDir = path.join(projectDir, V12_MODULE_DIR);
  const moduleStat = await fs.lstat(moduleDir).catch(() => null);

  // Classify the IDE shared/ folders first, while _bmad/skf/shared/ is there to compare with.
  const listed = new Set(
    (Array.isArray(manifest?.files?.ide_skills) ? manifest.files.ide_skills : [])
      .filter((entry) => typeof entry === 'string')
      .map((entry) => path.normalize(entry)),
  );
  const seenFolders = new Set();
  const ideMoves = [];
  for (const folder of skillsFolders()) {
    const dir = path.join(projectDir, folder);
    let real;
    try {
      if (!(await fs.stat(dir)).isDirectory()) continue;
      real = await fs.realpath(dir);
    } catch {
      continue;
    }
    // Two platforms, or a link, can name one folder: it is planned once.
    if (seenFolders.has(real)) continue;
    seenFolders.add(real);
    const names = (await fs.readdir(dir).catch(() => [])).sort();
    for (const name of names) {
      if (!name.startsWith('skf-')) continue;
      const stat = await fs.lstat(path.join(dir, name)).catch(() => null);
      if (!stat || !stat.isDirectory()) continue;
      if (await isFile(path.join(dir, name, 'bmod.toml'))) continue;
      ideMoves.push({ path: posix(path.join(folder, name)), kind: 'ide-skill', type: 'folder' });
    }
    if (!names.includes('shared')) continue;
    const shared = await classifySupportFolder(projectDir, folder, 'shared', {
      moduleDir: moduleStat?.isDirectory() ? moduleDir : null,
      listed,
    });
    if (!shared || shared.remove.length === 0) continue;
    if (shared.kept.length === 0) {
      ideMoves.push({ path: posix(shared.folder), kind: 'ide-shared', type: 'folder' });
    } else {
      for (const file of shared.remove) ideMoves.push({ path: posix(file), kind: 'ide-shared', type: 'file', prune: posix(shared.folder) });
      kept.push(...shared.kept.map((entry) => posix(entry)));
    }
  }

  if (moduleStat && moduleStat.isSymbolicLink()) {
    warnings.push(`${posix(V12_MODULE_DIR)}/ is a link: its entries are left where they are.`);
  } else if (moduleStat && moduleStat.isDirectory()) {
    for (const name of (await fs.readdir(moduleDir)).sort()) {
      if (name === V13_SCRIPTS) continue;
      const stat = await fs.lstat(path.join(moduleDir, name));
      moves.push({ path: posix(path.join(V12_MODULE_DIR, name)), kind: 'module', type: stat.isDirectory() ? 'folder' : 'file' });
    }
  }
  if (await fs.lstat(path.join(projectDir, V12_MANIFEST)).catch(() => null))
    moves.push({ path: posix(V12_MANIFEST), kind: 'manifest', type: 'file' });
  const learning = await fs.lstat(path.join(projectDir, V12_LEARNING)).catch(() => null);
  if (learning) moves.push({ path: V12_LEARNING, kind: 'learning', type: learning.isDirectory() ? 'folder' : 'file' });
  moves.push(...ideMoves);
  return { moves, kept, warnings };
}

/** The config.yaml of the SKF 12 install, parsed, or null when there is none; throws when it does not parse. */
async function readV12Config(projectDir) {
  const file = path.join(projectDir, V12_CONFIG);
  const text = await fs.readFile(file, 'utf8').catch(() => null);
  if (text === null) return null;
  const data = yaml.load(text);
  return data && typeof data === 'object' && !Array.isArray(data) ? data : {};
}

/**
 * The restores TEA's rule allows, and a note for every other config.yaml key
 * SKF 13 handles differently.
 */
function planRestores(projectDir, v12, effective, core) {
  const restores = [];
  const notes = [];
  if (!v12) return { restores, notes };
  for (const [key, fallback] of Object.entries(MODULE_DEFAULTS)) {
    if (!Object.hasOwn(v12, key) || v12[key] === undefined) continue;
    const current = effective && Object.hasOwn(effective, key) ? effective[key] : fallback;
    const atDefault = normalized(projectDir, key, current) === normalized(projectDir, key, fallback);
    const differs = normalized(projectDir, key, v12[key]) !== normalized(projectDir, key, current);
    if (!differs) continue;
    if (atDefault) {
      restores.push({ key, value: v13Value(key, v12[key]), v12: v12[key], effective: current });
    } else {
      notes.push(
        `modules.${MODULE_CODE}.${key} is ${JSON.stringify(current)}, not the default, so the Skill Forge 12 value ${JSON.stringify(v12[key])} is not restored.`,
      );
    }
  }
  for (const key of ['project_name', 'output_folder']) {
    if (!Object.hasOwn(v12, key) || v12[key] === null || v12[key] === undefined) continue;
    const current = core ? core[key] : undefined;
    const same =
      key === 'output_folder'
        ? normalized(projectDir, 'skills_output_folder', v12[key]) === normalized(projectDir, 'skills_output_folder', current)
        : String(v12[key]) === String(current ?? '');
    if (!same) {
      notes.push(
        `core.${key} is ${JSON.stringify(current ?? null)}; Skill Forge 12 had ${JSON.stringify(v12[key])}. migrate changes no core setting: set it under [core] in _bmad/custom/config.toml to keep the old value.`,
      );
    }
  }
  if (Object.hasOwn(v12, 'user_name'))
    notes.push('user_name is not read any more: Skill Forge 13 takes the author name from git config user.name.');
  for (const key of ['communication_language', 'document_output_language']) {
    if (Object.hasOwn(v12, key) && v12[key] !== null && String(v12[key]).toLowerCase() !== 'en') {
      notes.push(`${key} (${JSON.stringify(v12[key])}) is not read any more: write language rules in _bmad/custom/rules.toml.`);
    }
  }
  const known = new Set([
    ...Object.keys(MODULE_DEFAULTS),
    'project_name',
    'output_folder',
    'user_name',
    'communication_language',
    'document_output_language',
    'skf_folder',
    'ides',
    'install_learning',
  ]);
  for (const key of Object.keys(v12)) {
    if (!known.has(key)) notes.push(`${key} is not a Skill Forge 13 setting: it stays in the backup copy of config.yaml.`);
  }
  return { restores, notes };
}

/**
 * For each IDE the SKF 12 install named, its skills folder when no SKF 13
 * skill will be left there: no bmod-skf record and no skf-* folder that stays.
 */
async function agentsLeftWithoutSkf(projectDir, ideCodes, moves) {
  const platforms = platformsByCode();
  const moving = new Set(moves.map((move) => move.path));
  const left = [];
  const seen = new Set();
  for (const code of ideCodes) {
    const platform = platforms.get(code);
    if (!platform?.folder || seen.has(platform.folder)) continue;
    seen.add(platform.folder);
    const dir = path.join(projectDir, platform.folder);
    const names = await fs.readdir(dir).catch(() => []);
    const stays = names.some(
      (name) => (name === `bmod-${MODULE_CODE}` || name.startsWith('skf-')) && !moving.has(posix(path.join(platform.folder, name))),
    );
    if (!stays) left.push({ ide: code, name: platform.name, folder: posix(platform.folder) });
  }
  return left;
}

/**
 * Read the project and plan the migration. Throws MigrateRefusal when SKF 13
 * is not set up, Python 3.11 or later is missing, a config layer does not
 * parse or the resolver fails: then nothing may change.
 *
 * @param {string} projectDir
 * @param {{ now?: Date, env?: object }} options
 */
async function planMigration(projectDir, { now = new Date(), env = process.env } = {}) {
  const root = path.resolve(projectDir);
  let rootStat;
  try {
    rootStat = await fs.stat(root);
  } catch {
    rootStat = null;
  }
  if (!rootStat || !rootStat.isDirectory()) throw new MigrateRefusal('no-project', `The project folder ${root} does not exist.`);
  if (!(await isFile(path.join(root, RESOLVER)))) throw new MigrateRefusal('not-set-up', SETUP_FIRST);

  const python = findPython({ env });
  if (!python) {
    throw new MigrateRefusal(
      'no-python',
      'migrate needs Python 3.11 or later (BMAD v7 needs it too): none of python3, python or uv found one. Install Python 3.11 or later, then run migrate again.',
    );
  }

  const layers = readTomlFiles(
    python,
    CONFIG_LAYERS.map((layer) => path.join(root, layer)),
    { env },
  );
  const parsed = {};
  for (const layer of CONFIG_LAYERS) {
    const entry = layers[path.join(root, layer)] || {};
    if (entry.error) throw new MigrateRefusal('bad-config', `${posix(layer)} is not valid TOML: ${entry.error}`);
    parsed[layer] = entry.data ?? null;
  }
  if (!CONFIG_LAYERS.some((layer) => lookup(parsed[layer], ['modules', MODULE_CODE]) !== undefined))
    throw new MigrateRefusal('not-set-up', SETUP_FIRST);

  const resolved = resolveConfig(python, root, [`modules.${MODULE_CODE}`, 'core'], { env });
  if (!resolved.ok) throw new MigrateRefusal('resolver-failed', `_bmad/scripts/resolve_config.py failed: ${resolved.error}`);
  const effective = resolved.data[`modules.${MODULE_CODE}`] || {};
  const core = resolved.data.core || {};

  const warnings = [];
  let v12 = null;
  try {
    v12 = await readV12Config(root);
  } catch (error) {
    warnings.push(
      `${posix(V12_CONFIG)} does not parse, so none of its values is restored (it still moves into the backup): ${error.message.split('\n')[0]}`,
    );
  }
  const { restores, notes } = planRestores(root, v12, effective, core);
  const manifest = await readManifest(root);
  const planned = await planMoves(root, manifest);
  warnings.push(...planned.warnings);

  const ideCodes = [
    ...new Set([...(Array.isArray(manifest?.ides) ? manifest.ides : []), ...(Array.isArray(v12?.ides) ? v12.ides : [])]),
  ].filter((code) => typeof code === 'string');
  const agentsLeft = planned.moves.some((move) => move.kind.startsWith('ide-'))
    ? await agentsLeftWithoutSkf(root, ideCodes, planned.moves)
    : [];
  const sidecar = await fs.pathExists(path.join(root, SIDECAR_DIR));
  const gitignore = sidecar && !(await gitignoreCovers(root));

  const changes = restores.length > 0 || planned.moves.length > 0;
  return {
    projectDir: root,
    python,
    backup: changes ? await backupName(root, now) : null,
    configFile: posix(CUSTOM_CONFIG),
    restores,
    moves: planned.moves,
    kept: planned.kept,
    notes,
    warnings,
    agentsLeft,
    sidecar: sidecar ? posix(SIDECAR_DIR) : null,
    gitignore: { add: gitignore, entry: GITIGNORE_ENTRY },
    hasTableInCustom: lookup(parsed[CUSTOM_CONFIG], ['modules', MODULE_CODE]) !== undefined,
    nothingToDo: !changes && !gitignore,
    date: now.toISOString().slice(0, 10),
  };
}

/**
 * Write the restores into _bmad/custom/config.toml and read every one back
 * through the resolver. On any failure the file is put back as it was and an
 * error is thrown.
 */
async function applyRestores(plan, { env }) {
  const file = path.join(plan.projectDir, CUSTOM_CONFIG);
  const before = await fs.readFile(file, 'utf8').catch((error) => {
    if (error.code === 'ENOENT') return null;
    throw error;
  });
  const text = withModuleKeys(
    before,
    plan.restores.map((restore) => [restore.key, restore.value]),
    { hasTable: plan.hasTableInCustom, date: plan.date },
  );
  if (text === null) {
    const lines = plan.restores.map((restore) => `  ${restore.key} = ${tomlValue(restore.value)}`).join('\n');
    throw new Error(
      `${posix(CUSTOM_CONFIG)} holds [modules.${MODULE_CODE}] in a form migrate does not edit. Add these lines under [modules.${MODULE_CODE}] there by hand, then run migrate again:\n${lines}`,
    );
  }
  if (before !== null) await fs.outputFile(path.join(plan.projectDir, plan.backup, CUSTOM_CONFIG), before);
  await fs.outputFile(file, text);
  const putBack = async () => {
    if (before === null) await fs.remove(file);
    else await fs.writeFile(file, before);
  };
  const resolved = resolveConfig(plan.python, plan.projectDir, [`modules.${MODULE_CODE}`], { env });
  if (!resolved.ok) {
    await putBack();
    throw new Error(
      `the restored values did not read back (resolve_config.py failed: ${resolved.error}); ${posix(CUSTOM_CONFIG)} is back as it was.`,
    );
  }
  const effective = resolved.data[`modules.${MODULE_CODE}`] || {};
  const wrong = plan.restores.filter(
    (restore) =>
      normalized(plan.projectDir, restore.key, effective[restore.key]) !== normalized(plan.projectDir, restore.key, restore.value),
  );
  if (wrong.length > 0) {
    await putBack();
    const listed = wrong.map(
      (restore) => `${restore.key} reads ${JSON.stringify(effective[restore.key] ?? null)}, not ${JSON.stringify(restore.value)}`,
    );
    throw new Error(
      `the restored values did not read back (a higher config layer may set them): ${listed.join('; ')}. ${posix(CUSTOM_CONFIG)} is back as it was.`,
    );
  }
  return effective;
}

/**
 * Apply a plan from planMigration. Returns { moved, failed, checks }; throws
 * when the restores fail, before anything moves.
 */
async function applyMigration(plan, { env = process.env } = {}) {
  const root = plan.projectDir;
  const moved = [];
  let effective = null;
  if (plan.backup) {
    const backupDir = path.join(root, plan.backup);
    await fs.mkdir(backupDir);
    await fs.writeFile(path.join(backupDir, '.gitignore'), '*\n');
  }
  if (plan.restores.length > 0) effective = await applyRestores(plan, { env });

  let failed = null;
  for (const move of plan.moves) {
    try {
      await fs.move(path.join(root, move.path), path.join(root, plan.backup, move.path), { overwrite: false });
      moved.push(move.path);
    } catch (error) {
      failed = { path: move.path, error: error.message };
      break;
    }
  }
  for (const folder of new Set(plan.moves.filter((move) => move.prune && moved.includes(move.path)).map((move) => move.prune))) {
    await removeEmptyFolders(path.join(root, folder));
  }

  if (plan.gitignore.add && !failed) {
    const file = path.join(root, '.gitignore');
    const text = await fs.readFile(file, 'utf8').catch(() => '');
    await fs.writeFile(file, `${text}${text === '' || text.endsWith('\n') ? '' : '\n'}${plan.gitignore.entry}\n`);
  }

  if (plan.backup) {
    const report = {
      migrated_at: new Date().toISOString(),
      project_root: root,
      restores: plan.restores,
      config_file: plan.configFile,
      moved,
      failed,
      kept: plan.kept,
      notes: plan.notes,
    };
    await fs.writeFile(path.join(root, plan.backup, REPORT_FILE), `${JSON.stringify(report, null, 2)}\n`);
  }
  return { moved, failed, effective, checks: await checkResult(root, plan) };
}

/**
 * The migration checklist items a file test answers: _bmad/skf/ holds only
 * scripts/, no skf-manifest.yaml, no SKF 12 shared/ files or skf-* copies in
 * any skills folder, and a backup that ignores itself.
 */
async function checkResult(projectDir, plan) {
  const entries = await fs.readdir(path.join(projectDir, V12_MODULE_DIR)).catch(() => []);
  // The skills-folder signals of migration-1.toml's detect: shared/scripts/skf-preflight.py, or an skf-* folder without bmod.toml.
  const ideLeft = (await readProjectState(projectDir, { homeDir: null })).v12Signals.filter((signal) => !signal.startsWith('_bmad/'));
  const backupIgnores = plan.backup
    ? (await fs.readFile(path.join(projectDir, plan.backup, '.gitignore'), 'utf8').catch(() => '')).split(/\r?\n/).includes('*')
    : null;
  return {
    module_folder_holds_only_scripts: entries.every((name) => name === V13_SCRIPTS),
    no_skf_manifest: !(await fs.pathExists(path.join(projectDir, V12_MANIFEST))),
    no_ide_leftovers: ideLeft.length === 0,
    ide_leftovers: ideLeft,
    backup_ignores_itself: backupIgnores,
  };
}

module.exports = {
  BACKUP_PREFIX,
  CUSTOM_CONFIG,
  MigrateRefusal,
  REPORT_FILE,
  applyMigration,
  checkResult,
  normalized,
  planMigration,
  v13Value,
  withModuleKeys,
};
