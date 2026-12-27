/**
 * SKF Project State - What a project holds, read without changing anything:
 * the bmad skill, BMAD v7 and v6 markers (with the modules and IDEs a BMAD
 * v6 manifest records), a Skill Forge 13 record installed through the skills
 * CLI, its [modules.skf] table, and the footprint a Skill Forge 12 install
 * left.
 *
 * Skills folders are the target_dir of every platform in platform-codes.yaml,
 * in the project and in the home folder (the skills CLI installs there with
 * -g). Every check is a path test: a folder that cannot be read reads as
 * holding nothing, except _bmad/skf/, whose error is kept with the path it
 * stops at (`moduleUnreadable`), since what it holds decides whether Skill
 * Forge 13 is set up and what migrate moves.
 */

const os = require('node:os');
const path = require('node:path');
const fs = require('fs-extra');
const yaml = require('js-yaml');
const { loadPlatforms } = require('./ide-skills');
const { MODULE_CODE, RECORD_FOLDER } = require('./v13-defaults');

/** BMAD v7 core-tools scripts a v6 install never has (a v6.12 install already has resolve_config.py). */
const V7_SCRIPT_MARKERS = ['setup_check.py', 'knowledge.py', 'bmod_utils.py'];
/** The record BMAD v7's core tools install beside the bmad skill. */
const CORE_TOOLS_RECORD = path.join('bmod-core-tools', 'bmod.toml');
/** The manifest a BMAD v6 install writes. */
const V6_MANIFEST = path.join('_bmad', '_config', 'manifest.yaml');
/** BMAD v7's config resolver, which setup installs. */
const RESOLVER = path.join('_bmad', 'scripts', 'resolve_config.py');
/** The config layers resolve_config.py merges for a project, lowest first. */
const CONFIG_LAYERS = [
  path.join('_bmad', 'config.toml'),
  path.join('_bmad', 'custom', 'config.toml'),
  path.join('_bmad', 'custom', 'config.user.toml'),
];

/** The Skill Forge 12 paths: its module folder, config, manifest and learning copy. */
const V12_MODULE_DIR = path.join('_bmad', 'skf');
const V12_CONFIG = path.join(V12_MODULE_DIR, 'config.yaml');
const V12_MANIFEST = path.join('_bmad', '_config', 'skf-manifest.yaml');
const V12_SHARED = path.join(V12_MODULE_DIR, 'shared');
const V12_LEARNING = '_skf-learn';
/** What `bmad setup skf` installs under _bmad/skf/: the only entry SKF 13 keeps there. */
const V13_SCRIPTS = 'scripts';
/**
 * The helper every SKF 13 workflow starts with, which only `bmad setup skf`
 * installs. A [modules.skf] table alone is no setup: BMAD v6's custom-module
 * installer writes one for SKF 12 too.
 */
const V13_PREFLIGHT = path.join(V12_MODULE_DIR, V13_SCRIPTS, 'skf-preflight.py');
// The template BMAD v6.12 wrote unfilled for a key it never asked about ("{project-root}/{value}").
const UNFILLED = '{value}';

/** Whether a config value is BMAD v6's unfilled template, which reads as unset. */
function isUnfilled(value) {
  return typeof value === 'string' && value.includes(UNFILLED);
}

// skf-preflight.py's resolve_folder: a {...} token left once a leading {project-root} segment is taken off.
const PROJECT_ROOT_LEAD = /^\{project-root\}(?:[/\\]+|$)/;
const PLACEHOLDER = /\{[^{}]*\}/;
const FOLDERS = new Set(['skills_output_folder', 'forge_data_folder', 'sidecar_path']);

/**
 * Whether Skill Forge 13 cannot use a [modules.skf] value, which then reads as
 * unset: a sidecar_path that is empty or not set (skf-preflight.py halts on it
 * with SIDECAR_UNDEFINED, as on a placeholder), a folder holding a placeholder
 * such as BMAD v6's unfilled "{project-root}/{value}", and that template in
 * any other key.
 */
function isUnusable(key, value) {
  if (key === 'sidecar_path' && (value === undefined || value === null || value === '' || typeof value === 'object')) return true;
  if (FOLDERS.has(key)) return typeof value === 'string' && PLACEHOLDER.test(value.replace(PROJECT_ROOT_LEAD, ''));
  return isUnfilled(value);
}

const SIDECAR_DIR = path.join('_bmad', '_memory', 'forger-sidecar');

/** Forward slashes, for paths shown to the user and compared in tests. */
function posix(file) {
  return file.split(path.sep).join('/');
}

