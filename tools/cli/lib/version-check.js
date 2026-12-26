/**
 * SKF Version Check
 * Async, non-blocking check against the npm registry.
 * Returns a promise that resolves to an update notice string (or null).
 */

const https = require('node:https');
const chalk = require('chalk');
const { readLockPin } = require('./lock-pin');
const { readProjectState } = require('./project-state');

const PACKAGE_NAME = 'bmad-module-skill-forge';
const REGISTRY_URL = `https://registry.npmjs.org/${PACKAGE_NAME}/latest`;
const TIMEOUT_MS = 3000;
// Every version of the package, in npm's abbreviated form: each with its deprecation, without the readme.
const RELEASES_URL = `https://registry.npmjs.org/${PACKAGE_NAME}`;
const ABBREVIATED = 'application/vnd.npm.install-v1+json; q=1.0, application/json; q=0.8, */*';
const RELEASES_TIMEOUT_MS = 15_000;
// The abbreviated document was about 95 KB at 14.0.2: a far larger answer is not one.
const MAX_RELEASES_BYTES = 16 * 1024 * 1024;
// The first x.y or x.y.z in a string: `0.45`, `v3.0.0-rc.1`, `ast-grep 0.42.2`.
const VERSION_IN_TEXT = /(\d+)\.(\d+)(?:\.(\d+))?/;

function fetchLatestVersion() {
  return new Promise((resolve) => {
    const req = https.get(REGISTRY_URL, { timeout: TIMEOUT_MS }, (res) => {
      if (res.statusCode !== 200) {
        resolve(null);
        res.resume();
        return;
      }

      let data = '';
      res.on('data', (chunk) => {
        data += chunk;
      });
      res.on('end', () => {
        try {
          const json = JSON.parse(data);
          resolve(json.version || null);
        } catch {
          resolve(null);
        }
      });
    });

    req.on('error', () => resolve(null));
    req.on('timeout', () => {
      req.destroy();
      resolve(null);
    });
  });
}

/**
 * Every version npm has of this package, each with its deprecation message
 * (null when it has none). Resolves `{ versions }`, or `{ error }` with a
 * short reason when the registry cannot be read (offline, an HTTP error, no
 * answer within `timeoutMs`, an answer that is no version list); never
 * rejects.
 */
function fetchReleases({ timeoutMs = RELEASES_TIMEOUT_MS } = {}) {
  return new Promise((resolve) => {
    let settled = false;
    let req;
    const done = (result) => {
      if (settled) return;
      settled = true;
      resolve(result);
    };
    try {
      req = https.get(RELEASES_URL, { timeout: timeoutMs, headers: { Accept: ABBREVIATED } }, (res) => {
        if (res.statusCode !== 200) {
          res.resume();
          done({ error: `the registry answered HTTP ${res.statusCode}` });
          return;
        }
        let data = '';
        res.on('data', (chunk) => {
          data += chunk;
          if (data.length > MAX_RELEASES_BYTES) {
            req.destroy();
            done({ error: 'the registry answer is too large' });
          }
        });
        res.on('error', (error) => done({ error: error.code || error.message }));
        res.on('end', () => {
          let doc;
          try {
            doc = JSON.parse(data);
          } catch {
            done({ error: 'the registry answer is not JSON' });
            return;
          }
          const versions = doc && typeof doc.versions === 'object' && !Array.isArray(doc.versions) ? doc.versions : null;
          if (!versions) {
            done({ error: 'the registry answer lists no versions' });
            return;
          }
          done({
            versions: Object.entries(versions).map(([version, meta]) => ({
              version,
              deprecated: typeof meta?.deprecated === 'string' && meta.deprecated !== '' ? meta.deprecated : null,
            })),
          });
        });
      });
    } catch (error) {
      done({ error: error.code || error.message });
      return;
    }
    req.on('error', (error) => done({ error: error.code || error.message }));
    req.on('timeout', () => {
      req.destroy();
      done({ error: `no answer within ${timeoutMs / 1000} seconds` });
    });
  });
}

/** The first x.y or x.y.z in `text`, as written there, or null. */
function findVersion(text) {
  const match = VERSION_IN_TEXT.exec(String(text ?? ''));
  return match ? match[0] : null;
}

/**
 * True when `latest` is newer than `current`. Each is read as the first x.y
 * or x.y.z it holds, a missing part as 0, so `0.45` and `ast-grep 0.42.2`
 * both compare with `0.45.3`; a string with neither is never newer.
 */
function compareVersions(current, latest) {
  const parse = (text) => {
    const match = VERSION_IN_TEXT.exec(String(text ?? ''));
    return match ? match.slice(1, 4).map((part) => Number(part ?? 0)) : null;
  };
  const [from, to] = [parse(current), parse(latest)];
  if (!from || !to) return false;
  const index = from.findIndex((part, position) => part !== to[position]);
  return index !== -1 && to[index] > from[index];
}

/**
 * The subcommand the update notice names for the project in `root`: update in
 * a BMAD v6 project, which update keeps on Skill Forge 12 whatever is
 * installed; pin when Skill Forge is installed there pinned to a tag, which
 * only adding it again moves, or only in the home folder, whose install pin
 * moves with -g; else update, whose steps fit every other project.
 */
async function noticeSubcommand(root) {
  try {
    const { records, v6Only } = await readProjectState(root);
    if (v6Only || records.length === 0) return 'update';
    // Records in the project come first, and its lock describes no install in the home folder.
    return records[0].scope === 'global' || (await readLockPin(root))?.tag ? 'pin' : 'update';
  } catch {
    return 'update';
  }
}

/**
 * Start an async version check. Call the returned function after your
 * command finishes to print the update notice (if any).
 */
function startVersionCheck(currentVersion) {
  const checkPromise = fetchLatestVersion().then(async (latestVersion) => {
    if (!latestVersion || !compareVersions(currentVersion, latestVersion)) {
      return null;
    }
    return (
      '\n' +
      chalk.hex('#F59E0B')(`  Update available: ${chalk.dim(currentVersion)} → ${chalk.hex('#FBBF24').bold(latestVersion)}`) +
      '\n' +
      chalk.dim(`  Run: npx bmad-module-skill-forge@latest ${await noticeSubcommand(process.cwd())}`) +
      '\n'
    );
  });

  return async function printIfReady() {
    try {
      const notice = await checkPromise;
      if (notice) {
        process.stderr.write(notice);
      }
    } catch {
      // Never block or fail the CLI for a version check
    }
  };
}

module.exports = { startVersionCheck, compareVersions, fetchReleases, findVersion, RELEASES_URL, TIMEOUT_MS };
