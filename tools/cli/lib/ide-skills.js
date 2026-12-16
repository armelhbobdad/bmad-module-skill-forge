/**
 * SKF IDE Skills - The skills folder of each platform (platform-codes.yaml)
 * and what Skill Forge 12's installer put there: the skf-* skill folders and
 * the files of its shared/ folder (and of the knowledge/ folder earlier
 * versions copied). Uninstall removes them from a Skill Forge 12 install and
 * migrate moves them into its backup; the classification never follows a
 * link and keeps every file SKF did not install.
 *
 * The installer that wrote these folders is gone: Skill Forge 13 installs
 * through the skills CLI (npx skills add) and `bmad setup skf`.
 */

const path = require('node:path');
const fs = require('fs-extra');
const yaml = require('js-yaml');
const { version: PACKAGE_VERSION } = require('../../../package.json');
const { commands } = require('./steps');

const PLATFORM_CODES_PATH = path.join(__dirname, 'platform-codes.yaml');

// OS and editor files, which a support folder's walk counts as SKF's beside its files.
const ARTIFACT_FILTER = new Set(['.DS_Store', 'Thumbs.db', 'desktop.ini', '._.DS_Store']);

// The support folders an IDE skills folder can hold beside the skf-* skills:
// the 12.x installer copied shared/ there, and earlier versions also copied knowledge/.
const SUPPORT_FOLDERS = ['shared', 'knowledge'];

/**
 * Load platform configuration from platform-codes.yaml.
 * Returns { platforms: { 'claude-code': { name, preferred, installer: { target_dir, legacy_targets } }, ... } }
 */
function loadPlatforms() {
  const content = fs.readFileSync(PLATFORM_CODES_PATH, 'utf8');
  return yaml.load(content);
}

/**
 * The paths the manifest's files.ide_skills lists, each normalized. A value
 * that is not a list reads as empty, and an item that is not a string is
 * skipped. The set only marks a file the walk finds inside a support folder:
 * a listed path the walk does not find there is never removed.
 */
function listedIdeFiles(manifest) {
  const list = manifest && typeof manifest === 'object' && manifest.files && manifest.files.ide_skills;
  if (!Array.isArray(list)) return new Set();
  return new Set(list.filter((entry) => typeof entry === 'string').map((entry) => path.normalize(entry)));
}

/**
 * Whether the regular file `file` (its lstat in `stat`) holds the same bytes
 * as `reference`. A reference that is missing, not a file or unreadable, or a
 * file that cannot be read, is no match.
 */
async function sameBytes(file, stat, reference) {
  try {
    const refStat = await fs.stat(reference);
    if (!refStat.isFile() || refStat.size !== stat.size) return false;
    const [bytes, refBytes] = await Promise.all([fs.readFile(file), fs.readFile(reference)]);
    return bytes.equals(refBytes);
  } catch {
    return false;
  }
}

/**
 * Whether a file at `rel` inside a support folder is bytecode or an OS file.
 */
function isArtifact(rel) {
  return rel.split(path.sep).includes('__pycache__') || rel.endsWith('.pyc') || ARTIFACT_FILTER.has(path.basename(rel));
}

/**
 * Sort what the support folder `<targetRel>/<name>` holds into the files SKF
 * installed, which `remove` lists, and every other entry, which `kept` lists,
 * both as project-relative paths. A regular file, found by an lstat walk
 * that never follows a link, is SKF's when its bytes equal the same path
 * under `<moduleDir>/<name>/`, or when files.ide_skills lists it. A bytecode or OS file is SKF's when the folder
 * also holds such a file, or holds nothing but folders and bytecode or OS
 * files. Anything else is kept: other bytes, a link, any other non-regular
 * entry and a folder the walk cannot list. The support folder itself is
 * kept whole when it is a link or not a folder. Returns null when it is gone.
 */
