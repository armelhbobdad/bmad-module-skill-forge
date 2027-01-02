# Security policy

## Supported versions

Security fixes ship in a new release of the current major version, Skill Forge 14. Older majors get no fixes: to move up, follow [Upgrading from 13 to 14](https://armelhbobdad.github.io/bmad-module-skill-forge/upgrading-to-13/#upgrading-from-13-to-14).

| Version          | Security fixes |
| ---------------- | -------------- |
| 14.x             | Yes            |
| 13.x and earlier | No             |

## Reporting a vulnerability

Please do not open a public issue, discussion or pull request for a vulnerability. Report it privately on GitHub instead: open the repository's **Security** tab and choose **Report a vulnerability**, or go straight to [the private report form](https://github.com/armelhbobdad/bmad-module-skill-forge/security/advisories/new).

A useful report says:

- the Skill Forge version (the `version` under `[bmod]` in `bmod-skf/bmod.toml` in your skills folder), and for the helper CLI the version you ran;
- the workflow or script involved, and your agent and operating system;
- the steps that show the problem, and what an attacker gains.

The maintainer replies in the private advisory, works out the fix and its release with you there, and credits you in the published advisory unless you ask not to be named.

## Scope

In scope:

- the Skill Forge module this repository installs through the skills CLI: the skills, their references and the scripts in `skills/`;
- the helper CLI published on npm as `bmad-module-skill-forge` (`tools/cli/`);
- this repository's release and CI workflows (`.github/workflows/`).

Out of scope, so please report these to their own projects:

- the tools Skill Forge calls, such as ast-grep, cocoindex-code, QMD, the GitHub CLI, the Tessl CLI, the skills CLI and BMAD Method;
- skills that Skill Forge compiled from someone else's source: report a problem in the library to its maintainers, and a wrong skill to whoever published it.

A rating on a skills directory or from a scanner is not, by itself, a vulnerability report. If you think a finding is real, report it here with the steps that show it.

[Architecture: Security](https://armelhbobdad.github.io/bmad-module-skill-forge/architecture/#security) says what Skill Forge reads, runs and sends while it works.
