/**
 * Documentation Drift Validator
 *
 * Verifies that SKF docs agree with the canonical oh-my-skills output on
 * every version number, commit SHA, and library reference the docs cite.
 *
 * What it checks:
 * - The five places a release writes the SKF version agree with
 *   `package.json.version`: package-lock.json (`version` and
 *   `packages[""].version`), .claude-plugin/marketplace.json
 *   (`plugins[0].version`), the anchor `skf_version` in pinned.yaml and
 *   skills/bmod-skf/bmod.toml (`[bmod] version`). release.yaml writes all
 *   five in the release commit; tools/stamp-bmod.js lists and reads them
 *   (`node tools/stamp-bmod.js --check` runs this check alone)
 * - Every skill listed in `docs/_data/pinned.yaml` actually exists at the
 *   claimed version and commit in skills/<name>/<version>/<name>/metadata.json
 *   of oh-my-skills, read from the checkout's origin/main: what the checkout
 *   has checked out does not count. The branch is not fetched, so run
 *   `git fetch` in it first for the newest main (in a partial clone, git
 *   fetches each file it does not have yet as this reads it)
 * - The metadata.json `version` field matches the anchor `version`
 * - The metadata.json `source_commit` field matches the anchor `source_commit`
 * - Every `.md` file under `docs/` is grepped for `<library> v?<x.y.z>` strings;
 *   any that don't match the currently-pinned version for that library are flagged
 * - Known illustrative libraries (hono, drizzle-orm, ...) are whitelisted and
 *   allowed to carry any version number
 *
 * Usage:
 *   node tools/validate-docs-drift.js             # validate, exit 1 on drift
 *   OMS=/path/to/oh-my-skills node tools/validate-docs-drift.js
 *
 * Exit codes:
 *   0 — no drift detected
 *   1 — drift found; fix the docs or update docs/_data/pinned.yaml
 *   2: infrastructure failure (anchors file missing, yaml parse error)
 */

const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const yaml = require('js-yaml');

const { VERSION_PLACES, versionDrift } = require('./stamp-bmod.js');

const SKF_ROOT = path.resolve(__dirname, '..');
const DOCS_DIR = path.join(SKF_ROOT, 'docs');
const ANCHORS_PATH = path.join(DOCS_DIR, '_data', 'pinned.yaml');

function loadAnchors() {
  if (!fs.existsSync(ANCHORS_PATH)) {
    console.error(`error: anchors file not found at ${ANCHORS_PATH}`);
    process.exit(2);
  }
  try {
    return yaml.load(fs.readFileSync(ANCHORS_PATH, 'utf8'));
  } catch (error) {
    console.error(`error: could not parse ${ANCHORS_PATH}: ${error.message}`);
    process.exit(2);
  }
}

// The five version places, as tools/stamp-bmod.js reads them: pinned.yaml's
// skf_version only in the one line form release.yaml's sed rewrites.
function checkVersionPlaces() {
  return versionDrift(SKF_ROOT).map(
    (problem) =>
      `VERSION_DRIFT: ${problem}. Set every version place to the package.json version ` +
      `(see "The five version places" in docs/_internal/RELEASING.md); release.yaml writes all of them in the release commit`,
  );
}

function resolveOmsPath(anchors) {
  if (process.env.OMS) {
    return path.resolve(process.env.OMS);
  }
  return path.resolve(SKF_ROOT, anchors.oh_my_skills_path);
}

// Accept either a full SHA match or a short-SHA prefix match, as
// src/skf-update-skill/references/gap-driven.md §3 (the workspace drift
// guard) does: the pinned commit is often stored as an 8-char short
// hash. Both anchors and metadata are lowercased before comparison;
// blank / null values never match.
function commitsMatch(anchorCommit, metadataCommit) {
  if (!anchorCommit || !metadataCommit) return false;
  const a = String(anchorCommit).toLowerCase();
  const b = String(metadataCommit).toLowerCase();
  return a === b || a.startsWith(b) || b.startsWith(a);
}

