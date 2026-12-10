/**
 * Installation Component Tests - SKF Module
 *
 * Tests SKF module installation components in isolation:
 * - Module.yaml structure validation
 * - Agent YAML structure validation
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
const yaml = require('js-yaml');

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

// skf-forger's [agent] block: the metadata a BMAD Method install reads.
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

  // ============================================================
  // Test 1: Module.yaml Structure
  // ============================================================
  console.log(`${colors.yellow}Test Suite 1: Module Configuration${colors.reset}\n`);

  try {
    const moduleYamlPath = path.join(projectRoot, 'src/module.yaml');
    const moduleYaml = yaml.load(await fs.readFile(moduleYamlPath, 'utf8'));

    assert(moduleYaml.code === 'skf', 'module.yaml has correct code: skf');
    assert(typeof moduleYaml.name === 'string' && moduleYaml.name.length > 0, 'module.yaml has name');
    assert(typeof moduleYaml.description === 'string' && moduleYaml.description.length > 0, 'module.yaml has description');
    assert(typeof moduleYaml.default_selected === 'boolean', 'module.yaml has boolean default_selected');

    // The agent roster a BMAD Method install writes to _bmad/config.toml as
    // [agents.<code>]: one entry, the same values as skf-forger's [agent] block.
    const agents = Array.isArray(moduleYaml.agents) ? moduleYaml.agents : [];
    assert(
      agents.length === 1 && agents[0].code === 'skf-forger',
      'module.yaml agents list has one entry, skf-forger',
      JSON.stringify(moduleYaml.agents),
    );
    const agentBlock = readTomlTable(await fs.readFile(path.join(projectRoot, 'src/skf-forger/customize.toml'), 'utf8'), 'agent');
    for (const key of AGENT_KEYS) {
      assert(
        typeof agentBlock[key] === 'string' && agents[0]?.[key] === agentBlock[key],
        `module.yaml agents entry ${key} matches skf-forger/customize.toml [agent]`,
        `module.yaml: ${JSON.stringify(agents[0]?.[key])}, customize.toml: ${JSON.stringify(agentBlock[key])}`,
      );
    }
  } catch (error) {
    assert(false, 'module.yaml loads and validates', error.message);
  }

  console.log('');

  // ============================================================
  // Test 2: SKF Agent Skill Structure
  // ============================================================
  console.log(`${colors.yellow}Test Suite 2: SKF Agent Structure${colors.reset}\n`);

  try {
    const agentSkillDir = path.join(projectRoot, 'src/skf-forger');
    const agentSkillMd = path.join(agentSkillDir, 'SKILL.md');
    const agentManifest = path.join(agentSkillDir, 'bmad-skill-manifest.yaml');

    assert(await pathExists(agentSkillMd), 'skf-forger/SKILL.md exists');
    assert(await pathExists(agentManifest), 'skf-forger/bmad-skill-manifest.yaml exists');

    if (await pathExists(agentManifest)) {
      const manifest = yaml.load(await fs.readFile(agentManifest, 'utf8'));

      assert(manifest.type === 'agent', 'Agent manifest has type: agent');
      assert(manifest.name === 'skf-forger', 'Agent manifest has name: skf-forger');
      assert(manifest.module === 'skf', 'Agent manifest has module: skf');
      assert(typeof manifest.displayName === 'string', 'Agent manifest has displayName');
      assert(typeof manifest.title === 'string', 'Agent manifest has title');
      assert(typeof manifest.icon === 'string', 'Agent manifest has icon');

      // customize.toml's [agent] block mirrors the manifest. A BMAD Method
      // install counts a skill as an agent only when its customize.toml has
      // an [agent] section at the start of a line.
      const customizePath = path.join(agentSkillDir, 'customize.toml');
      assert(await pathExists(customizePath), 'skf-forger/customize.toml exists');
      const customize = (await pathExists(customizePath)) ? await fs.readFile(customizePath, 'utf8') : '';
      assert(/^\[agent\]/m.test(customize), 'skf-forger/customize.toml has an [agent] section');
      const agentBlock = readTomlTable(customize, 'agent');
      const mirrored = {
        code: manifest.name,
        name: manifest.displayName,
        title: manifest.title,
        icon: manifest.icon,
        description: manifest.role,
      };
      for (const key of AGENT_KEYS) {
        assert(
          agentBlock[key] === mirrored[key],
          `customize.toml [agent] ${key} matches bmad-skill-manifest.yaml`,
          `customize.toml: ${JSON.stringify(agentBlock[key])}, manifest: ${JSON.stringify(mirrored[key])}`,
        );
      }
      assert(
        agentBlock.agent_type === 'stateless',
        'customize.toml [agent] agent_type is stateless',
        JSON.stringify(agentBlock.agent_type),
      );
    }

    if (await pathExists(agentSkillMd)) {
      const content = await fs.readFile(agentSkillMd, 'utf8');
      assert(content.includes('## Capabilities'), 'Agent SKILL.md has Capabilities section');
      assert(content.includes('## On Activation'), 'Agent SKILL.md has On Activation section');
      assert(content.includes('skf-setup'), 'Agent capabilities reference skf-setup');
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
    const skfIndexPath = path.join(projectRoot, 'src/knowledge/skf-knowledge-index.csv');

    if (await pathExists(skfIndexPath)) {
      const csvContent = await fs.readFile(skfIndexPath, 'utf8');
      const lines = csvContent.trim().split('\n');

      assert(lines.length >= 2, 'skf-knowledge-index.csv has header + at least 1 record', `Found ${lines.length} lines`);
      assert(lines[0].includes('id,name,description,tags,tier,fragment_file'), 'skf-knowledge-index.csv has correct header format');
    } else {
      assert(false, 'Knowledge index exists', 'src/knowledge/skf-knowledge-index.csv not found');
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
    'setup',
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
    const skillMdPath = path.join(projectRoot, `src/skf-${workflowName}/SKILL.md`);

    if (await pathExists(skillMdPath)) {
      const content = await fs.readFile(skillMdPath, 'utf8');
      const hasName = content.includes(`name: skf-${workflowName}`);
      assert(hasName, `${workflowName}/SKILL.md has correct name field`);
      const hasOverview = content.includes('## Overview');
      assert(hasOverview, `${workflowName}/SKILL.md has Overview section`);
    } else {
      assert(false, `${workflowName}/SKILL.md exists`, `src/skf-${workflowName}/SKILL.md not found`);
    }
  }

  console.log('');

  // ============================================================
  // Test 5: Step-File Chain and Resource File Validation
  // ============================================================
  console.log(`${colors.yellow}Test Suite 5: Step-File and Resource File Validation${colors.reset}\n`);

  const stepFileChains = {
    setup: {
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
      references: ['inventory-contract.md', 'scoring-rules.md', 'signature-comparison-rules.md'],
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
      const stepPath = path.join(projectRoot, `src/skf-${workflow}/references/${step}`);
      const exists = await pathExists(stepPath);
      assert(exists, `${workflow}/references/${step} exists`, `Missing step file: ${stepPath}`);
    }
    for (const refFile of files.references || []) {
      const refPath = path.join(projectRoot, `src/skf-${workflow}/references/${refFile}`);
      const exists = await pathExists(refPath);
      assert(exists, `${workflow}/references/${refFile} exists`, `Missing reference file: ${refPath}`);
    }
    for (const assetFile of files.assets || []) {
      const assetPath = path.join(projectRoot, `src/skf-${workflow}/assets/${assetFile}`);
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
    const refPath = path.join(projectRoot, 'src', 'shared', 'references', refFile);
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
  // An installed project has _bmad/skf/ and no src/ tree. Copy the module into
  // a temp project the way the 12.x installer did, then resolve
  // what the step files point at against that layout rather than against src/.
  // A probe order may end with a third entry, the path relative to the SKF
  // module root (the shared health check's helper, for a plugin install, which
  // has neither {project-root} path): it must name the same file.
  console.log(`${colors.yellow}Test Suite 7: Paths Resolve in the Installed Layout${colors.reset}\n`);

  try {
    const { findSrcPathRefs, PAIR_SCAN_EXTENSIONS } = require('../tools/validate-file-refs.js');

    const INSTALLED = '{project-root}/_bmad/skf/';
    const DEV = '{project-root}/src/';
    const PROJECT_ROOT_PATH = /\{project-root\}\/[^\s'"<>})\]`]+/g;
    const RUNTIME_PART = /[{*]/;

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
      const skfDir = path.join(tmpProject, '_bmad', 'skf');
      // The 12.x installer's copy: each skf-* skill folder, knowledge/, shared/, module.yaml and module-help.csv.
      const srcDir = path.join(projectRoot, 'src');
      for (const entry of await fs.readdir(srcDir, { withFileTypes: true })) {
        const keep = entry.isDirectory()
          ? entry.name.startsWith('skf-') || entry.name === 'knowledge' || entry.name === 'shared'
          : entry.name === 'module.yaml' || entry.name === 'module-help.csv';
        if (keep) await require('fs-extra').copy(path.join(srcDir, entry.name), path.join(skfDir, entry.name));
      }
      const inProject = (ref) => path.join(tmpProject, ...ref.slice('{project-root}/'.length).split('/'));
      const relTo = (file) => path.relative(tmpProject, file).split(path.sep).join('/');
      const files = await walkFiles(skfDir);

      assert(!(await pathExists(path.join(tmpProject, 'src'))), 'installed project has no src/ tree');

      // The health check's helper finds the step files two folders above itself, never through {project-root}:
      // installed, that is _bmad/skf/, which must hold each workflow it fingerprints with its references/ folder.
      const seenHelper = path.join(skfDir, 'shared', 'scripts', 'skf-health-check-seen.py');
      assert(await pathExists(seenHelper), 'the health-check helper is at _bmad/skf/shared/scripts/ when installed');
      const workflowsTuple = (await fs.readFile(seenHelper, 'utf8')).match(/^WORKFLOWS = \(([\s\S]*?)\n\)/m);
      const workflows = workflowsTuple ? [...workflowsTuple[1].matchAll(/"(skf-[a-z-]+)"/g)].map((m) => m[1]) : [];
      const missingReferences = [];
      for (const workflow of workflows) {
        if (!(await pathExists(path.join(skfDir, workflow, 'references')))) missingReferences.push(workflow);
      }
      assert(
        workflows.length === 15 && missingReferences.length === 0,
        `every workflow the health-check helper names has _bmad/skf/<workflow>/references/ (${workflows.length})`,
        missingReferences.join(', '),
      );

      const probeFailures = [];
      const valueFailures = [];
      const probeKeys = new Set();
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
          if (key.endsWith('ProbeOrder')) {
            probeKeys.add(`${rel}#${key}`);
            const suffix = typeof value?.[0] === 'string' && value[0].startsWith(INSTALLED) ? value[0].slice(INSTALLED.length) : null;
            const moduleRoot = Array.isArray(value) && value.length === 3 && value[2] === suffix;
            if (!Array.isArray(value) || (value.length !== 2 && !moduleRoot) || suffix === null || value[1] !== DEV + suffix) {
              probeFailures.push(`${rel} ${key}: not [${INSTALLED}<path>, ${DEV}<path>(, <path>)]: ${JSON.stringify(value)}`);
            } else if (!(await pathExists(inProject(value[0])))) {
              probeFailures.push(`${rel} ${key}: missing when installed: ${value[0]}`);
            } else if (!(await pathExists(path.join(projectRoot, 'src', ...suffix.split('/'))))) {
              probeFailures.push(`${rel} ${key}: missing in the dev checkout: ${value[1]}`);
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

      assert(probeKeys.size > 0, `found *ProbeOrder lists to check (${probeKeys.size})`);
      assert(probeFailures.length === 0, 'every *ProbeOrder is [installed, src] and resolves when installed', probeFailures.join('\n  '));
      assert(
        valueFailures.length === 0,
        'every other {project-root}/ frontmatter path resolves when installed',
        valueFailures.join('\n  '),
      );

      // Every paired {project-root}/src/<path> in any shipped file, fenced code
      // included, has an installed twin the installed layout holds.
      const twinFailures = [];
      let pairedCount = 0;
      for (const file of files.filter((f) => PAIR_SCAN_EXTENSIONS.has(path.extname(f)))) {
        for (const ref of findSrcPathRefs(await fs.readFile(file, 'utf8'))) {
          if (!ref.paired || RUNTIME_PART.test(ref.path)) continue;
          pairedCount++;
          if (!(await pathExists(path.join(skfDir, ...ref.path.split('/'))))) {
            twinFailures.push(`${relTo(file)}:${ref.line} ${INSTALLED}${ref.path}`);
          }
        }
      }
      assert(pairedCount > 0, `found paired src/ paths to check (${pairedCount})`);
      assert(twinFailures.length === 0, 'every installed twin of a src/ path exists when installed', twinFailures.join('\n  '));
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