async function classifySupportFolder(projectDir, targetRel, name, { moduleDir, listed }) {
  const folderRel = path.join(targetRel, name);
  const folder = path.join(projectDir, folderRel);
  const result = { name, folder: folderRel, remove: [], kept: [] };
  let stat;
  try {
    stat = await fs.lstat(folder);
  } catch (error) {
    if (error.code === 'ENOENT') return null;
    result.kept.push(folderRel);
    return result;
  }
  if (!stat.isDirectory()) {
    result.kept.push(folderRel);
    return result;
  }

  const found = [];
  const others = [];
  const walk = async (relDir) => {
    let entries;
    try {
      entries = (await fs.readdir(path.join(folder, relDir))).sort();
    } catch {
      others.push(path.join(folderRel, relDir));
      return;
    }
    for (const entry of entries) {
      const rel = path.join(relDir, entry);
      const file = path.join(folder, rel);
      let entryStat;
      try {
        entryStat = await fs.lstat(file);
      } catch (error) {
        if (error.code !== 'ENOENT') others.push(path.join(folderRel, rel));
        continue;
      }
      if (entryStat.isDirectory()) {
        await walk(rel);
      } else if (entryStat.isFile()) {
        const matched =
          listed.has(path.normalize(path.join(folderRel, rel))) ||
          (Boolean(moduleDir) && (await sameBytes(file, entryStat, path.join(moduleDir, name, rel))));
        found.push({ path: path.join(folderRel, rel), matched, artifact: isArtifact(rel) });
      } else {
        others.push(path.join(folderRel, rel));
      }
    }
  };
  await walk('');

  const artifactsAreSkf = found.some((file) => file.matched) || (others.length === 0 && found.every((file) => file.artifact));
  for (const file of found) {
    if (file.matched || (file.artifact && artifactsAreSkf)) result.remove.push(file.path);
    else result.kept.push(file.path);
  }
  result.kept.push(...others);
  result.kept.sort();
  return result;
}

/**
 * Classify the IDE skills folder `targetRel`: its skf-* entries, removed
 * whole (but an skf-* folder holding a bmod.toml, a Skill Forge 13 skill the
 * skills CLI installed, which is never SKF 12's), and, for each support folder it holds, the files SKF installed and
 * the entries kept (see classifySupportFolder). Returns null when the folder
 * does not exist, and throws the read error when it cannot be read.
 */
async function classifyIdeTarget(projectDir, targetRel, { moduleDir, listed }) {
  let names;
  try {
    names = await fs.readdir(path.join(projectDir, targetRel));
  } catch (error) {
    if (error.code === 'ENOENT') return null;
    throw error;
  }
  names.sort();
  const support = [];
  for (const name of SUPPORT_FOLDERS) {
    if (!names.includes(name)) continue;
    const folder = await classifySupportFolder(projectDir, targetRel, name, { moduleDir, listed });
    if (folder) support.push(folder);
  }
  const skfEntries = [];
  for (const name of names) {
    if (name.startsWith('skf-') && !(await fs.pathExists(path.join(projectDir, targetRel, name, 'bmod.toml')))) skfEntries.push(name);
  }
  return { targetDir: targetRel, skfEntries, support };
}

/**
 * The classification of every platform's IDE skills folder that exists, one
 * per folder. A folder that cannot be read is left out. Uninstall's plan and
 * its removal both read this, so they never disagree.
 *
 * @param {string} projectDir - Project root directory
 * @param {{ moduleDir?: string, manifest?: object|null }} options - the SKF module folder on disk and the manifest read
 */
async function classifyIdeTargets(projectDir, { moduleDir, manifest } = {}) {
  const listed = listedIdeFiles(manifest);
  const seen = new Set();
  const targets = [];
  for (const platform of Object.values(loadPlatforms().platforms)) {
    const targetRel = platform.installer?.target_dir;
    if (!targetRel || seen.has(targetRel)) continue;
    seen.add(targetRel);
    let target;
    try {
      target = await classifyIdeTarget(projectDir, targetRel, { moduleDir, listed });
    } catch {
      continue;
    }
    if (target) targets.push(target);
  }
  return targets;
}

/**
 * The number of entries the IDE step removes from a classified folder: its
 * skf-* entries and each support folder holding a file SKF installed.
 */
function ideTargetEntryCount(target) {
  return target.skfEntries.length + target.support.filter((folder) => folder.remove.length > 0).length;
}

