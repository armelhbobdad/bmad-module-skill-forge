/**
 * SKF Migrate - Converts a Skill Forge 12 install in a project where Skill
 * Forge 13 is installed and set up (`bmad setup skf` wrote [modules.skf] and
 * installed _bmad/skf/scripts/; BMAD v6's custom-module installer writes a
 * [modules.skf] for SKF 12 too, so the table alone is no setup).
 *
 * planMigration() only reads. applyMigration() then, in this order:
 *   1. makes the backup folder .skf-v12-backup-<YYYYMMDD-HHMM>/, holding a
 *      .gitignore of `*`, so it ignores itself;
 *   2. restores each SKF 12 config.yaml value whose key still has its SKF 13
 *      default (TEA's rule: a value the user changed is never overwritten,
 *      nor is the default when _bmad/custom/config.user.toml sets it),
 *      and replaces a value SKF 13 cannot use (an empty sidecar_path, or one
 *      holding a placeholder such as BMAD v6's unfilled "{project-root}/{value}",
 *      which bmad setup keeps) with the SKF 12 value or the default, each
 *      written under [modules.skf] in _bmad/custom/config.toml. It reads
 *      every restored value back through _bmad/scripts/resolve_config.py,
 *      putting the file back as it was, and removing the backup, when one
 *      does not read back;
 *   3. moves, from every platform's skills folder, each skf-* folder without
 *      a bmod.toml (an SKF 12 copy; every SKF 13 skill has one) and the files
 *      SKF 12 installed in its shared/ folder into the backup, and those of
 *      the knowledge/ folder the installers before 12.0.0 also copied there.
 *      These go first: a shared/ file is SKF 12's when it matches
 *      _bmad/skf/shared/ or the manifest (a knowledge/ file, _bmad/skf/knowledge/
 *      or the manifest), so a run resumed after a failed move still tells them;
 *   4. moves _skf-learn/, every entry of _bmad/skf/ but scripts/ and
 *      _bmad/_config/skf-manifest.yaml into the backup;
 *   5. keeps the sidecar, and appends its _bmad/_memory/ entry to .gitignore.
 *
 * Nothing is deleted: every file moves into the backup at its path from the
 * project root (the only removals are folders a move left empty inside an
 * IDE shared/ or knowledge/ folder). It never runs bmad setup, and writes config only under
 * [modules.skf]. A second run finds nothing to move or restore; when a
 * detect signal of migration-1.toml is left that migrate does not move (a
 * file that differs from what SKF 12 installed), it lists it as a leftover.
 * After applying, and before saying there is nothing to do, it runs
 * skf-preflight.py --config-only, the check every SKF 13 workflow starts
 * with, so it never reports success while SKF 13 cannot start.
 */

const os = require('node:os');
const path = require('node:path');
const fs = require('fs-extra');
const yaml = require('js-yaml');
const { SUPPORT_FOLDERS, classifySupportFolder, loadPlatforms, removeEmptyFolders } = require('./ide-skills');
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
  V13_PREFLIGHT,
  V13_SCRIPTS,
  isDirectory,
  isFile,
  isUnusable,
  posix,
  readProjectState,
  skillsFolders,
  unreadableAt,
  unreadableModuleText,
} = require('./project-state');
const { findPython, preflightConfig, readTomlFiles, resolveConfig } = require('./python');
const { UNIVERSAL_FOLDER, usesUniversalFolder } = require('./skills-cli');
const { v6UpgradeText } = require('./steps');
const { CONFIG_QUESTIONS, FOLDER_KEYS, LIST_KEYS, MODULE_CODE, MODULE_DEFAULTS, RECORD_FOLDER } = require('./v13-defaults');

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

const SETUP_REMEDY = 'Ask the bmad skill to run "bmad setup skf" first, then run migrate again.';
const SETUP_FIRST = `Skill Forge 13 or later is not set up in this project: no [modules.skf] table in _bmad/config.toml or _bmad/custom/config*.toml. ${SETUP_REMEDY}`;
const NO_RESOLVER = `Skill Forge 13 or later is not set up in this project: BMAD v7's config resolver _bmad/scripts/resolve_config.py, which bmad setup installs, is missing. ${SETUP_REMEDY}`;
// The keys only `bmad setup skf` writes: the record's config defaults alone are no setup (skf-preflight.py's rule).
const SETUP_KEYS = Object.keys(CONFIG_QUESTIONS);
const NO_SETUP_KEYS = `Skill Forge 13 or later is not set up in this project: [modules.skf] holds none of the answers bmad setup skf writes (${SETUP_KEYS.join(', ')}). ${SETUP_REMEDY}`;
const NO_SCRIPTS = `Skill Forge 13 or later is not set up in this project: ${posix(V13_PREFLIGHT)}, which bmad setup skf installs, is missing (a [modules.skf] table that BMAD v6 wrote for Skill Forge 12 is no setup). ${SETUP_REMEDY}`;
/** The refusal for a _bmad/skf/ that is there but cannot be read, by where reading it stopped ({ path, code }). */
const unreadableRefusal = (unreadable) => new MigrateRefusal('module-unreadable', unreadableModuleText(unreadable, 'migrate'));
// SKF 12's health check turned autosubmit on only for this key's plain, lowercase `true`.
const AUTOSUBMIT_KEY = 'health_check_autosubmit';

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

