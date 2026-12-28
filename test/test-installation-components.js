/**
 * Installation Component Tests - SKF Module
 *
 * Tests SKF module installation components in isolation:
 * - The module record (skills/bmod-skf) and its roster
 * - BMAD v6's stop: skills/module.yaml, which BMAD v6's installer cannot parse
 * - The agent skill skf-forger and its customize.toml [agent] block
 * - Path references validation
 * - Workflow existence verification
 * - The SKF 13 module defaults the CLI carries (tools/cli/lib/v13-defaults.js)
 *
 * These are deterministic unit tests that don't require full installation.
 * Usage: node test/test-installation-components.js
 */

const os = require('node:os');
const path = require('node:path');
const fs = require('node:fs/promises');
const { stripVTControlCharacters } = require('node:util');
const yaml = require('js-yaml');
// The YAML parser BMAD v6's installer uses (bmad-method 6.x depends on yaml ^2.7.0).
const YAML = require('yaml');
const { compareReleases, stayOn12Lines } = require('../tools/cli/lib/steps');

async function pathExists(filePath) {
  try {
    await fs.access(filePath);
    return true;
  } catch {
    return false;
  }
}

/**
 * The string keys of one [table] in a TOML file: enough for the flat
 * `key = "basic string"` metadata a customize.toml [agent] block holds.
 */
function readTomlTable(text, table) {
  const values = {};
  let inTable = false;
  for (const line of text.split(/\r?\n/)) {
    const header = /^\s*\[([^\]]+)\]\s*(?:#.*)?$/.exec(line);
    if (header) {
      inTable = header[1].trim() === table;
      continue;
    }
    const pair = inTable ? /^\s*([\w-]+)\s*=\s*("(?:[^"\\]|\\.)*")\s*(?:#.*)?$/.exec(line) : null;
    if (pair) values[pair[1]] = JSON.parse(pair[2]);
  }
  return values;
}

// The two lines BMAD v6 prints when it stops on skills/module.yaml: yaml 2.x shows the line of the repeated key
// and the one before it, cutting the first past 80 characters and the second past 79 (it counts its newline).
// They name the helper's update, which prints the BMAD v6 pin with the project's --modules and --tools filled
// in: the pin with neither list removes any other custom module, and adds bmm to a project without it.
const V6_STOP_LINES = [
  '# SKF 13 needs BMAD v7. For the BMAD v6 command that keeps SKF 12, run:',
  'code: npx bmad-module-skill-forge@13 update (in the project folder)',
];

// skf-forger's [agent] block: the metadata the roster copies.
const AGENT_KEYS = ['code', 'name', 'title', 'icon', 'description'];

// ANSI colors
const colors = {
  reset: '\u001B[0m',
  green: '\u001B[32m',
  red: '\u001B[31m',
  yellow: '\u001B[33m',
  cyan: '\u001B[36m',
  dim: '\u001B[2m',
};

let passed = 0;
let failed = 0;

/**
 * Test helper: Assert condition
 */
function assert(condition, testName, errorMessage = '') {
  if (condition) {
    console.log(`${colors.green}✓${colors.reset} ${testName}`);
    passed++;
  } else {
    console.log(`${colors.red}✗${colors.reset} ${testName}`);
    if (errorMessage) {
      console.log(`  ${colors.dim}${errorMessage}${colors.reset}`);
    }
    failed++;
  }
}

/**
 * Test Suite
 */
