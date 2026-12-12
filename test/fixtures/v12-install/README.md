# acme-app

A project with Skill Forge 12.0.1 installed by its own npm installer (no BMAD core). This is the test fixture test/fixtures/v12-install/: the 12.0.1 installer (tools/cli/lib/installer.js) wrote it from trimmed stand-in sources for the claude-code and cursor IDEs, then the user state was added by hand: a hand-edited config.yaml (health_check_repo, health_check_autosubmit), a detected forge tier, a compiled skill, a forge workspace, a note in _skf-learn/ and a skill of their own in .claude/skills/.

Each name this repository's .gitignore would ignore, or that would change what git ignores here, is stored with a leading @: @_bmad/ is _bmad/, @.claude/@skills/ is .claude/skills/, @.cursor/@skills/ is .cursor/skills/, and @.gitignore is the project's .gitignore. Tests copy the fixture into a temp folder with every leading @ dropped (copyFixture in test/test-cli-integration.js) before they read or change anything.