/** Each platform's skills folder, relative to its base folder, once each, in platform order. */
function skillsFolders() {
  const seen = new Set();
  const folders = [];
  for (const platform of Object.values(loadPlatforms().platforms)) {
    const target = platform.installer?.target_dir;
    if (!target || seen.has(target)) continue;
    seen.add(target);
    folders.push(target);
  }
  return folders;
}

async function lstatOrNull(file) {
  try {
    return await fs.lstat(file);
  } catch {
    return null;
  }
}

async function isFile(file) {
  try {
    return (await fs.stat(file)).isFile();
  } catch {
    return false;
  }
}

async function isDirectory(file) {
  try {
    return (await fs.stat(file)).isDirectory();
  } catch {
    return false;
  }
}

/** The names in `dir`, sorted, or [] when it cannot be read. */
async function namesIn(dir) {
  try {
    return (await fs.readdir(dir)).sort();
  } catch {
    return [];
  }
}

/** The errors that say a path is not there, rather than there and out of reach. */
const ABSENT = new Set(['ENOENT', 'ENOTDIR']);

/** The errors that say the user may not read a path. */
const REFUSED = new Set(['EACCES', 'EPERM']);

/**
 * Where reading `rel` (a path in the project `root`) stopped with `cause`:
 * { path, code }, the path as shown to the user, a folder's with a slash
 * after it, and the error's code (EACCES, for one). The path is the first
 * part of `rel` that cannot be reached, or the folder above it when that
 * folder cannot be searched, else `rel` itself (`folder` says whether that is
 * a folder). A link that leads to nothing that can be reached is shown with
 * no slash, as rm fails on one given with it, and the project folder in full,
 * as a command given --project-root can run from another folder.
 */
async function unreadableAt(root, rel, cause, { folder = false } = {}) {
  const code = cause.code ?? cause.message;
  const parts = rel.split(path.sep);
  const named = (count) => parts.slice(0, count).join('/');
  const shown = (count) => (count === 0 ? root : `${named(count)}${folder || count < parts.length ? '/' : ''}`);
  for (let count = 1; count <= parts.length; count++) {
    const part = path.join(root, ...parts.slice(0, count));
    try {
      await fs.stat(part);
      continue;
    } catch {
      // Out of reach: this part, or the folder above it.
    }
    try {
      const link = (await fs.lstat(part)).isSymbolicLink();
      return { path: link ? named(count) : shown(count), code };
    } catch (error) {
      return { path: shown(REFUSED.has(error.code) ? count - 1 : count), code };
    }
  }
  return { path: shown(parts.length), code };
}

/** The names in the folder `rel` of `root`, sorted, and where reading it stopped when it is there (unreadableAt), else null. */
async function listFolder(root, rel) {
  try {
    return { names: (await fs.readdir(path.join(root, rel))).sort(), unreadable: null };
  } catch (error) {
    return { names: [], unreadable: ABSENT.has(error.code) ? null : await unreadableAt(root, rel, error, { folder: true }) };
  }
}

/** Whether `rel` of `root` is a file, and where looking for it stopped when it may be there (unreadableAt), else null. */
async function findFile(root, rel) {
  try {
    return { found: (await fs.stat(path.join(root, rel))).isFile(), unreadable: null };
  } catch (error) {
    return { found: false, unreadable: ABSENT.has(error.code) ? null : await unreadableAt(root, rel, error) };
  }
}

/**
 * What to do when _bmad/skf/ or a path in it is there but cannot be read
 * (`unreadable`, from unreadableAt): the path and the error, the fix for that
 * error, then the command to run again (`again`). The one text every command
 * gives, so none can drift from it: only a permission error gets the advice
 * on permissions.
 */
function unreadableModuleText({ path: at, code }, again) {
  let fix = 'Fix the cause of that error';
  if (REFUSED.has(code)) {
    fix = 'Fix its permissions, for example give it and what it holds back to your user if a sudo run left them owned by root';
  } else if (code === 'ELOOP') {
    fix = 'It is a link caught in a loop, so it leads nowhere: delete it';
  }
  return `${at} could not be read (${code}), so what it holds is not known. ${fix}, then run ${again} again.`;
}

/**
 * The `version` of the [bmod] table of a bmod.toml text, or null. Upstream
 * stamps exactly one `version = "..."` line inside [bmod].
 */
