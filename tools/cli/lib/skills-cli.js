/**
 * SKF Skills CLI - The skills CLI version every command of this helper names,
 * the Node version it needs, and whether it would take this run for an
 * agent's. No other file spells the version: a command is built with
 * skillsCli(), and test/test-cli-pin.js fails on one that is not.
 * test/test-skf-user-docs.py reads SKILLS_CLI from this file and holds the
 * docs and the skills to it.
 */

const fs = require('node:fs');

/**
 * The package spec npx runs: a patch range, so later 1.12 fixes reach a user
 * without a Skill Forge release, and a new minor waits for one. Before you
 * change it, read the new version's review, agent detection and prompts, and
 * test an install in a terminal (the comments that name 1.12.2 say what
 * depends on them).
 */
const SKILLS_CLI = 'skills@~1.12.2';

/** The oldest Node that skills 1.12.2 runs on (its package.json's engines). */
const SKILLS_CLI_NODE = '22.20.0';

/** The command that runs the skills CLI with `args`. */
function skillsCli(args) {
  return `npx ${SKILLS_CLI} ${args}`;
}

/** The variables a coding agent sets that skills 1.12.2 takes as one, any value but the empty one counting. */
const AGENT_VARIABLES = [
  'GEMINI_CLI',
  'CODEX_SANDBOX',
  'CODEX_CI',
  'CODEX_THREAD_ID',
  'ANTIGRAVITY_AGENT',
  'AUGMENT_AGENT',
  'OPENCODE_CLIENT',
  'CLAUDECODE',
  'CLAUDE_CODE',
  'REPL_ID',
  'COPILOT_MODEL',
  'COPILOT_ALLOW_ALL',
  'COPILOT_GITHUB_TOKEN',
];
/** The folder of a Devin machine. */
const DEVIN = '/opt/.devin';

/**
 * Whether the skills CLI, run from here, takes the run for an agent's: it
 * then asks nothing, so nobody answers its security review. The same signals
 * in the same order as skills 1.12.2 (@vercel/detect-agent, then its own
 * check of Cursor). Cursor counts only with CURSOR_AGENT or
 * CURSOR_EXTENSION_HOST_ROLE=agent-exec: with CURSOR_TRACE_ID alone, which a
 * person's own terminal in Cursor can have, skills 1.12.2 stops looking and
 * takes the run for a person's.
 */
function runByAgent(env = process.env, exists = fs.existsSync) {
  const cursorAgent = Boolean(env.CURSOR_AGENT?.trim()) || env.CURSOR_EXTENSION_HOST_ROLE === 'agent-exec';
  const named = env.AI_AGENT?.trim();
  if (named) return named === 'cursor' || named === 'cursor-cli' ? cursorAgent : true;
  if (cursorAgent || env.CURSOR_TRACE_ID || env.CURSOR_AGENT) return cursorAgent;
  return env.OPENCODE === '1' || AGENT_VARIABLES.some((name) => Boolean(env[name])) || exists(DEVIN);
}

module.exports = { SKILLS_CLI, SKILLS_CLI_NODE, runByAgent, skillsCli };