/**
 * What a skills folder's `<name>/` (shared/ or knowledge/) is compared with: the folder holding `<name>/` as
 * Skill Forge installed it. That is _bmad/skf/ while _bmad/skf/<name>/ is there, else the _bmad/skf/ of the newest
 * backup an earlier migrate left that holds `<name>/` (a migrate of 14.0.2 or earlier moved _bmad/skf/knowledge/
 * there and left the skills folders' knowledge/), else null. A _bmad/skf/ that is a link is null: its entries are
 * left where they are.
 */
async function supportReference(projectDir, moduleStat, name) {
  const moduleDir = path.join(projectDir, V12_MODULE_DIR);
  if (moduleStat?.isSymbolicLink()) return null;
  if (moduleStat?.isDirectory() && (await isDirectory(path.join(moduleDir, name)))) return moduleDir;
  const order = (entry) => /^\.skf-v12-backup-(\d{8}-\d{4})(?:-(\d+))?$/.exec(entry);
  const backups = (await fs.readdir(projectDir).catch(() => []))
    .map((entry) => ({ entry, match: order(entry) }))
    .filter(({ match }) => match)
    // Newest first: by the minute, then by the -2, -3 a folder of the same minute takes.
    .sort((a, b) => b.match[1].localeCompare(a.match[1]) || Number(b.match[2] ?? 1) - Number(a.match[2] ?? 1));
  for (const { entry } of backups) {
    const dir = path.join(projectDir, entry, V12_MODULE_DIR);
    if (await isDirectory(path.join(dir, name))) return dir;
  }
  return null;
}

/**
 * A list value as skf-preflight.py's _ides reads it: a list's string items,
 * or one comma-separated string, each trimmed, the empty ones dropped.
 */
function listOf(value) {
  const items = typeof value === 'string' ? value.split(',') : Array.isArray(value) ? value : [];
  return items.filter((item) => typeof item === 'string' && item.trim() !== '').map((item) => item.trim());
}

/** A list's items, once each, sorted: two lists with the same items compare equal. */
function itemSet(value) {
  return [...new Set(listOf(value))].sort();
}

/**
 * A config value as SKF reads it, to compare: a folder as an absolute path, a
 * boolean as true only for true (skf-preflight.py's `is True`), a list as the
 * set of its items (BMAD appends lists across config layers, so their order
 * is not the user's), any other value as its trimmed text (an empty or null
 * health_check_repo turns the health check off).
 */
function normalized(projectDir, key, value) {
  if (LIST_KEYS.includes(key)) return JSON.stringify(itemSet(value));
  if (FOLDER_KEYS.includes(key)) {
    if (value === null || value === undefined || String(value).trim() === '') return '';
    const rest = String(value).trim().replace(PROJECT_ROOT_RE, '');
    return path.resolve(projectDir, rest);
  }
  if (typeof MODULE_DEFAULTS[key] === 'boolean') return value === true;
  return value === null || value === undefined ? '' : String(value).trim();
}