function recordVersion(text) {
  let inBmod = false;
  for (const line of String(text).split(/\r?\n/)) {
    const header = /^\s*\[([^\]]*)\]/.exec(line);
    if (header) {
      inBmod = header[1].trim() === 'bmod';
      continue;
    }
    const match = inBmod && /^\s*version\s*=\s*["']([^"']*)["']/.exec(line);
    if (match) return match[1];
  }
  return null;
}

/**
 * Whether a TOML text defines [modules.skf]: its table header, one of its
 * subtables, a dotted modules.skf key, or an skf key under [modules]. A
 * line-level read for reports; migrate reads the layers with Python's tomllib.
 */
function definesModuleTable(text) {
  const quoted = (name) => `(?:${name}|"${name}"|'${name}')`;
  const modules = quoted('modules');
  const skf = quoted(MODULE_CODE);
  let table = '';
  for (const line of String(text).split(/\r?\n/)) {
    const header = new RegExp(String.raw`^\s*\[\s*(${modules}(?:\s*\.\s*[^\]]+)?)\s*\]`).exec(line);
    if (/^\s*\[/.test(line)) {
      table = header ? header[1].replaceAll(/["'\s]/g, '') : '';
      if (table === `modules.${MODULE_CODE}` || table.startsWith(`modules.${MODULE_CODE}.`)) return true;
      continue;
    }
    if (table === '' && new RegExp(String.raw`^\s*${modules}\s*\.\s*${skf}\s*[.=]`).test(line)) return true;
    if (table === 'modules' && new RegExp(String.raw`^\s*${skf}\s*[.=]`).test(line)) return true;
  }
  return false;
}

/** Where BMAD v6 clones a custom module's git source on this machine (CustomModuleManager.getCacheDir, 6.12.4). */
const V6_CACHE = path.join('.bmad', 'cache', 'custom-modules');
/** A git ref BMAD v6 takes as an @ suffix of a source (CustomModuleManager.parseSource, 6.12.4). */
const V6_REF = /^[\w.+/-]+$/;

/**
 * The folder under BMAD v6's cache a git source is cloned into, as
 * BMAD v6 6.12.4 derives it (CustomModuleManager.parseSource's cacheKey):
 * `<host>/<owner>/<repo>` from `git@host:owner/repo.git`, or the host and
 * path of an http(s) URL, a browser `/tree/<ref>/...` tail and a trailing
 * `.git` dropped. Null for anything else.
 */
function v6CacheKey(repoUrl) {
  const ssh = /^git@([^:]+):(.+?)\/([^/.]+?)(?:\.git)?$/.exec(repoUrl);
  if (ssh) return `${ssh[1]}/${ssh[2]}/${ssh[3]}`;
  if (!/^https?:\/\//i.test(repoUrl)) return null;
  let url;
  try {
    url = new URL(repoUrl);
  } catch {
    return null;
  }
  let repoPath = url.pathname.replace(/^\/+/, '').replace(/\/+$/, '');
  for (const pattern of [
    /^(.+?)\/(?:-\/)?(?:tree|blob)\/([^/]+)(?:\/(.+))?$/,
    /^(.+?)\/src\/(?:branch\/|commit\/|tag\/)?([^/]+)(?:\/(.+))?$/,
  ]) {
    const match = pattern.exec(repoPath);
    if (match) {
      repoPath = match[1];
      break;
    }
  }
  repoPath = repoPath.replace(/\.git$/i, '');
  return url.host && repoPath ? `${url.host}/${repoPath}` : null;
}

/**
 * What a BMAD v6 manifest records: the code of each module it installed, the
 * IDEs it set up, whether Skill Forge came from a custom source (`npx
 * bmad-method@6 install --custom-source <repository>`), each custom module
 * installed from a local folder that is still there (`localSources`: its code
 * and the folder, as the manifest records it) or is not
 * (`missingLocalSources`, the same), and each custom module
 * installed from a git source (`gitSources`: its code, the repository URL,
 * the ref the manifest records it pinned to, if any, and whether BMAD v6's
 * cache on this machine, ~/.bmad/cache/custom-modules/, holds a clone of
 * it). Null when the file is missing or does not parse.
 */
async function readV6Install(root) {
  let data;
  try {
    data = yaml.load(await fs.readFile(path.join(root, V6_MANIFEST), 'utf8'));
  } catch {
    return null;
  }
  if (!data || typeof data !== 'object') return null;
  const entries = Array.isArray(data.modules) ? data.modules.filter((entry) => entry && typeof entry.name === 'string') : [];
  const localSources = [];
  const missingLocalSources = [];
  const gitSources = [];
  for (const entry of entries) {
    if (entry.source !== 'custom') continue;
    if (typeof entry.localPath === 'string' && entry.localPath !== '') {
      const there = await isDirectory(path.resolve(root, entry.localPath));
      (there ? localSources : missingLocalSources).push({ name: entry.name, path: entry.localPath });
      continue;
    }
    const key = typeof entry.repoUrl === 'string' ? v6CacheKey(entry.repoUrl.trim()) : null;
    if (!key) continue;
    // BMAD v6 records a ref only for a source it cloned at one (channel pinned); 6.12.4 records main even then.
    const ref = entry.channel === 'pinned' && typeof entry.version === 'string' && V6_REF.test(entry.version) ? entry.version : null;
    const cloned = await isDirectory(path.join(os.homedir(), V6_CACHE, ...key.split('/')));
    gitSources.push({ name: entry.name, repoUrl: entry.repoUrl.trim(), ref, cloned });
  }
  return {
    modules: entries.map((entry) => entry.name),
    ides: Array.isArray(data.ides) ? data.ides.filter((ide) => typeof ide === 'string') : [],
    customSkf: entries.some((entry) => entry.name === MODULE_CODE && entry.source === 'custom'),
    localSources,
    missingLocalSources,
    gitSources,
  };
}

/**
 * The records found, one per file in each scope: a record reached through
 * more than one skills folder (the skills CLI links .claude/skills/bmod-skf
 * to .agents/skills/bmod-skf by default, and one platform's skills folder can
 * be a link to another's) is listed once, under the path with no link in it,
 * or under the first path found when each one has a link. `found` holds each
 * record with the file's real path (`real`, null when it cannot be read) and
 * whether a link leads to it (`linked`), in the order they were found.
 */
function onePerFile(found) {
  const kept = new Map();
  for (const entry of found) {
    const key = entry.real === null ? `${entry.scope}\0path\0${entry.record.path}` : `${entry.scope}\0${entry.real}`;
    const held = kept.get(key);
    if (!held || (held.linked && !entry.linked)) kept.set(key, entry);
  }
  const keep = new Set(kept.values());
  return found.filter((entry) => keep.has(entry)).map((entry) => entry.record);
}

/**
 * Read a project's state. `homeDir` is the folder the skills CLI's global
 * installs sit under (os.homedir() unless given).
 *
 * @param {string} projectDir - Project root
 * @param {{ homeDir?: string }} options
 */
async function readProjectState(projectDir, { homeDir = os.homedir() } = {}) {
  const root = path.resolve(projectDir);
  const folders = skillsFolders();
  const bases = [{ scope: 'project', dir: root }];
  const inHome = Boolean(homeDir) && path.resolve(homeDir) === root;
  if (homeDir && !inHome) bases.push({ scope: 'global', dir: path.resolve(homeDir) });

  // The bmad skill, the v7 core-tools record and SKF 13 records, in every skills folder.
  const bmadSkill = [];
  const coreToolsRecords = [];
  const found = [];
  for (const base of bases) {
    const realBase = await fs.realpath(base.dir).catch(() => base.dir);
    for (const folder of folders) {
      const dir = path.join(base.dir, folder);
      const shown = base.scope === 'project' ? posix(folder) : `~/${posix(folder)}`;
      if (await isFile(path.join(dir, 'bmad', 'SKILL.md'))) bmadSkill.push(`${shown}/bmad`);
      if (await isFile(path.join(dir, CORE_TOOLS_RECORD))) coreToolsRecords.push(`${shown}/${posix(CORE_TOOLS_RECORD)}`);
      const record = path.join(dir, RECORD_FOLDER, 'bmod.toml');
      if (await isFile(record)) {
        const text = await fs.readFile(record, 'utf8').catch(() => '');
        const real = await fs.realpath(record).catch(() => null);
        found.push({
          record: { path: `${shown}/${RECORD_FOLDER}/bmod.toml`, scope: base.scope, version: recordVersion(text) },
          scope: base.scope,
          real,
          linked: real !== path.join(realBase, folder, RECORD_FOLDER, 'bmod.toml'),
        });
      }
    }
  }
  const records = onePerFile(found);

  const v7Scripts = [];
  for (const name of V7_SCRIPT_MARKERS) {
    const file = path.join('_bmad', 'scripts', name);
    if (await isFile(path.join(root, file))) v7Scripts.push(posix(file));
  }
  const v7Markers = [...v7Scripts, ...coreToolsRecords];
  const v6Manifest = await isFile(path.join(root, V6_MANIFEST));

  // [modules.skf] in each layer that holds it.
  const moduleTableIn = [];
  for (const layer of CONFIG_LAYERS) {
    const text = await fs.readFile(path.join(root, layer), 'utf8').catch(() => null);
    if (text !== null && definesModuleTable(text)) moduleTableIn.push(posix(layer));
  }

  // The Skill Forge 12 footprint: the detect signals of migration-1.toml.
  const v12Signals = [];
  if (await isFile(path.join(root, V12_CONFIG))) v12Signals.push(posix(V12_CONFIG));
  if (await isFile(path.join(root, V12_MANIFEST))) v12Signals.push(posix(V12_MANIFEST));
  if (await isDirectory(path.join(root, V12_SHARED))) v12Signals.push(`${posix(V12_SHARED)}/`);
  for (const folder of folders) {
    const dir = path.join(root, folder);
    if (await isFile(path.join(dir, 'shared', 'scripts', 'skf-preflight.py')))
      v12Signals.push(`${posix(folder)}/shared/scripts/skf-preflight.py`);
    // The knowledge/ folder the installers before 12.0.0 copied beside shared/: every release from 1.0.0 to 11.x
    // shipped this index in it.
    if (await isFile(path.join(dir, 'knowledge', 'skf-knowledge-index.csv')))
      v12Signals.push(`${posix(folder)}/knowledge/skf-knowledge-index.csv`);
    for (const name of await namesIn(dir)) {
      if (!name.startsWith('skf-')) continue;
      const stat = await lstatOrNull(path.join(dir, name));
      if (stat && stat.isDirectory() && !(await isFile(path.join(dir, name, 'bmod.toml')))) v12Signals.push(`${posix(folder)}/${name}/`);
    }
  }

  // _bmad/skf/ there but out of reach (it cannot be listed, or searched for the preflight), as after a sudo run left
  // it owned by root: what it holds is then not known, rather than missing.
  const moduleFolder = await listFolder(root, V12_MODULE_DIR);
  const moduleEntries = moduleFolder.names.filter((name) => name !== V13_SCRIPTS);
  const preflight = await findFile(root, V13_PREFLIGHT);
  const v13Preflight = preflight.found;

  return {
    projectDir: root,
    bmadSkill,
    v7Markers,
    v6Manifest,
    v6Only: v6Manifest && v7Markers.length === 0,
    // The BMAD v6 manifest's modules and IDEs, and whether Skill Forge is one of its custom modules.
    v6Install: v6Manifest ? await readV6Install(root) : null,
    resolver: await isFile(path.join(root, RESOLVER)),
    moduleTableIn,
    // Set up by bmad setup skf: its [modules.skf] table, and the scripts it installs.
    setUp: moduleTableIn.length > 0 && v13Preflight,
    records,
    // Where the first record's install is, as the skills CLI names a scope: `project` or `global`. Null with no record,
    // and in the home folder itself, whose skills folders both scopes share.
    installScope: inHome ? null : (records[0]?.scope ?? null),
    v13: records.length > 0,
    v12Signals,
    v12: v12Signals.length > 0,
    v12Leftovers:
      moduleEntries.length > 0 ||
      (await fs.pathExists(path.join(root, V12_MANIFEST))) ||
      (await fs.pathExists(path.join(root, V12_LEARNING))),
    v13Scripts: await isDirectory(path.join(root, V12_MODULE_DIR, V13_SCRIPTS)),
    v13Preflight,
    // Where looking for the preflight stopped ({ path, code }), or null: then v13Preflight and setUp say nothing.
    preflightUnreadable: preflight.unreadable,
    // Where reading _bmad/skf/ stopped ({ path, code }, the code EACCES, for one), its scripts/ included, or null: then
    // the signals under _bmad/skf/ and v12Leftovers may miss some of what it holds.
    moduleUnreadable: moduleFolder.unreadable ?? preflight.unreadable,
  };
}

module.exports = {
  CONFIG_LAYERS,
  RESOLVER,
  SIDECAR_DIR,
  V12_CONFIG,
  V12_LEARNING,
  V12_MANIFEST,
  V12_MODULE_DIR,
  V13_PREFLIGHT,
  V13_SCRIPTS,
  V6_MANIFEST,
  definesModuleTable,
  isDirectory,
  isFile,
  isUnfilled,
  isUnusable,
  posix,
  readProjectState,
  recordVersion,
  skillsFolders,
  unreadableAt,
  unreadableModuleText,
};
