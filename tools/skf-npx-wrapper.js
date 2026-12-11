#!/usr/bin/env node

/**
 * SKF CLI - Direct execution wrapper for npx
 * Ensures proper execution when run via npx from npm registry.
 */

const { spawnSync } = require('node:child_process');
const path = require('node:path');
const fs = require('node:fs');

// Check if we're running in an npx temporary directory
const isNpxExecution = __dirname.includes('_npx') || __dirname.includes('.npm');

if (isNpxExecution) {
  // Running via npx - spawn child process to preserve user's working directory.
  // No shell: each argument reaches the CLI as it was given, spaces and quotes included.
  const args = process.argv.slice(2);
  const cliPath = path.join(__dirname, 'cli', 'skf-cli.js');

  if (!fs.existsSync(cliPath)) {
    console.error('Error: Could not find skf-cli.js at', cliPath);
    process.exit(1);
  }

  const result = spawnSync(process.execPath, [cliPath, ...args], {
    stdio: 'inherit',
    cwd: process.cwd(),
  });

  if (result.error) {
    console.error('Error: Could not run skf-cli.js:', result.error.message);
    process.exit(1);
  }
  if (result.signal) {
    process.kill(process.pid, result.signal);
  }
  process.exit(result.status ?? 1);
} else {
  // Local execution - use require
  require('./cli/skf-cli.js');
}
