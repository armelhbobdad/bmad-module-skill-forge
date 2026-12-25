/**
 * SKF Lock Pin - How the project's skills-lock.json, where the skills CLI
 * records each skill's source and ref, says Skill Forge is pinned. pin moves
 * the pin, and the update notice names pin for an install that has one.
 */

const path = require('node:path');
const fs = require('fs-extra');
const { RECORD_FOLDER, REPOSITORY } = require('./v13-defaults');

const LOCK_FILE = 'skills-lock.json';
// A release or prerelease tag (v14.1.0, v14.1.0-rc.1), and a full commit SHA as the skills CLI takes one.
const TAG = /^v\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$/;
const COMMIT = /^[0-9a-f]{40}$/i;

/**
 * How the project's skills-lock.json records Skill Forge's record: `{ tag }`
 * for a release or prerelease tag (`v14.0.2`, `v14.1.0-rc.1`), `{ commit }`
 * for a full commit SHA, `{ ref }` for another ref (a branch), `{ branch:
 * true }` for the default branch (no ref), `{ source }` for another source (a
 * folder, a fork), or null when it has no entry for the record.
 */
async function readLockPin(root) {
  let data;
  try {
    data = JSON.parse(await fs.readFile(path.join(root, LOCK_FILE), 'utf8'));
  } catch {
    return null;
  }
  const entry = data?.skills?.[RECORD_FOLDER];
  if (!entry || typeof entry !== 'object') return null;
  const source = String(entry.source ?? '')
    .replace(/^https?:\/\/github\.com\//i, '')
    .replace(/\.git$/i, '');
  if (entry.sourceType !== 'github' || source.toLowerCase() !== REPOSITORY.toLowerCase()) {
    return { source: String(entry.source || 'an unknown source') };
  }
  if (typeof entry.ref !== 'string' || entry.ref === '') return { branch: true };
  if (TAG.test(entry.ref)) return { tag: entry.ref };
  return COMMIT.test(entry.ref) ? { commit: entry.ref.toLowerCase() } : { ref: entry.ref };
}

module.exports = { LOCK_FILE, readLockPin };
