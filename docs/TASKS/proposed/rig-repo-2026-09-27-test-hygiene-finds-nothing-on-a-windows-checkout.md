---
id: rig-repo-2026-09-27-test-hygiene-finds-nothing-on-a-windows-checkout
project: free-llm-studio
source: measurement
severity: minor
evidence:
  - "Measured 2026-09-27 in a Windows worktree (Git Bash, `bash.exe`, not WSL - `wsl` itself is blocked
    for a sandboxed agent here): `pytest tests/test_hygiene.py` - 5 of 6 cases fail, every one an empty
    `findings` list where a match was expected (junk pattern, base-ignored file, >1MB binary, mass
    deletion, new root file); only `test_clean_branch` (expects zero findings) passes."
  - "Not this session's regression: bridge.py and test_hygiene.py were not touched by this session at
    all (git status confirms), and the rest of the suite - 784 other tests, including ones that also
    shell out via `subprocess.run([\"bash\", \"-c\", ...])` - passes clean on the same machine."
  - "hygiene_scan_project()'s one shell round-trip builds a heredoc-quoted pattern file via `mktemp`,
    then chains `git diff --name-status`/`--numstat`/`check-ignore` - a plausible fault line for a
    Windows Git Bash vs. WSL bash difference (path translation through mktemp, or CRLF from a
    Windows-authored git repo reaching `git diff`'s own output parsing), not yet isolated to one exact
    step."
acceptance: "test_hygiene.py's five currently-failing cases pass (or are proven to require a real WSL/
  Linux host, with that stated and the test suite's own docs/run-tests noting it) on the same Windows
  worktree this was measured on; the actual failing shell step is identified, not just worked around."
generated_by: measurement
proposed_on: 2026-09-27
priority: P2
estimate_h: 2
triage: "unverified: local pytest forbidden by the no-local-tests rule (2026-10-13)"
---

# test_hygiene.py finds nothing on a Windows checkout

Filed rather than fixed: `hygiene_scan_project()` lives in `bridge.py`, which another agent owns during
this session (rig-change skill's own rule - do not edit it concurrently), and diagnosing the exact
Windows/WSL divergence needs isolating which one of `mktemp`, `git diff --numstat`, or
`check-ignore --no-index` differs, which is its own piece of work.

Not a blocker for anything in this session: the four other files touched here
(review-server, panel.js, rig-hv-pull, rig-overseer, oh-model-bench, model-score, sk-worktree-rooms)
were proven with `rig/run-tests` tiers 1-3 (Windows-shelled-out subprocess tests, same machine) and none
of them touch `hygiene_scan_project` or its test file.