/**
 * Thrown when uninstall would remove a Skill Forge 12 install from a project
 * where Skill Forge 13 or later is installed or set up. Its `records` are
 * the signals found: each bmod-skf/bmod.toml record (a home folder's starts
 * with ~/), each config layer holding [modules.skf], and _bmad/skf/scripts/.
 * The message names what the removal would delete of Skill Forge 13's: its
 * skill folders, which carry the same skf-* names, when a record is in the
 * project, its module root when `scripts` (or the signal) says
 * _bmad/skf/scripts/ is there, and the sidecar it reads. Migrate moves the
 * SKF 12 files into a backup instead. When the only signals are records in
 * the home folder, which the removal leaves, it names none of those: it
 * names the install steps, which include migrate, and the Skill Forge 12
 * package's uninstall. In a BMAD v6 project (`v6`), where Skill Forge 13
 * cannot run and migrate refuses, the message says how to remove Skill Forge
 * 12 with its own package: the project's Skill Forge 13 skills first, when a
 * record is among the signals.
 */
class SkillsCliInstallError extends Error {
  constructor(records, { v6 = false, scripts = false } = {}) {
    const listed = records.map((record) => `  ${record}`).join('\n');
    const c = commands();
    const projectRecord = records.some((record) => record.endsWith('bmod.toml') && !record.startsWith('~/'));
    const moduleRoot = scripts || records.includes('_bmad/skf/scripts/');
    const homeOnly = records.length > 0 && records.every((record) => record.startsWith('~/'));
    const atRisk = [
      ...(projectRecord ? ['its skf-* skill folders'] : []),
      ...(moduleRoot ? ['its module root _bmad/skf/scripts/'] : []),
      'the sidecar _bmad/_memory/forger-sidecar/',
    ];
    const atRiskText = atRisk.length > 1 ? `${atRisk.slice(0, -1).join(', ')} and ${atRisk.at(-1)}` : atRisk[0];
    let message;
    if (v6) {
      message =
        `Files of Skill Forge 13 or later are in this project:\n${listed}\n` +
        'This project uses BMAD v6 (_bmad/_config/manifest.yaml, and no BMAD v7 core tools), where Skill Forge 13 or later ' +
        'cannot run and migrate cannot move Skill Forge 12 aside. To remove Skill Forge 12, ' +
        (records.some((record) => record.endsWith('bmod.toml'))
          ? `first remove the skills of Skill Forge 13 or later with "${c.skillsRemove}" (pick bmod-skf and the skf-* skills), then `
          : '') +
        `run "${c.stayOn12Uninstall}"` +
        (scripts ? ', which removes _bmad/skf/ whole, its scripts/ folder included' : '') +
        '. Nothing was changed.';
    } else if (homeOnly) {
      message =
        `Skill Forge 13 or later is installed for the user, in the home folder:\n${listed}\n` +
        'The Skill Forge 12 uninstall would not touch it, but it would delete the Skill Forge 12 settings, which moving ' +
        `this project to Skill Forge ${PACKAGE_VERSION} keeps: "${c.helperInstall}" prints those steps, whose "${c.migrate}" step moves ` +
        'the Skill Forge 12 files into a backup and restores those settings. To remove Skill Forge 12 alone, run ' +
        `"${c.stayOn12Uninstall}". Nothing was changed.`;
    } else {
      message =
        `Skill Forge 13 or later is installed or set up for this project:\n${listed}\n` +
        `The Skill Forge 12 uninstall would delete what Skill Forge 13 or later uses: ${atRiskText}. ` +
        `Move the Skill Forge 12 files into a backup instead: run ${c.migrateByHand}. To remove Skill Forge 13 or later, ` +
        'ask the bmad skill to remove module skf, then run "npx skills remove". Nothing was changed.';
    }
    super(message);
    this.name = 'SkillsCliInstallError';
    this.records = records;
  }
}

/**
 * Remove each folder under `dir` left with no entries, then `dir` itself
 * when it is empty, never following a link. Returns whether `dir` went.
 */
