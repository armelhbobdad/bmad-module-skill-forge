---
created: "2026-12-10 22:54"
session: "6132af86-4b35-4aca-bcba-240cc477cf1b"
---

# SIGTERM blocked in Claude Code agent shells breaks the source-tree stop tests

Shells started from Claude Code's Bash tool, agent lanes included, inherit a signal mask with SIGTERM blocked and sometimes SIGCHLD too (`grep SigBlk /proc/$$/status` shows `0000000000004000` or `0000000000014000`), and the mask survives fork and exec. Under it, `_stop` in `skills/bmod-skf/scripts/skf-source-tree.py` cannot end a child with SIGTERM, falls back to SIGKILL after `KILL_WAIT_SEC` and returns `killed=True`, so the SIGTERM stop tests in `tests/bmod-skf/test_skf_source_tree.py` fail on every branch, the untouched base included: usually `test_a_stopped_call_gets_sigterm_first`, `test_a_stopped_call_takes_what_it_started_with_it` and `TestAdvance::test_checkout_stopped_part_way_leaves_no_lock_or_ref[sigterm]`. They pass in a normal terminal. Run full suites, and commits whose pre-commit hook runs `npm test`, in a real terminal pane (a tty7 pane), or through a small exec wrapper that calls `signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGTERM, signal.SIGCHLD})`, resets SIGPIPE with `signal.signal(signal.SIGPIPE, signal.SIG_DFL)` and then `os.execvp(sys.argv[1], sys.argv[1:])`. Under the mask, `kill` and `pkill` also leave background processes running, so use `kill -9`. Do not read these failures as a regression, change the stop logic, edit the tests or hold a merge on them.
