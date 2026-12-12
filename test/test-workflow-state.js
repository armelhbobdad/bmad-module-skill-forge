/**
 * Workflow State Consistency Tests - SKF Module
 *
 * Validates cross-step state consistency for VS, RA, and compose-mode workflows:
 * - VS feasibility report frontmatter fields match step consumption
 * - RA state file comment block format matches step 5 recovery parser, and the
 *   RA draft, run folder and run records agree between init, compile and report
 * - Compose-mode confidence tier labels follow the one pair-tier rule compose-mode-rules.md points at
 *
 * These are static analysis tests against the step markdown files.
 * Usage: node test/test-workflow-state.js
 */

const path = require('node:path');
const fs = require('node:fs/promises');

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

function assert(condition, testName, errorMessage = '') {
  if (condition) {
    console.log(`${colors.green}\u2713${colors.reset} ${testName}`);
    passed++;
  } else {
    console.log(`${colors.red}\u2717${colors.reset} ${testName}`);
    if (errorMessage) {
      console.log(`  ${colors.dim}${errorMessage}${colors.reset}`);
    }
    failed++;
  }
}

async function readFile(filePath) {
  return fs.readFile(filePath, 'utf8');
}

async function runTests() {
  console.log(`${colors.cyan}========================================`);
  console.log('SKF Workflow State Consistency Tests');
  console.log(`========================================${colors.reset}\n`);

  const projectRoot = path.join(__dirname, '..');
  // The skills folder: each skf-* skill beside the record bmod-skf/.
  const srcDir = path.join(projectRoot, 'skills');

  // ============================================================
  // Test Suite 1: VS Feasibility Report Frontmatter Fields
  // ============================================================
  console.log(`${colors.yellow}Test Suite 1: VS Frontmatter Field Consistency${colors.reset}\n`);

  const vsTemplate = await readFile(path.join(srcDir, 'skf-verify-stack/assets/feasibility-report-template.md'));
  const vsStep06 = await readFile(path.join(srcDir, 'skf-verify-stack/references/report.md'));
  const vsStep05 = await readFile(path.join(srcDir, 'skf-verify-stack/references/synthesize.md'));

  // Extract frontmatter field names from template
  const templateFrontmatter = vsTemplate.split('---')[1];
  const templateFields = new Set(templateFrontmatter.match(/^(\w+):/gm).map((f) => f.replace(':', '')));

  // Key fields step 6 must read.
  // Producer-local bookkeeping uses camelCase to match the shared
  // schema at skills/bmod-skf/scripts/shared/references/feasibility-report-schema.md (v1.0).
  const requiredStep06Fields = [
    'skillsAnalyzed',
    'coveragePercentage',
    'pairsVerified',
    'pairsPlausible',
    'pairsRisky',
    'pairsBlocked',
    'requirementsFulfilled',
    'requirementsPartial',
    'requirementsNotAddressed',
    'requirementsPass',
    'overallVerdict',
    'recommendationCount',
  ];

  for (const field of requiredStep06Fields) {
    assert(templateFields.has(field), `VS template has frontmatter field: ${field}`, `Missing from feasibility-report-template.md`);
  }

  // Delta fields must exist in template for step 6 consumption
  const deltaFields = ['deltaImproved', 'deltaRegressed', 'deltaNew', 'deltaUnchanged'];
  for (const field of deltaFields) {
    assert(
      templateFields.has(field),
      `VS template has delta field: ${field}`,
      `Missing from feasibility-report-template.md — step 6 reads these`,
    );
  }

  // Step-06 must reference the delta fields by name
  for (const field of deltaFields) {
    assert(vsStep06.includes(field), `VS step 6 references ${field}`, `report.md should reference ${field} for delta display`);
  }

  // Step-05 must write delta fields to frontmatter
  const vsReportUpdate = await readFile(path.join(srcDir, 'skf-verify-stack/scripts/skf-report-update.py'));
  assert(
    vsStep05.includes('set-counts --report "{outputFile}" --kind delta') && vsReportUpdate.includes('"deltaImproved"'),
    'VS step 5 writes delta fields to frontmatter',
    'synthesize.md should set delta* fields with skf-report-update.py set-counts --kind delta',
  );

  // The coverage counts step 2 writes and step 5's verdict rollup reads from the report itself
  const vsStep02Coverage = await readFile(path.join(srcDir, 'skf-verify-stack/references/coverage.md'));
  assert(
    vsStep05.includes('uv run {verdictRollupScript} --report "{outputFile}"'),
    'VS step 5 runs the verdict rollup on the report',
    'synthesize.md should let the rollup read the report frontmatter (--report)',
  );
  for (const field of ['coverageCovered', 'coverageMissing']) {
    assert(templateFields.has(field), `VS template has coverage count field: ${field}`, 'Missing from feasibility-report-template.md');
    assert(
      vsStep02Coverage.includes('set-counts --report "{outputFile}" --kind coverage') && vsReportUpdate.includes(`"${field}"`),
      `VS step 2 writes ${field}`,
      'coverage.md should set it from the tally with skf-report-update.py set-counts --kind coverage',
    );
    assert(vsStep05.includes(`\`${field}\``), `VS step 5 reads ${field}`, 'synthesize.md should name it among the keys --report reads');
  }

  // Requirements fields should init to null (not 0) for proper N/A fallback
  assert(
    vsTemplate.includes('requirementsFulfilled: null'),
    'VS template inits requirementsFulfilled to null',
    'Should be null for proper N/A fallback in step 6',
  );
  assert(
    vsTemplate.includes('requirementsPartial: null'),
    'VS template inits requirementsPartial to null',
    'Should be null for proper N/A fallback in step 6',
  );
  assert(
    vsTemplate.includes('requirementsNotAddressed: null'),
    'VS template inits requirementsNotAddressed to null',
    'Should be null for proper N/A fallback in step 6',
  );

  console.log('');

  // ============================================================
  // Test Suite 2: RA State File Comment Block Format
  // ============================================================
  console.log(`${colors.yellow}Test Suite 2: RA State File Consistency${colors.reset}\n`);

  const raStep01 = await readFile(path.join(srcDir, 'skf-refine-architecture/references/init.md'));
  const raStep05 = await readFile(path.join(srcDir, 'skf-refine-architecture/references/compile.md'));

  // Step-01 creates the state file with a specific header format
  assert(
    raStep01.includes('ra-state-{project_name}.md'),
    'RA step 1 creates ra-state file',
    'init.md should create ra-state-{project_name}.md',
  );

  // Step-05 must reference all three comment block markers for recovery
  const commentBlocks = ['<!-- [RA-GAPS] -->', '<!-- [RA-ISSUES] -->', '<!-- [RA-IMPROVEMENTS] -->'];
  for (const block of commentBlocks) {
    assert(raStep05.includes(block), `RA step 5 parses ${block}`, `compile.md must reference ${block} for context recovery`);
  }

  // RA output is named after the architecture doc's own project (producer/consumer
  // split): init.md resolves {arch_project_name}, and compile.md (writer) + report.md
  // (reader) must template the identical output path.
  const raReport = await readFile(path.join(srcDir, 'skf-refine-architecture/references/report.md'));
  assert(
    raStep01.includes('{arch_project_name}'),
    'RA init resolves {arch_project_name}',
    'init.md should resolve {arch_project_name} from the architecture doc frontmatter',
  );
  assert(
    raStep05.includes('refined-architecture-{arch_project_name}.md'),
    'RA compile names output after arch project',
    'compile.md outputFile should use refined-architecture-{arch_project_name}.md',
  );
  assert(
    raReport.includes('refined-architecture-{arch_project_name}.md'),
    'RA report names output after arch project',
    'report.md outputFile should use refined-architecture-{arch_project_name}.md (must match compile.md)',
  );

  // Draft then promote: compile keeps the draft beside the RA state file and
  // never writes the output itself; the records the preservation script
  // writes in the run folder are the ones report.md reads back.
  const raSkill = await readFile(path.join(srcDir, 'skf-refine-architecture/SKILL.md'));
  const raGap = await readFile(path.join(srcDir, 'skf-refine-architecture/references/gap-analysis.md'));
  assert(
    raSkill.includes('`run_dir` ← `{project-root}/_bmad-output/.skf-run/skf-refine-architecture-{timestamp}`'),
    'RA SKILL.md fixes the run folder',
    'SKILL.md On Activation should bind run_dir under _bmad-output/.skf-run/',
  );
  assert(
    raStep05.includes("draftFile: '{forge_data_folder}/.skf-ra-draft-{project_name}.md'"),
    'RA compile keeps the draft beside the state file',
    'compile.md draftFile should sit in {forge_data_folder}, beside ra-state-{project_name}.md',
  );
  assert(
    !raStep05.includes('Write the complete refined architecture to `{outputFile}`') && raStep05.includes('promote --original'),
    'RA compile writes the output only through promote',
    'compile.md must build a draft and promote it at the review, never write {outputFile} itself',
  );
  for (const [key, file] of [
    ['applyResult', '{run_dir}/apply.json'],
    ['promoteResult', '{run_dir}/promote.json'],
  ]) {
    const binding = `${key}: '${file}'`;
    assert(
      raStep05.includes(binding) && raReport.includes(binding),
      `RA compile and report share ${key}`,
      `compile.md writes and report.md reads ${file}`,
    );
  }
  assert(
    raStep01.includes('-o "{run_dir}/inspect.json"') && raReport.includes("inspectResult: '{run_dir}/inspect.json'"),
    'RA init writes the earlier-pass record report reads',
    'init.md §1b and report.md must name the same inspect.json',
  );
  assert(
    raStep01.includes('--stripped "{run_dir}/analysis-doc.md"') &&
      raStep01.includes('`{analysis_doc}` ← `{run_dir}/analysis-doc.md`') &&
      raGap.includes('--doc "{analysis_doc}"'),
    'RA gap analysis reads the analysis copy init writes',
    'init.md §1b writes the copy with RA blocks set aside; gap-analysis.md must read it',
  );

  // Step-05 recovery should point to beginning, not mid-workflow
  assert(
    !raStep05.includes('Re-run [RA] from **step 02**'),
    'RA step 5 recovery points to beginning (not step 02)',
    'Recovery should re-run from beginning since step 01 resets state',
  );

  // Step-05 should use {current_date} not {date}
  assert(
    !raStep01.includes('{date}') || raStep01.includes('{current_date}'),
    'RA step 1 uses {current_date} convention',
    'Should use {current_date} for consistency with codebase',
  );

  console.log('');

  // ============================================================
  // Test Suite 3: Compose-Mode Confidence Tier Labels
  // ============================================================
  console.log(`${colors.yellow}Test Suite 3: Compose-Mode Confidence Tier Consistency${colors.reset}\n`);

  const composeModeRules = await readFile(path.join(srcDir, 'bmod-skf/scripts/shared/references/compose-mode-rules.md'));
  const cssStep05 = await readFile(path.join(srcDir, 'skf-create-stack-skill/references/detect-integrations.md'));

  // One pair-tier rule: compose-mode-rules points at the helper that holds it
  // and works no pair case out itself (test-skf-render-stack-metadata.py
  // covers every case in both modes).
  assert(
    composeModeRules.includes('skf-render-stack-metadata.py') && composeModeRules.includes('combine_pair_tier'),
    'compose-mode-rules points at the pair-tier helper',
    'compose-mode-rules.md must take each pair tier from skf-render-stack-metadata.py',
  );
  assert(
    !/(T1-low|T1|T2|T3) ?\+ ?(T1-low|T1|T2|T3)[^\n]* pair is/.test(composeModeRules),
    'compose-mode-rules restates no pair case',
    'A worked pair case in compose-mode-rules.md restates the rule the helper holds',
  );

  // Step-05 enumeration should only list pairwise cases (no 3-skill compounds)
  assert(
    !cssStep05.includes('T1-low+T1-low+T2'),
    'CSS step 5 has no 3-skill compound cases',
    'Confidence tier matrix is pairwise only — T1-low+T1-low+T2 is invalid',
  );

  // Compose-mode suffix format
  assert(
    composeModeRules.includes('[composed]'),
    'compose-mode-rules uses [composed] suffix',
    'All compose-mode integrations should use [composed] suffix',
  );

  // Inferred integration distinction
  assert(
    composeModeRules.includes('[inferred from shared domain]'),
    'compose-mode-rules distinguishes inferred integrations',
    'Inferred integrations use different suffix from composed',
  );

  console.log('');

  // ============================================================
  // Test Suite 4: VS Steps 2-3 Continue Past a Vacuous Analysis
  // ============================================================
  console.log(`${colors.yellow}Test Suite 4: VS Step Sequencing Guards${colors.reset}\n`);

  const vsStep02 = await readFile(path.join(srcDir, 'skf-verify-stack/references/coverage.md'));
  const vsStep03 = await readFile(path.join(srcDir, 'skf-verify-stack/references/integrations.md'));

  // A 0% coverage or all-Blocked run warns once and continues to synthesize, so
  // the report still carries its recommendations: no gate halts with exit 8.
  for (const [number, step] of [
    ['2', vsStep02],
    ['3', vsStep03],
  ]) {
    assert(
      !step.includes('analysis-halted') && !step.includes('Continue anyway'),
      `VS step ${number} has no vacuous-analysis halt gate`,
      'A degenerate run prints one warning and proceeds; exit 8 analysis-halted is gone',
    );
    assert(step.includes('**Warning:**'), `VS step ${number} warns before it proceeds`, 'Expected one warning line');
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
    console.log(`${colors.green}\u2728 All workflow state tests passed!${colors.reset}\n`);
    process.exit(0);
  } else {
    console.log(`${colors.red}\u274C Some workflow state tests failed${colors.reset}\n`);
    process.exit(1);
  }
}

runTests().catch((error) => {
  console.error(`${colors.red}Test runner failed:${colors.reset}`, error.message);
  console.error(error.stack);
  process.exit(1);
});