// The branch the docs are checked against: what oh-my-skills publishes. Git is
// given the full name, so a local branch or tag called origin/main is not read.
const OMS_REF = 'origin/main';
const OMS_FULL_REF = 'refs/remotes/origin/main';

// A git hook exports its own repository's GIT_DIR, which would win over the
// folder: leave every GIT_* variable out, since this reads another repository.
function gitIn(dir, args) {
  const env = Object.fromEntries(Object.entries(process.env).filter(([name]) => !name.toUpperCase().startsWith('GIT_')));
  return execFileSync('git', args, { cwd: dir, env, encoding: 'utf8', maxBuffer: 64 * 1024 * 1024, stdio: ['ignore', 'pipe', 'pipe'] });
}

/** What git says of a command that failed, or why it did not start. */
function gitError(error) {
  return String(error.stderr || error.message).trim();
}

/** The commit OMS_REF names in the checkout at `omsPath`, or why there is none: `problem` is null when git only lacks the ref. */
function omsCommit(omsPath) {
  try {
    return { commit: gitIn(omsPath, ['rev-parse', '--verify', '--quiet', `${OMS_FULL_REF}^{commit}`]).trim() };
  } catch (error) {
    return { commit: null, problem: error.status === 1 ? null : gitError(error) };
  }
}

function checkCanonicalFiles(anchors, omsPath) {
  const errors = [];
  if (!fs.existsSync(omsPath) || !fs.statSync(omsPath).isDirectory()) {
    errors.push(
      `CRITICAL: oh_my_skills_path does not resolve to a directory: ${omsPath}`,
      `  hint: set OMS=/path/to/oh-my-skills or edit docs/_data/pinned.yaml`,
    );
    return errors;
  }

  const { commit, problem } = omsCommit(omsPath);
  if (!commit) {
    errors.push(
      problem
        ? `CRITICAL: git cannot read ${OMS_REF} in ${omsPath}: ${problem}`
        : `CRITICAL: no ${OMS_REF} in ${omsPath}: the docs are checked against that branch, not the files as they stand`,
      `  hint: OMS must be a git checkout of oh-my-skills with its remote named origin; run git fetch origin main:${OMS_FULL_REF} in it`,
    );
    return errors;
  }

  for (const [skillName, spec] of Object.entries(anchors.skills)) {
    const metadataPath = `skills/${skillName}/${spec.version}/${skillName}/metadata.json`;

    let text;
    try {
      if (!gitIn(omsPath, ['ls-tree', '--full-tree', '--name-only', commit, metadataPath]).trim()) {
        errors.push(`MISSING: ${skillName}@${spec.version}: expected ${metadataPath} on ${OMS_REF} (${commit.slice(0, 12)})`);
        continue;
      }
      text = gitIn(omsPath, ['cat-file', 'blob', `${commit}:${metadataPath}`]);
    } catch (error) {
      errors.push(`UNREADABLE: ${skillName}@${spec.version}: git cannot read ${metadataPath} on ${OMS_REF}: ${gitError(error)}`);
      continue;
    }

    let metadata;
    try {
      metadata = JSON.parse(text);
    } catch (error) {
      errors.push(`UNPARSEABLE: ${metadataPath} — ${error.message}`);
      continue;
    }

    if (metadata.version !== spec.version) {
      errors.push(`VERSION_DRIFT: ${skillName} — anchors say ${spec.version}, ` + `metadata.json says ${metadata.version}`);
    }

    if (!commitsMatch(spec.source_commit, metadata.source_commit)) {
      const anchorShort = (spec.source_commit || '').slice(0, 12);
      const realShort = (metadata.source_commit || '').slice(0, 12);
      errors.push(`COMMIT_DRIFT: ${skillName} — anchors say ${anchorShort}, ` + `metadata.json says ${realShort}`);
    }

    if (metadata.confidence_tier !== spec.confidence_tier) {
      errors.push(`TIER_DRIFT: ${skillName} — anchors say ${spec.confidence_tier}, ` + `metadata.json says ${metadata.confidence_tier}`);
    }

    if (metadata.source_authority !== spec.source_authority) {
      errors.push(
        `AUTHORITY_DRIFT: ${skillName} — anchors say ${spec.source_authority}, ` + `metadata.json says ${metadata.source_authority}`,
      );
    }
  }

  return errors;
}

