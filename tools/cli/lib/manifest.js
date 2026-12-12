/**
 * SKF Manifest - Reads the manifest the Skill Forge 12 installer wrote to
 * _bmad/_config/skf-manifest.yaml: the IDEs it installed for and every file
 * it wrote. Uninstall reads it to remove a Skill Forge 12 install, and
 * migrate to know which shared/ files in an IDE skills folder were SKF's.
 * Nothing writes it any more: Skill Forge 13 installs through the skills CLI.
 */

const path = require('node:path');
const fs = require('fs-extra');
const yaml = require('js-yaml');

const MANIFEST_DIR = '_bmad/_config';
const MANIFEST_FILE = 'skf-manifest.yaml';

/**
 * Read the manifest, or return null when there is none or it does not parse.
 */
async function readManifest(projectDir) {
  const manifestPath = path.join(projectDir, MANIFEST_DIR, MANIFEST_FILE);
  try {
    const content = await fs.readFile(manifestPath, 'utf8');
    return yaml.load(content) || null;
  } catch {
    return null;
  }
}

module.exports = { readManifest, MANIFEST_DIR, MANIFEST_FILE };
