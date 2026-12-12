/**
 * SKF Python - Runs Python 3.11 or later for migrate: to parse the config
 * layers with tomllib, and to read the effective config back through BMAD
 * v7's own resolver (_bmad/scripts/resolve_config.py), which needs 3.11 too.
 *
 * The interpreter is the first of python3, python and (on Windows) py -3
 * that is 3.11 or later, else uv's. Inline code runs isolated (-I), so no
 * file in the project or the current folder is imported; the resolver runs
 * with -E -s, its own folder first on sys.path as it needs.
 */

const { spawnSync } = require('node:child_process');
const path = require('node:path');

const CHECK = 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 3)';
const TIMEOUT_MS = 60_000;
const MAX_BUFFER = 16 * 1024 * 1024;

const READ_TOML = `
import json, sys, tomllib
out = {}
for name in sys.argv[1:]:
    try:
        with open(name, "rb") as handle:
            out[name] = {"data": tomllib.load(handle)}
    except FileNotFoundError:
        out[name] = {"missing": True}
    except Exception as error:
        out[name] = {"error": str(error)}
sys.stdout.write(json.dumps(out, default=str))
`;

/** The interpreters tried, in order: [command, ...leading arguments]. */
function candidates() {
  const list = [['python3'], ['python']];
  if (process.platform === 'win32') list.push(['py', '-3']);
  list.push(['uv', 'run', '--no-project', '--quiet', '--python', '>=3.11', 'python']);
  return list;
}

function run(python, args, { env = process.env, cwd } = {}) {
  const [command, ...lead] = python;
  return spawnSync(command, [...lead, ...args], {
    env,
    cwd,
    encoding: 'utf8',
    timeout: TIMEOUT_MS,
    maxBuffer: MAX_BUFFER,
    windowsHide: true,
    // No shell: the inline code and `>=3.11` reach Python as written. A .cmd
    // or .bat shim on Windows does not start this way, and the next candidate is tried.
  });
}

/**
 * The first interpreter that is Python 3.11 or later, as [command, ...args],
 * or null when there is none.
 */
function findPython({ env = process.env } = {}) {
  for (const python of candidates()) {
    const result = run(python, ['-I', '-c', CHECK], { env });
    if (!result.error && result.status === 0) return python;
  }
  return null;
}

/** "python3", or "uv run ... python": the interpreter as the user would type it. */
function describe(python) {
  return python.join(' ');
}

/**
 * Parse each TOML file with tomllib. Returns { [file]: { data } | { missing: true } | { error } },
 * or throws when Python itself fails.
 */
function readTomlFiles(python, files, { env } = {}) {
  const result = run(python, ['-I', '-c', READ_TOML, ...files], { env });
  if (result.error) throw result.error;
  if (result.status !== 0) throw new Error(`Python could not read the config files: ${(result.stderr || '').trim()}`);
  return JSON.parse(result.stdout);
}

/**
 * Run `<projectDir>/_bmad/scripts/resolve_config.py --project-root <projectDir>`
 * with a --key per key. Returns { ok: true, data } with the resolver's JSON, or
 * { ok: false, error } with what it printed.
 */
function resolveConfig(python, projectDir, keys, { env } = {}) {
  const script = path.join(projectDir, '_bmad', 'scripts', 'resolve_config.py');
  const args = ['-E', '-s', script, '--project-root', projectDir];
  for (const key of keys) args.push('--key', key);
  const result = run(python, args, { env, cwd: projectDir });
  if (result.error) return { ok: false, error: result.error.message };
  if (result.status !== 0) return { ok: false, error: (result.stderr || result.stdout || `exit ${result.status}`).trim() };
  try {
    return { ok: true, data: JSON.parse(result.stdout) };
  } catch (error) {
    return { ok: false, error: `resolve_config.py printed no JSON: ${error.message}` };
  }
}

/**
 * Run `<projectDir>/_bmad/skf/scripts/skf-preflight.py --config-only`, the
 * config check every SKF 13 workflow starts with. Returns { ok, status, code,
 * error }: ok only for its "ok" status.
 */
function preflightConfig(python, projectDir, { env } = {}) {
  const script = path.join(projectDir, '_bmad', 'skf', 'scripts', 'skf-preflight.py');
  const result = run(python, ['-E', '-s', script, '--project-root', projectDir, '--config-only'], { env, cwd: projectDir });
  if (result.error) return { ok: false, status: 'not-run', code: null, error: result.error.message };
  let data;
  try {
    data = JSON.parse(result.stdout);
  } catch {
    data = null;
  }
  if (!data || typeof data !== 'object') {
    const said = (result.stderr || result.stdout || `exit ${result.status}`).trim().split('\n')[0];
    return { ok: false, status: 'not-run', code: null, error: `skf-preflight.py printed no JSON object: ${said}` };
  }
  return { ok: data.status === 'ok', status: String(data.status), code: data.code ?? null, error: data.error ?? null };
}

module.exports = { describe, findPython, preflightConfig, readTomlFiles, resolveConfig };