async function removeEmptyFolders(dir) {
  let names;
  try {
    if (!(await fs.lstat(dir)).isDirectory()) return false;
    names = await fs.readdir(dir);
  } catch {
    return false;
  }
  let left = names.length;
  for (const name of names) {
    if (await removeEmptyFolders(path.join(dir, name))) left--;
  }
  if (left > 0) return false;
  try {
    await fs.rmdir(dir);
    return true;
  } catch {
    return false;
  }
}

/**
 * Apply a classification: remove the skf-* entries whole, then the files SKF
 * installed in each support folder, then each folder there left empty. A
 * support folder holding no file SKF installed is not touched, and the
 * skills folder itself always stays. Returns whether anything went, and the
 * entries kept in the support folders files were removed from.
 */
async function cleanIdeTarget(projectDir, target) {
  const dir = path.join(projectDir, target.targetDir);
  let removed = false;
  const kept = [];
  for (const name of target.skfEntries) {
    await fs.remove(path.join(dir, name));
    removed = true;
  }
  for (const folder of target.support) {
    if (folder.remove.length === 0) continue;
    for (const file of folder.remove) {
      try {
        await fs.unlink(path.join(projectDir, file));
      } catch (error) {
        if (error.code !== 'ENOENT') throw error;
      }
    }
    removed = true;
    await removeEmptyFolders(path.join(projectDir, folder.folder));
    kept.push(...folder.kept);
  }
  return { removed, kept };
}

/**
 * Remove legacy command files from old IDE target directories.
 * Handles migration from command-file approach to skill-directory approach.
 */
async function cleanLegacyTargets(projectDir, platform) {
  const legacyTargets = platform.installer?.legacy_targets || [];

  for (const legacyDir of legacyTargets) {
    const fullPath = path.join(projectDir, legacyDir);
    if (!(await fs.pathExists(fullPath))) continue;

    try {
      const files = await fs.readdir(fullPath);
      for (const file of files) {
        // Remove SKF-specific command files from legacy directories
        if (file.startsWith('bmad-skf-') || file.startsWith('bmad-agent-skf-')) {
          await fs.remove(path.join(fullPath, file));
        }
      }

      // Remove empty directories
      const remaining = await fs.readdir(fullPath);
      if (remaining.length === 0) {
        await fs.remove(fullPath);
        // Also try to remove empty parent
        const parentDir = path.dirname(fullPath);
        try {
          const parentRemaining = await fs.readdir(parentDir);
          if (parentRemaining.length === 0) await fs.remove(parentDir);
        } catch {
          /* ignore */
        }
      }
    } catch {
      /* non-critical, continue */
    }
  }
}

/**
 * Remove what SKF installed from every platform's IDE skills folder that
 * exists (see classifyIdeTargets), and the command files earlier releases
 * left in each one's legacy folders. Used during uninstall. Returns the
 * skills folders something was removed from and the entries kept in the
 * support folders files were removed from, as project-relative paths.
 *
 * @param {string} projectDir - Project root directory
 * @param {{ moduleDir?: string, manifest?: object|null }} options - the SKF module folder on disk and the manifest read
 * @returns {Promise<{ cleaned: string[], kept: string[] }>}
 */
async function removeAllSkfSkills(projectDir, { moduleDir, manifest } = {}) {
  const targets = await classifyIdeTargets(projectDir, { moduleDir, manifest });
  const cleaned = [];
  const kept = [];
  for (const target of targets) {
    const result = await cleanIdeTarget(projectDir, target);
    if (result.removed) cleaned.push(target.targetDir);
    kept.push(...result.kept);
  }
  // Every platform whose skills folder exists, a folder classifyIdeTargets cannot read included.
  for (const platform of Object.values(loadPlatforms().platforms)) {
    const targetRel = platform.installer?.target_dir;
    if (targetRel && (await fs.pathExists(path.join(projectDir, targetRel)))) await cleanLegacyTargets(projectDir, platform);
  }
  return { cleaned, kept };
}

module.exports = {
  classifyIdeTargets,
  classifySupportFolder,
  ideTargetEntryCount,
  loadPlatforms,
  removeAllSkfSkills,
  removeEmptyFolders,
  SkillsCliInstallError,
};
