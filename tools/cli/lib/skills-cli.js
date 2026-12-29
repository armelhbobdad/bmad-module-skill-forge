/**
 * SKF Skills CLI - The skills CLI version every command of this helper names,
 * the Node version it needs, whether it would take this run for an agent's,
 * which platforms it installs into .agents/skills, and which a person picks in
 * its list of agents. No other file spells the version: a command is built
 * with skillsCli(), and test/test-cli-pin.js fails on one that is not.
 * test/test-skf-user-docs.py reads SKILLS_CLI from this file and holds the
 * docs and the skills to it.
 */

const fs = require('node:fs');

/**
 * The package spec npx runs: a patch range, so later 1.12 fixes reach a user
 * without a Skill Forge release, and a new minor waits for one. Before you
 * change it, read the new version's review, agent detection, agent table and
 * prompts, and test an install in a terminal (the comments that name 1.12.2
 * say what depends on them).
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

/** The folder skills 1.12.2 installs every agent it treats as universal into, in the project or, with -g, the home folder. */
const UNIVERSAL_FOLDER = '.agents/skills';

/**
 * The platforms of platform-codes.yaml that a Skill Forge in .agents/skills
 * serves: those whose skillsDir is that folder in the agent table of skills
 * 1.12.2 (AGENT_SPECS in dist/_chunks/discovery.mjs of the npm package, the
 * "Project Path" column of its docs/agents.md), but for Kiro (KIRO). Four
 * have another id there: augment (auggie here), gemini-cli (gemini),
 * qwen-code (qwen) and rovodev (rovo-dev). Of the other platforms,
 * claude-code, codebuddy and trae have a folder of their own there, and iflow
 * is not in the table.
 *
 * The list holds for skills 1.12.2, the version the range of SKILLS_CLI was
 * tested with. A later 1.12 patch the range takes can move an agent to
 * another folder: nothing checks its table, so read it before you count on
 * the list for that version.
 */
const UNIVERSAL_PLATFORMS = new Set([
  'antigravity',
  'auggie',
  'cline',
  'codex',
  'crush',
  'cursor',
  'gemini',
  'github-copilot',
  'junie',
  'kilo',
  'ona',
  'opencode',
  'pi',
  'qoder',
  'qwen',
  'roo',
  'rovo-dev',
  'windsurf',
]);

/**
 * The two of them that -g installs into a folder of their own, so the home
 * folder's .agents/skills does not serve them: ~/.gemini/config/skills and
 * ~/.ona/skills (globalReadsCanonical is false in the same table, the "Global
 * Path" column of docs/agents.md).
 */
const OWN_HOME_FOLDER = new Set(['antigravity', 'ona']);

/**
 * Kiro, kiro-cli ("Kiro CLI") in the same table: skills 1.12.2 installs it
 * into .agents/skills and nowhere else, but a Skill Forge there may not reach
 * it. The note under the table of docs/agents.md has its default agent load
 * .kiro/skills, and Kiro's own docs (https://kiro.dev/docs/skills/, as of
 * 2026-12-22) name .agents/skills for Kiro CLI 3.7.1 or later only, not for
 * its IDE. The platform here is any Kiro, so .agents/skills does not count as
 * serving it: a warning too many is safer than one too few.
 */
const KIRO = 'kiro';

/** The platforms that are not in the agent table of skills 1.12.2, which can add no skill for them. */
const NOT_IN_TABLE = new Set(['iflow']);

/**
 * What a person does for the platform `code` when skills 1.12.2 lists the
 * agents to install for in a project: `pick` it, or nothing. Nothing when it
 * is `included`, as the CLI adds every agent whose folder is .agents/skills
 * itself (the Universal section of its list shows some of them as locked and
 * the others as a count alone), and nothing when it is `unknown`, as the CLI
 * has no such agent.
 *
 * That is the list for two or more agents detected on the machine. With one,
 * the CLI shows no list: it installs for that agent and the `included` ones,
 * so no other agent can be picked. With none, it lists every agent to pick,
 * the `included` ones too, and adds none of them itself.
 */
function agentChoice(code) {
  if (NOT_IN_TABLE.has(code)) return 'unknown';
  return code === KIRO || UNIVERSAL_PLATFORMS.has(code) ? 'included' : 'pick';
}

/** Whether a Skill Forge that skills 1.12.2 put into .agents/skills of `scope`, `project` or `global`, serves the platform `code`. */
function usesUniversalFolder(code, scope) {
  return UNIVERSAL_PLATFORMS.has(code) && !(scope === 'global' && OWN_HOME_FOLDER.has(code));
}

module.exports = { KIRO, SKILLS_CLI, SKILLS_CLI_NODE, UNIVERSAL_FOLDER, agentChoice, runByAgent, skillsCli, usesUniversalFolder };