/** A config.yaml value written the SKF 13 way: a folder relative to the project gets `{project-root}/`. */
function v13Value(key, value) {
  if (LIST_KEYS.includes(key)) return listOf(value);
  if (typeof MODULE_DEFAULTS[key] === 'boolean') return value === true;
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
 * The comment above a [modules.skf] table migrate adds, naming what it wrote
 * there: Skill Forge 12 values (`sources` holds 'v12'), the defaults in place
 * of values Skill Forge 13 cannot use ('default'), or both.
 */
function tableComment(date, sources) {
  const by = `by npx bmad-module-skill-forge migrate (${date}).`;
  if (!sources.has('default')) return `# Skill Forge 12 values restored ${by}`;
  if (!sources.has('v12')) return `# Values Skill Forge 13 or later cannot use replaced with its defaults ${by}`;
  return `# Skill Forge 12 values restored, and values Skill Forge 13 or later cannot use replaced with its defaults, ${by}`;
}

/**
 * `text` (null for a file that does not exist) with each [key, value, source]
 * set in its [modules.skf] table: an existing one-line key is replaced, a new
 * key is added at the end of the table, and a file without the table gets it
 * at the end, under a comment naming what was written (`source`, a restore's,
 * 'v12' when left out). Every other line stays as it is. Returns null when the
 * table cannot be edited line by line: held as dotted keys or an inline
 * table, its header written twice, or a key holding a multi-line value or an
 * inline table.
 */
function withModuleKeys(text, entries, { hasTable, date }) {
  const lines = entries.map(([key, value]) => `${key} = ${tomlValue(value)}`);
  const comment = tableComment(date, new Set(entries.map((entry) => entry[2] ?? 'v12')));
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
 * entries kept in the shared/ and knowledge/ folders SKF files move out of. `unlisted` is
 * where listing _bmad/skf/ stopped ({ path, code }, the code EACCES, for
 * one), else null: then none of its entries is planned. `unreferenced` names
 * each shared/ or knowledge/ folder nothing moves from because there is no
 * copy of what Skill Forge installed in it to compare it with.
 */
async function planMoves(projectDir, manifest) {
  const moves = [];
  const kept = [];
  const warnings = [];
  let unlisted = null;
  const moduleDir = path.join(projectDir, V12_MODULE_DIR);
  const moduleStat = await fs.lstat(moduleDir).catch(() => null);

  // Classify the IDE shared/ and knowledge/ folders first, while _bmad/skf/shared/ and _bmad/skf/knowledge/ are there
  // to compare with, or a backup's copy of them when they are gone.
  const references = {};
  for (const name of SUPPORT_FOLDERS) references[name] = await supportReference(projectDir, moduleStat, name);
  // The support folders nothing is planned from because nothing tells what in them Skill Forge installed.
  const unreferenced = [];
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
    // shared/, and the knowledge/ folder the installers before 12.0.0 also copied there (the same files as
    // _bmad/skf/knowledge/), each classified as uninstall classifies it.
    for (const name of SUPPORT_FOLDERS) {
      if (!names.includes(name)) continue;
      const support = await classifySupportFolder(projectDir, folder, name, { moduleDir: references[name], listed });
      if (support && support.remove.length === 0 && !references[name]) unreferenced.push(posix(support.folder));
      if (!support || support.remove.length === 0) continue;
      const kind = `ide-${name}`;
      if (support.kept.length === 0) {
        ideMoves.push({ path: posix(support.folder), kind, type: 'folder' });
      } else {
        for (const file of support.remove) ideMoves.push({ path: posix(file), kind, type: 'file', prune: posix(support.folder) });
        kept.push(...support.kept.map((entry) => posix(entry)));
      }
    }
  }

  // The IDE moves go first and _bmad/skf/ and the manifest last: a run that
  // stops at a failed move can be resumed, since what the IDE shared/ and
  // knowledge/ files are compared with is still there.
  moves.push(...ideMoves);
  const learning = await fs.lstat(path.join(projectDir, V12_LEARNING)).catch(() => null);
  if (learning) moves.push({ path: V12_LEARNING, kind: 'learning', type: learning.isDirectory() ? 'folder' : 'file' });
  if (moduleStat && moduleStat.isSymbolicLink()) {
    warnings.push(`${posix(V12_MODULE_DIR)}/ is a link: its entries are left where they are.`);
  } else if (moduleStat && moduleStat.isDirectory()) {
    // A folder that cannot be listed, or an entry that cannot be read, plans none of its entries: status says what
    // it can and names the cause, and migrate refuses.
    let reading = V12_MODULE_DIR;
    try {
      const entries = [];
      for (const name of (await fs.readdir(moduleDir)).sort()) {
        if (name === V13_SCRIPTS) continue;
        reading = path.join(V12_MODULE_DIR, name);
        const stat = await fs.lstat(path.join(projectDir, reading));
        entries.push({ path: posix(path.join(V12_MODULE_DIR, name)), kind: 'module', type: stat.isDirectory() ? 'folder' : 'file' });
      }
      moves.push(...entries);
    } catch (error) {
      unlisted = await unreadableAt(projectDir, reading, error, { folder: reading === V12_MODULE_DIR });
    }
  }
  if (await fs.lstat(path.join(projectDir, V12_MANIFEST)).catch(() => null))
    moves.push({ path: posix(V12_MANIFEST), kind: 'manifest', type: 'file' });
  return { moves, kept, warnings, unlisted, unreferenced };
}

/**
 * Whether a config.yaml text turns `key` on the way SKF 12's health check read
 * it (skf-health-check-seen.py's config_values): the last top-level `key:`
 * line, its key bare or in a matching pair of quotes, holds a plain `true`,
 * a ` #` comment aside, and the value does not go on below the line. True,
 * TRUE, "true" and yes are off, as they were in SKF 12.
 */
function plainTrue(text, key) {
  const lines = text.split(/\r?\n/);
  const keyLine = new RegExp(String.raw`^(["']?)${key}\1[ \t]*:(?=[ \t]|$)(.*)$`);
  const continues = (index) => {
    for (const line of lines.slice(index + 1)) {
      const stripped = line.trim();
      if (stripped === '' || stripped.startsWith('#')) continue;
      return /^[ \t]/.test(line) || stripped === '-' || stripped.startsWith('- ');
    }
    return false;
  };
  let on = false;
  for (const [index, line] of lines.entries()) {
    const match = keyLine.exec(line);
    if (!match) continue;
    const rest = match[2].trim();
    on = !/^["']/.test(rest) && rest.replace(/[ \t]#.*$/, '').trim() === 'true' && !continues(index);
  }
  return on;
}

/**
 * The config.yaml of the SKF 12 install, parsed, or null when there is none;
 * throws when it cannot be read (the error's `unreadable` set) or does not
 * parse. health_check_autosubmit is read as SKF 12 read it (see plainTrue),
 * not as YAML's boolean.
 */
async function readV12Config(projectDir) {
  const file = path.join(projectDir, V12_CONFIG);
  let text;
  try {
    text = await fs.readFile(file, 'utf8');
  } catch (error) {
    if (error.code === 'ENOENT' || error.code === 'ENOTDIR') return null;
    throw Object.assign(new Error(`${error.code ?? error.message}`), { unreadable: true });
  }
  const loaded = yaml.load(text);
  const data = loaded && typeof loaded === 'object' && !Array.isArray(loaded) ? loaded : {};
  if (Object.hasOwn(data, AUTOSUBMIT_KEY)) data[AUTOSUBMIT_KEY] = plainTrue(text, AUTOSUBMIT_KEY);
  return data;
}

/**
 * The restores TEA's rule allows, and a note for every other config.yaml key
 * SKF 13 handles differently. Each restore's `source` says what it writes:
 * 'v12', the Skill Forge 12 value, or 'default', the Skill Forge 13 default in
 * place of a value Skill Forge 13 cannot use when no usable Skill Forge 12
 * value is there. `inUserLayer(key)` says whether
 * _bmad/custom/config.user.toml sets the key, and `inCustom(key)` gives the
 * value _bmad/custom/config.toml, the layer the restores are written to, sets
 * (undefined for none).
 */
function planRestores(projectDir, v12, effective, core, { inUserLayer = () => false, inCustom = () => {} } = {}) {
  const restores = [];
  const notes = [];
  const old = v12 ?? {};
  for (const [key, fallback] of Object.entries(MODULE_DEFAULTS)) {
    const has12 = Object.hasOwn(old, key) && old[key] !== undefined;
    // A value SKF 13 cannot use, such as the "{project-root}/{value}" BMAD v6 wrote into [modules.skf] for a key it
    // never asked about, reads as unset: the SKF 12 value replaces it when that one is usable, else the default.
    // bmad setup keeps an existing value, so without this SKF would halt on SIDECAR_UNDEFINED after a clean migration.
    if (effective && isUnusable(key, effective[key])) {
      const usable12 = has12 && !isUnusable(key, old[key]) && !(FOLDER_KEYS.includes(key) && normalized(projectDir, key, old[key]) === '');
      if (inUserLayer(key)) {
        notes.push(
          `modules.${MODULE_CODE}.${key} is ${JSON.stringify(effective[key] ?? '')} in _bmad/custom/config.user.toml, a value Skill Forge 13 or later cannot use: ` +
            `set it there (the default is ${JSON.stringify(fallback)}).`,
        );
        continue;
      }
      restores.push({
        key,
        value: v13Value(key, usable12 ? old[key] : fallback),
        v12: has12 ? old[key] : null,
        effective: effective[key] ?? null,
        unusable: true,
        source: usable12 ? 'v12' : 'default',
      });
      continue;
    }
    if (!has12) continue;
    // A value SKF 13 cannot use in config.yaml is no SKF 12 setting; an empty folder made SKF 12 halt too.
    if (isUnusable(key, old[key])) {
      notes.push(
        FOLDER_KEYS.includes(key) && normalized(projectDir, key, old[key]) === ''
          ? `${key} is empty in Skill Forge 12's config.yaml, so it is not restored: the default ${JSON.stringify(fallback)} stays.`
          : `${key} in Skill Forge 12's config.yaml is ${JSON.stringify(old[key])}, a value Skill Forge 13 or later cannot use, so it is not restored.`,
      );
      continue;
    }
    const inLayers = Boolean(effective) && Object.hasOwn(effective, key);
    const current = inLayers ? effective[key] : fallback;
    const atDefault = normalized(projectDir, key, current) === normalized(projectDir, key, fallback);
    const differs = normalized(projectDir, key, v12[key]) !== normalized(projectDir, key, current);
    if (!differs) continue;
    if (!atDefault) {
      notes.push(
        `modules.${MODULE_CODE}.${key} is ${JSON.stringify(current)}, not the default, so the Skill Forge 12 value ${JSON.stringify(v12[key])} is not restored.`,
      );
      continue;
    }
    // config.user.toml sits above the layer migrate writes: the default set there is the user's value, which nothing
    // written below it changes, but for a list, which BMAD adds to the list below it.
    if (inUserLayer(key) && !(LIST_KEYS.includes(key) && Array.isArray(current))) {
      notes.push(
        `modules.${MODULE_CODE}.${key} is ${JSON.stringify(current)} in _bmad/custom/config.user.toml, which overrides the file migrate writes, so the Skill Forge 12 value ${JSON.stringify(v12[key])} is not restored.`,
      );
      continue;
    }
    // An empty folder made SKF 12 halt too: the default stays.
    if (FOLDER_KEYS.includes(key) && normalized(projectDir, key, v12[key]) === '') {
      notes.push(`${key} is empty in Skill Forge 12's config.yaml, so it is not restored: the default ${JSON.stringify(current)} stays.`);
      continue;
    }
    if (LIST_KEYS.includes(key)) {
      // With no layer holding the key, the restore is the first list: there is nothing to append to.
      const own = inCustom(key);
      const restore = listRestore(key, v12[key], inLayers ? current : null, Array.isArray(own) ? listOf(own) : null);
      if (restore.note) notes.push(restore.note);
      if (restore.value)
        restores.push({ key, value: restore.value, expect: restore.expect, v12: v12[key], effective: current, source: 'v12' });
      continue;
    }
    restores.push({ key, value: v13Value(key, v12[key]), v12: v12[key], effective: current, source: 'v12' });
  }
  if (!v12) return { restores, notes };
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
    notes.push('user_name is not read any more: Skill Forge 13 or later takes the author name from git config user.name.');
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
    if (!known.has(key)) notes.push(`${key} is not a setting of Skill Forge 13 or later: it stays in the backup copy of config.yaml.`);
  }
  return { restores, notes };
}

/**
 * The restore of a list key whose effective value is still the default. BMAD
 * v7 appends a list to the list a lower config layer holds, and replaces any
 * other value (config_utils.py structural_merge). So over a list a layer
 * holds (`layered`, the resolved value, null when no layer holds the key),
 * only the SKF 12 items it lacks are written, and the result also keeps the
 * items it had; over anything else, the SKF 12 list is written whole. The
 * write replaces the key's line in _bmad/custom/config.toml, so when that
 * layer holds a list itself (`own`, its items), the line keeps them and the
 * missing items follow. Returns the value to write (null for none), the list
 * the resolver then reads, and a note when that list is not the SKF 12 list.
 */
function listRestore(key, v12Value, layered, own = null) {
  const want = listOf(v12Value);
  if (!Array.isArray(layered)) return { value: want, expect: want };
  const have = listOf(layered);
  const missing = want.filter((item) => !have.includes(item));
  const extra = have.filter((item) => !want.includes(item));
  const expect = [...have, ...missing];
  const kept = own
    ? `${JSON.stringify(extra)} stays, as migrate adds to the list ${posix(CUSTOM_CONFIG)} sets and BMAD adds a list to the list a lower config layer sets`
    : `BMAD adds a list to the list a lower config layer sets, so ${JSON.stringify(extra)} from that layer stays`;
  if (missing.length === 0) {
    return { value: null, note: `${key}: the Skill Forge 12 list ${JSON.stringify(want)} is not restored: ${kept}.` };
  }
  const note =
    extra.length > 0 ? `${key} will read ${JSON.stringify(expect)}, not the Skill Forge 12 list ${JSON.stringify(want)}: ${kept}.` : null;
  return { value: own ? [...own, ...missing] : missing, expect, note };
}

/** The scopes whose .agents/skills holds the bmod-skf record: `project`, and `global` for the home folder (-g). */
async function universalScopes(projectDir) {
  const scopes = [];
  for (const [scope, dir] of [
    ['project', projectDir],
    ['global', os.homedir()],
  ]) {
    if (await isFile(path.join(dir, UNIVERSAL_FOLDER, RECORD_FOLDER, 'bmod.toml'))) scopes.push(scope);
  }
  return scopes;
}

/**
 * For each IDE the SKF 12 install named, its skills folder when no SKF 13
 * skill will be left there: no bmod-skf record and no skf-* folder that stays.
 * An IDE the skills CLI installs into .agents/skills instead is served by the
 * bmod-skf record there, in one of the scopes `universal` (universalScopes),
 * and is not left.
 */
async function agentsLeftWithoutSkf(projectDir, ideCodes, moves, universal) {
  const platforms = platformsByCode();
  const moving = new Set(moves.map((move) => move.path));
  const left = [];
  const seen = new Set();
  for (const code of ideCodes) {
    const platform = platforms.get(code);
    if (!platform?.folder || seen.has(platform.folder)) continue;
    seen.add(platform.folder);
    if (universal.some((scope) => usesUniversalFolder(code, scope))) continue;
    const dir = path.join(projectDir, platform.folder);
    const names = await fs.readdir(dir).catch(() => []);
    const stays = names.some(
      (name) => (name === RECORD_FOLDER || name.startsWith('skf-')) && !moving.has(posix(path.join(platform.folder, name))),
    );
    if (!stays) left.push({ ide: code, name: platform.name, folder: posix(platform.folder) });
  }
  return left;
}

/**
 * Read the project and plan the migration. Throws MigrateRefusal when SKF 13
 * is not set up, _bmad/skf/ cannot be read, Python 3.11 or later is missing,
 * a config layer does not parse or the resolver fails: then nothing may
 * change.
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
  // Before the setup checks: a BMAD v6 project cannot set Skill Forge 13 up at all.
  const state = await readProjectState(root);
  if (state.v6Only) throw new MigrateRefusal('bmad-v6', v6UpgradeText(undefined, state.v6Install));
  // A _bmad/skf/ that cannot be read hides the setup and the Skill Forge 12 entries to move: a plan without them would
  // leave them, and a later run would find nothing to do.
  if (state.moduleUnreadable) throw unreadableRefusal(state.moduleUnreadable);
  if (!(await isFile(path.join(root, RESOLVER)))) throw new MigrateRefusal('not-set-up', NO_RESOLVER);
  if (!state.v13Preflight) throw new MigrateRefusal('not-set-up', NO_SCRIPTS);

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
  const resolvedTable = resolved.data[`modules.${MODULE_CODE}`];
  const effective = resolvedTable && typeof resolvedTable === 'object' && !Array.isArray(resolvedTable) ? resolvedTable : {};
  if (!SETUP_KEYS.some((key) => Object.hasOwn(effective, key))) throw new MigrateRefusal('not-set-up', NO_SETUP_KEYS);
  const core = resolved.data.core || {};

  const warnings = [];
  let v12 = null;
  // What the plan says of SKF 12's config.yaml: read, none (no file), unreadable or unparsable.
  let v12Config = 'none';
  try {
    v12 = await readV12Config(root);
    if (v12) v12Config = 'read';
  } catch (error) {
    v12Config = error.unreadable ? 'unreadable' : 'unparsable';
    const what = error.unreadable ? 'could not be read' : 'does not parse';
    warnings.push(
      `${posix(V12_CONFIG)} ${what}, so none of its values is restored (it still moves into the backup): ${error.message.split('\n')[0]}`,
    );
  }
  // A value in the user's own layer is theirs to fix: a restore in _bmad/custom/config.toml sits under it.
  const inUserLayer = (key) => lookup(parsed[CONFIG_LAYERS[2]], ['modules', MODULE_CODE, key]) !== undefined;
  // The value the layer migrate writes sets already: a list restore keeps its items, since the write replaces its line.
  const inCustom = (key) => lookup(parsed[CUSTOM_CONFIG], ['modules', MODULE_CODE, key]);
  const { restores, notes } = planRestores(root, v12, effective, core, { inUserLayer, inCustom });
  const manifest = await readManifest(root);
  const planned = await planMoves(root, manifest);
  if (planned.unlisted) throw unreadableRefusal(planned.unlisted);
  warnings.push(...planned.warnings);

  const ideCodes = [
    ...new Set([...(Array.isArray(manifest?.ides) ? manifest.ides : []), ...(Array.isArray(v12?.ides) ? v12.ides : [])]),
  ].filter((code) => typeof code === 'string');
  const universal = await universalScopes(root);
  const agentsLeft = planned.moves.some((move) => move.kind.startsWith('ide-'))
    ? await agentsLeftWithoutSkf(root, ideCodes, planned.moves, universal)
    : [];
  const sidecar = await fs.pathExists(path.join(root, SIDECAR_DIR));
  const gitignore = sidecar && !(await gitignoreCovers(root));
  // The record this project uses, the project's before the home folder's: the version to add Skill Forge 13 at.
  const record = state.records.find((entry) => entry.scope === 'project') ?? state.records.find((entry) => entry.scope === 'global');
  const recorded = String(record?.version ?? '')
    .trim()
    .replace(/^v/, '');

  const changes = restores.length > 0 || planned.moves.length > 0;
  // A detect signal migrate does not move, such as an IDE shared/ or
  // knowledge/ file whose bytes differ from SKF 12's: bmad migrate skf would keep offering this
  // migration, so it is no "nothing to do". A signal in a folder with nothing to compare it with names the folder:
  // which of its files Skill Forge installed is not known.
  const signals = changes || gitignore ? [] : (await readProjectState(root, { homeDir: null })).v12Signals;
  const folderOf = (signal) => planned.unreferenced.find((folder) => signal.startsWith(`${folder}/`));
  const leftovers = [...new Set(signals.map((signal) => (folderOf(signal) ? `${folderOf(signal)}/` : signal)))];
  const unreferenced = leftovers.filter((entry) => planned.unreferenced.includes(entry.slice(0, -1)));
  // Nothing to migrate: say so only when SKF 13 can start, as its preflight decides.
  const preflight = changes || gitignore || leftovers.length > 0 ? null : preflightConfig(python, root, { env });
  return {
    projectDir: root,
    python,
    backup: changes ? await backupName(root, now) : null,
    configFile: posix(CUSTOM_CONFIG),
    // Whether SKF 12's config.yaml was read ('read', 'none', 'unreadable' or 'unparsable'), so the plan can say the settings were compared.
    v12Config,
    restores,
    moves: planned.moves,
    kept: planned.kept,
    notes,
    warnings,
    agentsLeft,
    // The scopes whose .agents/skills holds Skill Forge, so the text names them for Kiro, and gives it no command: one could only
    // put Skill Forge into the project's .agents/skills, again or as a second copy.
    universalScopes: universal,
    // A version only, so nothing else reaches a command the user runs (skf-preflight.py's VERSION_RE); null for none.
    installedVersion: /^[\dA-Za-z][\dA-Za-z.+-]*$/.test(recorded) ? recorded : null,
    sidecar: sidecar ? posix(SIDECAR_DIR) : null,
    gitignore: { add: gitignore, entry: GITIGNORE_ENTRY },
    hasTableInCustom: lookup(parsed[CUSTOM_CONFIG], ['modules', MODULE_CODE]) !== undefined,
    leftovers,
    // The leftovers that are folders migrate has nothing to compare with, so the text gives their own reason.
    unreferenced,
    preflight,
    nothingToDo: !changes && !gitignore && leftovers.length === 0 && preflight?.ok === true,
    date: now.toISOString().slice(0, 10),
  };
}

/**
 * Write the restores into _bmad/custom/config.toml and read every one back
 * through the resolver. On any failure the file is put back as it was and an
 * error is thrown; its `backupKept` is set when the file could not be put
 * back, so the copy in the backup is the only one left.
 */
async function applyRestores(plan, { env }) {
  const file = path.join(plan.projectDir, CUSTOM_CONFIG);
  const before = await fs.readFile(file, 'utf8').catch((error) => {
    if (error.code === 'ENOENT') return null;
    throw error;
  });
  const text = withModuleKeys(
    before,
    plan.restores.map((restore) => [restore.key, restore.value, restore.source]),
    { hasTable: plan.hasTableInCustom, date: plan.date },
  );
  if (text === null) {
    const lines = plan.restores.map((restore) => `  ${restore.key} = ${tomlValue(restore.value)}`).join('\n');
    throw new Error(
      `${posix(CUSTOM_CONFIG)} holds [modules.${MODULE_CODE}] in a form migrate does not edit. Add these lines under [modules.${MODULE_CODE}] there by hand, then run migrate again:\n${lines}`,
    );
  }
  if (before !== null) await fs.outputFile(path.join(plan.projectDir, plan.backup, CUSTOM_CONFIG), before);
  const folderWas = await fs.pathExists(path.dirname(file));
  const putBack = async (cause) => {
    try {
      if (before === null) {
        await fs.remove(file);
        // The folder too, when the write made it.
        if (!folderWas) await fs.rmdir(path.dirname(file)).catch(() => {});
      } else {
        await fs.writeFile(file, before);
      }
    } catch (error) {
      const kept = before === null ? '' : ` Its original is in ${plan.backup}/${posix(CUSTOM_CONFIG)}.`;
      throw Object.assign(new Error(`${cause}; ${posix(CUSTOM_CONFIG)} could not be put back (${error.message}).${kept}`), {
        backupKept: before !== null,
      });
    }
  };
  try {
    await fs.outputFile(file, text);
  } catch (error) {
    const cause = `${posix(CUSTOM_CONFIG)} could not be written (${error.message})`;
    await putBack(cause);
    throw new Error(`${cause}; it is back as it was.`);
  }
  const resolved = resolveConfig(plan.python, plan.projectDir, [`modules.${MODULE_CODE}`], { env });
  if (!resolved.ok) {
    const cause = `the restored values did not read back (resolve_config.py failed: ${resolved.error})`;
    await putBack(cause);
    throw new Error(`${cause}; ${posix(CUSTOM_CONFIG)} is back as it was.`);
  }
  const effective = resolved.data[`modules.${MODULE_CODE}`] || {};
  const wrong = plan.restores.filter(
    (restore) =>
      normalized(plan.projectDir, restore.key, effective[restore.key]) !==
      normalized(plan.projectDir, restore.key, restore.expect ?? restore.value),
  );
  if (wrong.length > 0) {
    const listed = wrong.map(
      (restore) =>
        `${restore.key} reads ${JSON.stringify(effective[restore.key] ?? null)}, not ${JSON.stringify(restore.expect ?? restore.value)}`,
    );
    const cause = `the restored values did not read back (a higher config layer may set them): ${listed.join('; ')}`;
    await putBack(cause);
    throw new Error(`${cause}. ${posix(CUSTOM_CONFIG)} is back as it was.`);
  }
  return effective;
}

/**
 * Take the `wrote` bytes of a failed append off `file` again, which `fd` has
 * open; false when they may still be there. They stay when another process has
 * changed the file since, or put another in its place: a cut could take a line
 * of its own. The cut goes through a handle of its own, as Windows does not cut
 * a file through one opened to append.
 */
async function takeBack(file, fd, end, wrote) {
  if (wrote === 0) return true;
  let cut;
  try {
    cut = await fs.open(file, 'r+');
    const held = await fs.fstat(fd, { bigint: true });
    const named = await fs.fstat(cut, { bigint: true });
    if (named.dev !== held.dev || named.ino !== held.ino || named.size !== BigInt(end + wrote)) return false;
    await fs.ftruncate(cut, end);
    return true;
  } catch {
    return false;
  } finally {
    if (cut !== undefined) await fs.close(cut).catch(() => {});
  }
}

/**
 * Append `entry` to the project's .gitignore, on its own line, leaving every
 * byte already there as it is. A .gitignore that is missing is created; one
 * that cannot be read throws, and is not written. A failed write takes off
 * again what it wrote, or its error says that the line may be left cut. An
 * error that comes only when the file is closed is thrown as it is: the line
 * is then written, and may still not have reached the disk.
 */
async function appendGitignore(projectDir, entry) {
  const file = path.join(projectDir, '.gitignore');
  let bytes;
  try {
    bytes = await fs.readFile(file);
  } catch (error) {
    if (error.code !== 'ENOENT') throw error;
    bytes = Buffer.alloc(0);
  }
  const lead = bytes.length > 0 && bytes.at(-1) !== 0x0a ? '\n' : '';
  const line = Buffer.from(`${lead}${entry}\n`);
  const fd = await fs.open(file, 'a');
  try {
    const { size: end } = await fs.fstat(fd);
    let wrote = 0;
    try {
      while (wrote < line.length) {
        const { bytesWritten } = await fs.write(fd, line, wrote);
        wrote += bytesWritten;
      }
    } catch (error) {
      // Cut to `_bmad/`, the line would keep the whole install out of git.
      if (!(await takeBack(file, fd, end, wrote))) error.message += `; the line \`${entry}\` may be left cut in the file`;
      throw error;
    }
  } catch (error) {
    await fs.close(fd).catch(() => {}); // the user reads the error of the write
    throw error;
  }
  await fs.close(fd);
}

/**
 * Apply a plan from planMigration. Returns { moved, failed, effective,
 * checks }: once the moves start, an error is recorded in `failed` ({ path,
 * error }) and the report is still written, so the caller learns what moved.
 * Throws only before any move: when the backup cannot be made or the
 * restores fail. The backup is then removed, as nothing is in it, unless the
 * error's `backupKept` says it holds the only copy of a config file. The
 * error's `backupLeft` names the folder whenever it is still there: kept, or
 * not removed.
 */
async function applyMigration(plan, { env = process.env } = {}) {
  const root = plan.projectDir;
  const moved = [];
  let effective = null;
  const backupDir = plan.backup ? path.join(root, plan.backup) : null;
  let made = false;
  try {
    if (backupDir) {
      await fs.mkdir(backupDir);
      made = true;
      await fs.writeFile(path.join(backupDir, '.gitignore'), '*\n');
    }
    if (plan.restores.length > 0) effective = await applyRestores(plan, { env });
  } catch (error) {
    if (made && !error.backupKept) await fs.remove(backupDir).catch(() => {});
    if (made && (await fs.pathExists(backupDir))) error.backupLeft = plan.backup;
    throw error;
  }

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
    try {
      await appendGitignore(root, plan.gitignore.entry);
    } catch (error) {
      failed = { path: '.gitignore', error: `${plan.gitignore.entry} was not added: ${error.message}` };
    }
  }

  if (backupDir) {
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
    try {
      await fs.writeFile(path.join(backupDir, REPORT_FILE), `${JSON.stringify(report, null, 2)}\n`);
    } catch (error) {
      failed ??= { path: `${plan.backup}/${REPORT_FILE}`, error: error.message };
    }
  }
  return { moved, failed, effective, checks: await checkResult(root, plan) };
}