function getMarkdownFiles(dir) {
  const files = [];
  function walk(currentDir) {
    const entries = fs.readdirSync(currentDir, { withFileTypes: true });
    for (const entry of entries) {
      if (entry.name.startsWith('_')) continue;
      const fullPath = path.join(currentDir, entry.name);
      if (entry.isDirectory()) {
        walk(fullPath);
      } else if (entry.isFile() && entry.name.endsWith('.md')) {
        files.push(fullPath);
      }
    }
  }
  walk(dir);
  return files;
}

function checkDocsForStaleVersions(anchors) {
  const errors = [];

  // Build map: library-name → current-version
  const libVersions = Object.fromEntries(Object.values(anchors.skills).map((spec) => [spec.library, spec.version]));
  const libs = Object.keys(libVersions);
  if (libs.length === 0) return errors;

  const illustrative = new Set(anchors.illustrative_libraries || []);

  // Pattern: <library-name><whitespace or @>v?<semver>
  // Word-boundary anchored to avoid partial matches inside other words.
  const libPattern = String.raw`\b(` + libs.map((l) => l.replaceAll(/[.*+?^${}()|[\\]\\\\]/g, String.raw`\\$&`)).join('|') + ')';
  const versionPattern = String.raw`[\s@]+v?(\d+\.\d+\.\d+)`;
  const regex = new RegExp(libPattern + versionPattern, 'gi');

  for (const mdFile of getMarkdownFiles(DOCS_DIR)) {
    const content = fs.readFileSync(mdFile, 'utf8');
    const lines = content.split('\n');
    for (const [idx, line] of lines.entries()) {
      for (const match of line.matchAll(regex)) {
        const lib = match[1].toLowerCase();
        if (illustrative.has(lib)) continue;
        const found = match[2];
        const expected = libVersions[lib];
        if (expected && found !== expected) {
          const relPath = path.relative(SKF_ROOT, mdFile);
          errors.push(`STALE_VERSION: ${relPath}:${idx + 1} — ${lib} v${found} (expected v${expected})`);
        }
      }
    }
  }

  return errors;
}

/** "<path> at origin/main (<commit>)", for the report. */
function checkedAgainst(omsPath) {
  const commit = fs.existsSync(omsPath) ? omsCommit(omsPath).commit : null;
  return commit ? `${omsPath} at ${OMS_REF} (${commit.slice(0, 12)})` : omsPath;
}

function main() {
  const anchors = loadAnchors();
  const omsPath = resolveOmsPath(anchors);

  const errors = [...checkVersionPlaces(), ...checkCanonicalFiles(anchors, omsPath), ...checkDocsForStaleVersions(anchors)];

  if (errors.length > 0) {
    console.error('DRIFT DETECTED:\n');
    for (const err of errors) {
      console.error(`  - ${err}`);
    }
    console.error(`\n${errors.length} drift finding(s). Fix the docs or update docs/_data/pinned.yaml.`);
    console.error('\nAnchors file: docs/_data/pinned.yaml');
    console.error(`Checked against: ${checkedAgainst(omsPath)}`);
    process.exit(1);
  }

  const skillCount = Object.keys(anchors.skills).length;
  const files = new Set(VERSION_PLACES.map((place) => place.file)).size;
  console.log(
    `OK: the ${files} version files hold ${anchors.skf_version}, as package.json does; ${skillCount} skills checked against ${checkedAgainst(omsPath)}, no drift.`,
  );
  process.exit(0);
}

if (require.main === module) main();

module.exports = { OMS_REF, checkCanonicalFiles };