async function runTests() {
  console.log(`${colors.cyan}========================================`);
  console.log('SKF Installation Component Tests');
  console.log(`========================================${colors.reset}\n`);

  const projectRoot = path.join(__dirname, '..');
  // The SKF 13 layout: the member skills in skills/, beside the record bmod-skf/, whose scripts/ folder is what
  // `bmad setup skf` installs to _bmad/skf/scripts/, the module root.
  const skillsDir = path.join(projectRoot, 'skills');
  const moduleRoot = path.join(skillsDir, 'bmod-skf', 'scripts');

  // ============================================================
  // Test 1: Module Record (skills/bmod-skf)
  // ============================================================
  // The record `bmad setup skf` reads: its bmod.toml names every member, each
  // member's bmod.toml names the record, and roster.toml offers Ferris with the
  // values of skf-forger's [agent] block. The old-format module-help.csv is
  // gone, and skills/module.yaml is only BMAD v6's stop (Test Suite 1b).
  console.log(`${colors.yellow}Test Suite 1: Module Record${colors.reset}\n`);

  try {
    const { parseToml } = require('../tools/layout.js');
    const recordDir = path.join(skillsDir, 'bmod-skf');
    const bmod = parseToml(await fs.readFile(path.join(recordDir, 'bmod.toml'), 'utf8')).bmod ?? {};

    assert(bmod.code === 'skf', 'bmod.toml [bmod] code is skf', JSON.stringify(bmod.code));
    assert(
      bmod.update_source === 'github:armelhbobdad/bmad-module-skill-forge/skills',
      'bmod.toml [bmod] update_source is the repository skills folder',
      JSON.stringify(bmod.update_source),
    );
    const memberFolders = (await fs.readdir(skillsDir, { withFileTypes: true }))
      .filter((entry) => entry.isDirectory() && entry.name.startsWith('skf-'))
      .map((entry) => entry.name)
      .sort();
    assert(
      JSON.stringify(bmod.skills) === JSON.stringify(memberFolders),
      `bmod.toml [bmod] skills lists every skf-* member folder, sorted (${memberFolders.length})`,
      JSON.stringify(bmod.skills),
    );
    const strays = [];
    for (const member of memberFolders) {
      const skill = parseToml(await fs.readFile(path.join(skillsDir, member, 'bmod.toml'), 'utf8')).skill ?? {};
      if (skill.bmod !== 'bmod-skf' || skill.source !== bmod.update_source) strays.push(member);
    }
    assert(strays.length === 0, "every member's bmod.toml names bmod-skf and the record's update_source", strays.join(', '));
    assert(!(await pathExists(path.join(skillsDir, 'module-help.csv'))), 'the old-format module-help.csv is gone');

    // The roster: one member, skf-forger, with the values of its [agent] block (description as persona).
    const roster = parseToml(await fs.readFile(path.join(recordDir, 'roster.toml'), 'utf8')).members ?? [];
    assert(
      roster.length === 1 && roster[0].code === 'skf-forger' && roster[0].skill === 'skf-forger',
      'roster.toml has one member, skf-forger',
      JSON.stringify(roster),
    );
    const agentBlock = readTomlTable(await fs.readFile(path.join(skillsDir, 'skf-forger', 'customize.toml'), 'utf8'), 'agent');
    const member = roster[0] ?? {};
    const copied = { code: member.code, name: member.name, title: member.title, icon: member.icon, description: member.persona };
    for (const key of AGENT_KEYS) {
      assert(
        typeof agentBlock[key] === 'string' && copied[key] === agentBlock[key],
        `roster.toml skf-forger ${key === 'description' ? 'persona' : key} matches skf-forger/customize.toml [agent] ${key}`,
        `roster.toml: ${JSON.stringify(copied[key])}, customize.toml: ${JSON.stringify(agentBlock[key])}`,
      );
    }
  } catch (error) {
    assert(false, 'the module record loads and validates', error.message);
  }

  console.log('');

  // ============================================================
  // Test 1b: BMAD v6's stop (skills/module.yaml)
  // ============================================================
  // BMAD v6's installer reads .claude-plugin/marketplace.json, and for a plugin
  // with no module-help.csv beside its skills it takes the plugin name as the
  // module code and reads module.yaml from the folder of the first skill listed.
  // Named skf, the plugin resolves to the code a Skill Forge 12 install has, so
  // BMAD v6's Quick Update reads that file too, not only a run that adds the
  // source. Its parse error stops BMAD v6 before it changes the project, and
  // the two lines it prints name the helper command that prints the BMAD v6
  // command for the project.
  console.log(`${colors.yellow}Test Suite 1b: BMAD v6's stop${colors.reset}\n`);

  try {
    const marketplace = JSON.parse(await fs.readFile(path.join(projectRoot, '.claude-plugin', 'marketplace.json'), 'utf8'));
    const plugin = marketplace.plugins?.[0] ?? {};
    assert(plugin.name === 'skf', 'marketplace.json plugins[0].name is skf, the module code', JSON.stringify(plugin.name));
    const first = String(plugin.skills?.[0] ?? '').replace(/^\.\//, '');
    assert(
      path.posix.dirname(first) === 'skills' && (await pathExists(path.join(projectRoot, first, 'SKILL.md'))),
      "marketplace.json plugins[0].skills' first entry is a skill folder directly under skills/",
      JSON.stringify(plugin.skills?.[0]),
    );
    assert(
      /^Needs BMAD v7 \(on BMAD v6, add the source at @v12\.0\.1\)\. /.test(plugin.description ?? ''),
      'marketplace.json plugins[0].description starts by saying it needs BMAD v7, and the source BMAD v6 takes',
      JSON.stringify(plugin.description),
    );

    const stopPath = path.join(skillsDir, 'module.yaml');
    assert(await pathExists(stopPath), 'skills/module.yaml exists');
    assert(!(await pathExists(path.join(skillsDir, 'SKILL.md'))), 'skills/module.yaml sits in no skill folder (skills/ holds no SKILL.md)');
    const text = await fs.readFile(stopPath, 'utf8');
    let message = null;
    try {
      YAML.parse(text);
    } catch (error) {
      message = error.message;
    }
    assert(
      message !== null && message.startsWith('Map keys must be unique at line '),
      'skills/module.yaml fails to parse with "Map keys must be unique"',
      String(message),
    );
    const shown = (message ?? '').split('\n').slice(2, 4);
    assert(
      JSON.stringify(shown) === JSON.stringify(V6_STOP_LINES),
      'the parse error shows the two stop lines, whole',
      JSON.stringify(shown),
    );
    const lines = text.split('\n');
    assert(
      lines.at(-1) === '' && JSON.stringify(lines.slice(-3, -1)) === JSON.stringify(V6_STOP_LINES),
      'the stop lines end skills/module.yaml',
    );
    assert(
      V6_STOP_LINES[0].length <= 79 && V6_STOP_LINES[1].length <= 80 && !text.includes('\r'),
      'the stop lines fit what yaml prints whole: 79 characters for the first, 80 for the second, LF line ends',
    );
    const value = V6_STOP_LINES[1].replace(/^code: /, '');
    assert(
      !value.includes(': ') && !value.includes(' #') && YAML.parse(`code: ${value}\n`).code === value,
      'the last stop line is a plain value, so the repeated key is the only error',
      JSON.stringify(value),
    );
    assert(
      value.startsWith('npx bmad-module-skill-forge@13 update ') &&
        V6_STOP_LINES[0].startsWith('# SKF 13 needs BMAD v7. ') &&
        V6_STOP_LINES[0].includes('BMAD v6 command that keeps SKF 12'),
      "the stop lines say Skill Forge 13 needs BMAD v7 and name the helper's update for the BMAD v6 command",
    );
    // The helper prints that command with the lists filled in, never the short form with neither.
    const printed = stripVTControlCharacters(
      stayOn12Lines({
        command: 'update',
        v6Install: { modules: ['core', 'bmm', 'zzz', 'skf'], ides: ['claude-code'], customSkf: true },
      }).join('\n'),
    );
    assert(
      printed.includes(
        'npx bmad-method@6 install --custom-source https://github.com/armelhbobdad/bmad-module-skill-forge@v12.0.1 --modules bmm,zzz --tools claude-code -y',
      ),
      "the helper's update prints the BMAD v6 pin with the project's modules and IDEs",
      printed,
    );
  } catch (error) {
    assert(false, "BMAD v6's stop validates", error.message);
  }

  console.log('');

  // ============================================================
  // Test 2: SKF Agent Skill Structure
  // ============================================================
  console.log(`${colors.yellow}Test Suite 2: SKF Agent Structure${colors.reset}\n`);

  try {
    const agentSkillDir = path.join(skillsDir, 'skf-forger');
    const agentSkillMd = path.join(agentSkillDir, 'SKILL.md');

    assert(await pathExists(agentSkillMd), 'skf-forger/SKILL.md exists');
    assert(
      !(await pathExists(path.join(agentSkillDir, 'bmad-skill-manifest.yaml'))),
      'skf-forger ships no bmad-skill-manifest.yaml (roster.toml offers Ferris)',
    );

    // BMAD counts a skill as an agent only when its customize.toml has an
    // [agent] section at the start of a line; Test 1 holds roster.toml to it.
    const customizePath = path.join(agentSkillDir, 'customize.toml');
    assert(await pathExists(customizePath), 'skf-forger/customize.toml exists');
    const customize = (await pathExists(customizePath)) ? await fs.readFile(customizePath, 'utf8') : '';
    assert(/^\[agent\]/m.test(customize), 'skf-forger/customize.toml has an [agent] section');
    const agentBlock = readTomlTable(customize, 'agent');
    assert(agentBlock.code === 'skf-forger', 'customize.toml [agent] code is skf-forger', JSON.stringify(agentBlock.code));
    for (const key of AGENT_KEYS) {
      assert(typeof agentBlock[key] === 'string' && agentBlock[key].length > 0, `customize.toml [agent] has ${key}`);
    }
    assert(agentBlock.agent_type === 'stateless', 'customize.toml [agent] agent_type is stateless', JSON.stringify(agentBlock.agent_type));

    if (await pathExists(agentSkillMd)) {
      const content = await fs.readFile(agentSkillMd, 'utf8');
      assert(content.includes('## Capabilities'), 'Agent SKILL.md has Capabilities section');
      assert(content.includes('## On Activation'), 'Agent SKILL.md has On Activation section');
      assert(content.includes('skf-init-forge'), 'Agent capabilities reference skf-init-forge');
      assert(content.includes('skf-create-skill'), 'Agent capabilities reference skf-create-skill');
    }
  } catch (error) {
    assert(false, 'SKF agent structure validates', error.message);
  }

  console.log('');

  // ============================================================
  // Test 3: Knowledge Base Structure
  // ============================================================
  console.log(`${colors.yellow}Test Suite 3: Knowledge Base${colors.reset}\n`);

  try {
    const skfIndexPath = path.join(moduleRoot, 'knowledge', 'skf-knowledge-index.csv');

    if (await pathExists(skfIndexPath)) {
      const csvContent = await fs.readFile(skfIndexPath, 'utf8');
      const lines = csvContent.trim().split('\n');

      assert(lines.length >= 2, 'skf-knowledge-index.csv has header + at least 1 record', `Found ${lines.length} lines`);
      assert(lines[0].includes('id,name,description,tags,tier,fragment_file'), 'skf-knowledge-index.csv has correct header format');
    } else {
      assert(false, 'Knowledge index exists', 'skills/bmod-skf/scripts/knowledge/skf-knowledge-index.csv not found');
    }
  } catch (error) {
    assert(false, 'Knowledge base structure validates', error.message);
  }

  console.log('');

  // ============================================================
  // Test 4: Workflow Structure
  // ============================================================
  console.log(`${colors.yellow}Test Suite 4: Workflow Structure${colors.reset}\n`);

  const workflowNames = [
    'init-forge',
    'analyze-source',
    'brief-skill',
    'create-skill',
    'quick-skill',
    'create-stack-skill',
    'verify-stack',
    'refine-architecture',
    'update-skill',
    'audit-skill',
    'test-skill',
    'export-skill',
    'rename-skill',
    'drop-skill',
  ];

  for (const workflowName of workflowNames) {
    const skillMdPath = path.join(skillsDir, `skf-${workflowName}`, 'SKILL.md');

    if (await pathExists(skillMdPath)) {
      const content = await fs.readFile(skillMdPath, 'utf8');
      const hasName = content.includes(`name: skf-${workflowName}`);
      assert(hasName, `${workflowName}/SKILL.md has correct name field`);
      const hasOverview = content.includes('## Overview');
      assert(hasOverview, `${workflowName}/SKILL.md has Overview section`);
    } else {
      assert(false, `${workflowName}/SKILL.md exists`, `skills/skf-${workflowName}/SKILL.md not found`);
    }
  }

  console.log('');

  // ============================================================
  // Test 5: Step-File Chain and Resource File Validation
  // ============================================================
  console.log(`${colors.yellow}Test Suite 5: Step-File and Resource File Validation${colors.reset}\n`);

  const stepFileChains = {
    'init-forge': {
      steps: ['detect-and-tier.md', 'ccc-index.md', 'write-config.md', 'auto-index.md', 'report.md', 'health-check.md'],
    },
    'analyze-source': {
      steps: [
        'init.md',
        'continue.md',
        'scan-project.md',
        'identify-units.md',
        'map-and-detect.md',
        'recommend.md',
        'generate-briefs.md',
        'health-check.md',
      ],
      assets: ['skill-brief-schema.md'],
      references: [
        'unit-detection-heuristics.md',
        'scan-root.md',
        'map-unit-exports.md',
        'discover-additional-source.md',
        'step-auto-scope.md',
        'step-auto-scope-coexistence.md',
        'step-auto-scope-split.md',
        'step-auto-scope-corpora.md',
      ],
    },
    'brief-skill': {
      steps: [
        'preflight.md',
        'gather-intent.md',
        'analyze-target.md',
        'scope-definition.md',
        'confirm-brief.md',
        'write-brief.md',
        'health-check.md',
      ],
      assets: ['scope-templates.md'],
    },
    'create-skill': {
      steps: [
        'load-brief.md',
        'ccc-discover.md',
        'extract.md',
        'fetch-temporal.md',
        'fetch-docs.md',
        'component-extraction.md',
        'enrich.md',
        'compile.md',
        'validate.md',
        'generate-artifacts.md',
        'report.md',
        'health-check.md',
      ],
      references: [
        'remote-source-access.md',
        'tessl-review-collect.md',
        'assembly-component-library.md',
        'assembly-reference-app.md',
        'assembly-whole-language.md',
        'invocation-contract.md',
      ],
    },
    'quick-skill': {
      steps: [
        'resolve-target.md',
        'ecosystem-check.md',
        'quick-extract.md',
        'compile.md',
        'write-and-validate.md',
        'finalize.md',
        'health-check.md',
      ],
      assets: ['skill-template.md'],
      references: ['invocation-contract.md'],
    },
    'create-stack-skill': {
      steps: [
        'init.md',
        'detect-manifests.md',
        'compose-skills.md',
        'compose-scope.md',
        'rank-and-confirm.md',
        'parallel-extract.md',
        'compose-extract.md',
        'compose-pairs.md',
        'detect-integrations.md',
        'compile-stack.md',
        'generate-output.md',
        'validate.md',
        'report.md',
        'health-check.md',
      ],
      assets: ['stack-skill-template.md'],
      references: ['integration-patterns.md', 'manifest-patterns.md'],
    },
    'update-skill': {
      steps: [
        'init.md',
        'load-baseline.md',
        'reconcile-scope.md',
        'detect-changes.md',
        'gap-driven.md',
        'gap-spot-check.md',
        're-extract.md',
        'merge.md',
        'merge-write.md',
        'write.md',
        'verify-publish.md',
        'report.md',
        'health-check.md',
      ],
      references: ['write-metadata.md', 'body-split.md'],
    },
    'audit-skill': {
      steps: ['init.md', 're-index.md', 'structural-diff.md', 'semantic-diff.md', 'severity-classify.md', 'report.md', 'health-check.md'],
      assets: ['drift-report-template.md'],
      references: ['severity-rules.md'],
    },
    'test-skill': {
      steps: [
        'init.md',
        'detect-mode.md',
        'coverage-check.md',
        'coherence-check.md',
        'external-validators.md',
        'score.md',
        'report.md',
        'health-check.md',
      ],
      assets: ['output-section-formats.md'],
      references: ['inventory-contract.md', 'scoring-rules.md', 'signature-comparison-rules.md', 'signature-judge.md'],
    },
    'verify-stack': {
      steps: ['init.md', 'coverage.md', 'integrations.md', 'requirements.md', 'synthesize.md', 'report.md', 'health-check.md'],
      assets: ['feasibility-report-template.md'],
      references: ['integration-verification-rules.md'],
    },
    'refine-architecture': {
      steps: ['init.md', 'gap-analysis.md', 'issue-detection.md', 'improvements.md', 'compile.md', 'report.md', 'health-check.md'],
      references: ['refinement-rules.md'],
    },
    'export-skill': {
      steps: ['load-skill.md', 'generate-snippet.md', 'update-context.md', 'token-report.md', 'summary.md', 'health-check.md'],
      assets: ['snippet-format.md'],
    },
    'rename-skill': {
      steps: ['select.md', 'execute.md', 'report.md', 'health-check.md'],
    },
    'drop-skill': {
      steps: ['select.md', 'execute.md', 'report.md', 'health-check.md'],
    },
  };

  for (const [workflow, files] of Object.entries(stepFileChains)) {
    for (const step of files.steps) {
      const stepPath = path.join(skillsDir, `skf-${workflow}`, 'references', step);
      const exists = await pathExists(stepPath);
      assert(exists, `${workflow}/references/${step} exists`, `Missing step file: ${stepPath}`);
    }
    for (const refFile of files.references || []) {
      const refPath = path.join(skillsDir, `skf-${workflow}`, 'references', refFile);
      const exists = await pathExists(refPath);
      assert(exists, `${workflow}/references/${refFile} exists`, `Missing reference file: ${refPath}`);
    }
    for (const assetFile of files.assets || []) {
      const assetPath = path.join(skillsDir, `skf-${workflow}`, 'assets', assetFile);
      const exists = await pathExists(assetPath);
      assert(exists, `${workflow}/assets/${assetFile} exists`, `Missing asset file: ${assetPath}`);
    }
  }

  // The files several skills read: one copy in shared/references/, none left in a skill's folder.
  const sharedReferences = [
    'compile-assembly-rules.md',
    'compose-mode-rules.md',
    'entry-points-by-hand.md',
    'extraction-patterns-by-hand.md',
    'extraction-patterns-tracing.md',
    'extraction-patterns.md',
    'managed-section-format.md',
    'on-complete-disclosure.md',
    'relabel-rule.md',
    'skill-brief-schema.md',
    'skill-sections.md',
    'snippet-content-rules.md',
    'source-access-protocol.md',
    'source-resolution-protocols.md',
    'tier-degradation-rules.md',
    'tier-rules.md',
  ];
  for (const refFile of sharedReferences) {
    const refPath = path.join(moduleRoot, 'shared', 'references', refFile);
    assert(await pathExists(refPath), `shared/references/${refFile} exists`, `Missing shared reference: ${refPath}`);
  }

  console.log('');

  // ============================================================
  // Test 6: SKF 13 Module Defaults (tools/cli/lib/v13-defaults.js)
  // ============================================================
  // The npm package ships the CLI alone, so migrate and status carry their own
  // copy of what skills/bmod-skf/bmod.toml declares. Hold it to the design's
  // values (A2), with the two keys the workflows also read from [modules.skf]:
  // ides and snippet_skill_root_override.
  console.log(`${colors.yellow}Test Suite 6: SKF 13 Module Defaults${colors.reset}\n`);

  try {
    const defaults = require('../tools/cli/lib/v13-defaults.js');
    const same = (actual, expected) => JSON.stringify(actual) === JSON.stringify(expected);
    const questions = { skills_output_folder: '{project-root}/skills', forge_data_folder: '{project-root}/forge-data' };
    const configDefaults = {
      sidecar_path: '{project-root}/_bmad/_memory/forger-sidecar',
      health_check_repo: 'armelhbobdad/bmad-module-skill-forge',
      health_check_autosubmit: false,
      ides: ['claude-code'],
      snippet_skill_root_override: '',
    };
    assert(
      same(defaults.CONFIG_QUESTIONS, questions),
      'the config questions and their defaults are the design A2 values',
      JSON.stringify(defaults.CONFIG_QUESTIONS),
    );
    assert(
      same(defaults.CONFIG_DEFAULTS, configDefaults),
      'the config defaults are the design A2 values, with ides ["claude-code"] and an empty snippet_skill_root_override',
      JSON.stringify(defaults.CONFIG_DEFAULTS),
    );
    assert(
      same(defaults.MODULE_DEFAULTS, { ...questions, ...configDefaults }),
      'MODULE_DEFAULTS holds every key, questions first',
      JSON.stringify(defaults.MODULE_DEFAULTS),
    );
    assert(
      same(defaults.REQUIRED_BMAD, { skill: 'bmad', version: '7.2.1', source: 'github:bmad-code-org/BMAD-METHOD/skills/core-tools' }),
      'SKF 13 requires the bmad skill 7.2.1 from the BMAD core tools',
      JSON.stringify(defaults.REQUIRED_BMAD),
    );
    // What a new project gets, apart from what SKF accepts: moving it must not take the minimum above with it.
    assert(
      /^\d+\.\d+\.\d+$/.test(defaults.CORE_TOOLS_RELEASE) &&
        [0, 1].includes(compareReleases(defaults.CORE_TOOLS_RELEASE, defaults.REQUIRED_BMAD.version)),
      'the install steps add a core-tools release (CORE_TOOLS_RELEASE) that is no older than the bmad minimum',
      defaults.CORE_TOOLS_RELEASE,
    );
    assert(
      defaults.UPDATE_SOURCE === 'github:armelhbobdad/bmad-module-skill-forge/skills' &&
        defaults.REPOSITORY === 'armelhbobdad/bmad-module-skill-forge' &&
        defaults.MODULE_CODE === 'skf' &&
        defaults.RECORD_FOLDER === 'bmod-skf',
      'the update source, repository, module code and record folder',
    );
    assert(
      same(defaults.FOLDER_KEYS, ['skills_output_folder', 'forge_data_folder', 'sidecar_path']) && same(defaults.LIST_KEYS, ['ides']),
      'the folder keys are the three paths, and ides is the one list',
    );
    assert(
      [
        defaults.CONFIG_QUESTIONS,
        defaults.CONFIG_DEFAULTS,
        defaults.CONFIG_DEFAULTS.ides,
        defaults.MODULE_DEFAULTS,
        defaults.REQUIRED_BMAD,
      ].every((value) => Object.isFrozen(value)),
      'the defaults cannot be changed at run time',
    );
  } catch (error) {
    assert(false, 'SKF 13 module defaults validate', error.message);
  }

  console.log('');

  // ============================================================
  // Test 7: Paths Resolve in the Installed Layout
  // ============================================================
  // An SKF 13 project has the record's scripts/ at _bmad/skf/scripts/ (the
  // module root `bmad setup skf` installs) and the skills in an agent skills
  // folder (the skills CLI's copy), and no skills/ tree of SKF's. Copy both
  // into a temp project that way, then resolve what the step files point at
  // against that layout rather than against the checkout.
  console.log(`${colors.yellow}Test Suite 7: Paths Resolve in the Installed Layout${colors.reset}\n`);

  try {
    const MODULE_ROOT = '{project-root}/_bmad/skf/scripts/';
    const PROJECT_ROOT_PATH = /\{project-root\}\/[^\s'"<>})\]`]+/g;
    const RUNTIME_PART = /[{*]/;
    const HELPER_KEY = /^[A-Za-z][A-Za-z0-9]*Helper$/;

    const walkFiles = async (dir) => {
      const out = [];
      for (const entry of await fs.readdir(dir, { withFileTypes: true })) {
        const full = path.join(dir, entry.name);
        if (entry.isDirectory()) out.push(...(await walkFiles(full)));
        else if (entry.isFile()) out.push(full);
      }
      return out;
    };
    // Every string leaf of a frontmatter value
    const stringLeaves = (value) => {
      if (typeof value === 'string') return [value];
      if (Array.isArray(value)) return value.flatMap((item) => stringLeaves(item));
      if (value && typeof value === 'object') return Object.values(value).flatMap((item) => stringLeaves(item));
      return [];
    };

    const tmpProject = await fs.mkdtemp(path.join(os.tmpdir(), 'skf-install-layout-'));
    try {
      const installedRoot = path.join(tmpProject, '_bmad', 'skf', 'scripts');
      const agentSkills = path.join(tmpProject, '.claude', 'skills');
      await require('fs-extra').copy(moduleRoot, installedRoot);
      for (const entry of await fs.readdir(skillsDir, { withFileTypes: true })) {
        if (entry.isDirectory() && (entry.name.startsWith('skf-') || entry.name === 'bmod-skf')) {
          await require('fs-extra').copy(path.join(skillsDir, entry.name), path.join(agentSkills, entry.name));
        }
      }
      const inProject = (ref) => path.join(tmpProject, ...ref.slice('{project-root}/'.length).split('/'));
      const relTo = (file) => path.relative(tmpProject, file).split(path.sep).join('/');
      const files = await walkFiles(agentSkills);

      assert(!(await pathExists(path.join(tmpProject, 'skills'))), 'installed project has no skills/ tree of SKF');

      // The health check's helper runs from the module root and finds each workflow it fingerprints in the
      // project's agent skills folders, never through {project-root}.
      const seenHelper = path.join(installedRoot, 'skf-health-check-seen.py');
      assert(await pathExists(seenHelper), 'the health-check helper is at _bmad/skf/scripts/ when installed');
      const workflowsTuple = (await fs.readFile(seenHelper, 'utf8')).match(/^WORKFLOWS = \(([\s\S]*?)\n\)/m);
      const workflows = workflowsTuple ? [...workflowsTuple[1].matchAll(/"(skf-[a-z-]+)"/g)].map((m) => m[1]) : [];
      const missingReferences = [];
      for (const workflow of workflows) {
        if (!(await pathExists(path.join(agentSkills, workflow, 'references')))) missingReferences.push(workflow);
      }
      assert(
        workflows.length === 15 && missingReferences.length === 0,
        `every workflow the health-check helper names has .claude/skills/<workflow>/references/ (${workflows.length})`,
        missingReferences.join(', '),
      );

      const helperFailures = [];
      const valueFailures = [];
      const probeOrders = [];
      let helperCount = 0;
      for (const file of files.filter((f) => f.endsWith('.md'))) {
        const rel = relTo(file);
        const match = (await fs.readFile(file, 'utf8')).match(/^---\r?\n([\s\S]*?)\r?\n---\r?\n/);
        if (!match) continue;
        let fm;
        try {
          fm = yaml.load(match[1]);
        } catch (error) {
          valueFailures.push(`${rel}: frontmatter does not parse: ${error.message.split('\n')[0]}`);
          continue;
        }
        if (!fm || typeof fm !== 'object') continue;

        for (const [key, value] of Object.entries(fm)) {
          if (key.endsWith('ProbeOrder')) probeOrders.push(`${rel} ${key}`);
          if (HELPER_KEY.test(key)) {
            helperCount++;
            if (typeof value !== 'string' || value === '') {
              helperFailures.push(`${rel} ${key}: not one path: ${JSON.stringify(value)}`);
            } else if (value.startsWith('{project-root}/')) {
              if (!value.startsWith(MODULE_ROOT)) helperFailures.push(`${rel} ${key}: not under ${MODULE_ROOT}: ${value}`);
              else if (!(await pathExists(inProject(value)))) helperFailures.push(`${rel} ${key}: missing when installed: ${value}`);
            } else {
              // A skill's own script, relative to its skill root.
              const skillRoot = path.join(agentSkills, rel.split('/')[2]);
              if (!(await pathExists(path.join(skillRoot, ...value.split('/'))))) {
                helperFailures.push(`${rel} ${key}: missing in its skill: ${value}`);
              }
            }
            continue;
          }
          for (const leaf of stringLeaves(value)) {
            for (const [ref] of leaf.matchAll(PROJECT_ROOT_PATH)) {
              const clean = ref.replace(/[.,;:]+$/, '');
              if (RUNTIME_PART.test(clean.slice('{project-root}/'.length))) continue;
              if (!(await pathExists(inProject(clean)))) valueFailures.push(`${rel} ${key}: ${clean}`);
            }
          }
        }
      }

      assert(probeOrders.length === 0, 'no *ProbeOrder list is left: each helper is one <stem>Helper path', probeOrders.join('\n  '));
      assert(helperCount > 0, `found *Helper paths to check (${helperCount})`);
      assert(
        helperFailures.length === 0,
        'every *Helper is one module-root or skill path and resolves when installed',
        helperFailures.join('\n  '),
      );
      assert(
        valueFailures.length === 0,
        'every other {project-root}/ frontmatter path resolves when installed',
        valueFailures.join('\n  '),
      );
    } finally {
      await fs.rm(tmpProject, { recursive: true, force: true });
    }
  } catch (error) {
    assert(false, 'installed-layout path resolution runs', error.message);
  }

  console.log('');

  // ============================================================
  // Summary
  // ============================================================
  console.log(`${colors.cyan}========================================`);
  console.log('Test Results:');
  console.log(`  Passed: ${colors.green}${passed}${colors.reset}`);
  console.log(`  Failed: ${colors.red}${failed}${colors.reset}`);
  console.log(`========================================${colors.reset}\n`);

  if (failed === 0) {
    console.log(`${colors.green}✨ All installation component tests passed!${colors.reset}\n`);
    process.exit(0);
  } else {
    console.log(`${colors.red}❌ Some installation component tests failed${colors.reset}\n`);
    process.exit(1);
  }
}

// Run tests
runTests().catch((error) => {
  console.error(`${colors.red}Test runner failed:${colors.reset}`, error.message);
  console.error(error.stack);
  process.exit(1);
});