/**
 * The migration checklist items a test answers: _bmad/skf/ holds only
 * scripts/, no skf-manifest.yaml, no SKF 12 shared/ or knowledge/ files or
 * skf-* copies in any skills folder, a backup that ignores itself, and skf-preflight.py
 * --config-only reading the config as SKF 13 can start with (`preflight`
 * holds its status, code and error).
 */
async function checkResult(projectDir, plan) {
  // A folder that is gone holds nothing; one that cannot be listed is not shown to hold only scripts/.
  const entries = await fs.readdir(path.join(projectDir, V12_MODULE_DIR)).catch((error) => (error.code === 'ENOENT' ? [] : null));
  // The skills-folder signals of migration-1.toml's detect: shared/scripts/skf-preflight.py,
  // knowledge/skf-knowledge-index.csv, or an skf-* folder without bmod.toml.
  const ideLeft = (await readProjectState(projectDir, { homeDir: null })).v12Signals.filter((signal) => !signal.startsWith('_bmad/'));
  const backupIgnores = plan.backup
    ? (await fs.readFile(path.join(projectDir, plan.backup, '.gitignore'), 'utf8').catch(() => '')).split(/\r?\n/).includes('*')
    : null;
  return {
    module_folder_holds_only_scripts: entries !== null && entries.every((name) => name === V13_SCRIPTS),
    no_skf_manifest: !(await fs.pathExists(path.join(projectDir, V12_MANIFEST))),
    no_ide_leftovers: ideLeft.length === 0,
    ide_leftovers: ideLeft,
    backup_ignores_itself: backupIgnores,
    ...(plan.python ? preflightCheck(plan.python, projectDir) : {}),
  };
}

/** The preflight entries of checkResult. */
function preflightCheck(python, projectDir) {
  const { ok, status, code, error } = preflightConfig(python, projectDir);
  return { preflight_config_ok: ok, preflight: { status, code, error } };
}

module.exports = {
  BACKUP_PREFIX,
  CUSTOM_CONFIG,
  MigrateRefusal,
  REPORT_FILE,
  applyMigration,
  checkResult,
  listOf,
  normalized,
  plainTrue,
  planMigration,
  planMoves,
  v13Value,
  withModuleKeys,
};
