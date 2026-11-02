---
id: rig-apphost-2026-09-29-sk-run-is-1500-lines-of-bash-behind-a-forced-ssh-command
project: free-llm-studio
source: measurement
severity: moderate
evidence:
  - "devtools-stacks/app-host-scripts/sk-run: 1,532 lines of bash, 26 top-level shell functions, three nested case blocks dispatching on $cmd/$verb (case \"$cmd\" in at line 492, case \"$verb\" in validate|lint|fix at 518, case \"$verb\" in at 841 and 1175). Its own header comment: 'the only thing the serverkit-mcp key is allowed to execute on this host ... whatever the caller asks for arrives in SSH_ORIGINAL_COMMAND and never reaches a shell.'"
  - "devtools-stacks/app-host-scripts/sk-worktree: 884 lines, same case-dispatch shape, same forced-command role for worktree operations."
  - "grep -rl 'sk-run|sk_run|sk-worktree|sk_worktree' tests --include='*.py' matches only 3 files across the whole tests/ tree for 2,416 combined lines of the app host's SSH-exposed surface."
acceptance: "sk-run and sk-worktree are split along their existing case-dispatch verb boundaries into sourced function files (e.g. one file per verb group, matching the three case blocks already in sk-run), each verb group gaining at least one test under tests/ that exercises it directly (not only through the full forced-command path); the split ships one verb group per commit so sk-run --verify (or equivalent) is confirmed unchanged after each commit, never as one large rewrite."
generated_by: measurement
proposed_on: 2026-09-29
priority: P2
estimate_h: 10
triage: "2026-10-19: sk-run split on installed (d1eed453 (archive: «sk-run: split into a 34 KB gate plus seven sk-run-∗.sh helpers (slice…»), refactor/sk-run-slim-1 merged 2026-10-18): a 630-line gate plus sk-run-{tools,e2e,verbs,newapp,stacks,deps,host}.sh, live on VM 105 with md5 parity; tests/test_sk_run_gate.py and tests/test_sk_run_helpers.py. Open: sk-worktree is still one 956-line file, and only the tools group has direct tests (the other groups run through the gate script)"
status: done
outcome: "devtools-stacks/app-host-scripts/sk-run is 678 lines and sources sk-run-base/deps/e2e/host/newapp/stacks/tools/verbs.sh by verb group; landed in 7a2d03e3 (hosts: the host scripts). Triage 2026-11-02."
---

# sk-run is 1,500 lines of bash behind a forced SSH command

## Why
`sk-run` is not an ordinary utility script: it is the entire allowed surface of an SSH key with no shell
access, matched against `SSH_ORIGINAL_COMMAND` by pattern. Everything the serverkit-mcp key can ever do on
the app host is a `case` branch inside this one 1,532-line bash file. That combination — largest
attack-surface-defining file on the app host, written in bash (no functions-as-modules, no type
checking), and covered by only 3 test files total alongside its 884-line sibling `sk-worktree` — is the
kind of gap this audit was asked to find: not a bug today, but the place where the next bug in this rig
is most likely to be expensive.

## What changes
Split both scripts along the `case` boundaries that already exist in the code (they are natural seams:
each `case "$verb" in ...)` arm is already a self-contained unit). Each verb group becomes its own sourced
file; `sk-run`/`sk-worktree` themselves shrink to the `SSH_ORIGINAL_COMMAND` parse plus a dispatch table.
Add at least one test per verb group that calls the extracted function directly (bypassing the SSH
plumbing), so the 3-file test coverage number in the evidence above grows with the split rather than
staying flat.

## Out of scope
- Changing what any verb does, or the forced-command security model itself (still no shell access, still
  matched from `SSH_ORIGINAL_COMMAND`) — this is a structure-and-test-coverage change, not a security
  redesign.
- `sk-validate.py`, `sk-demo.py`, `sk-mem` and the other `app-host-scripts/` files — already Python, and
  not flagged by this measurement.
- Migrating any part of this off bash — out of scope; the goal is smaller, tested, sourced files, not a
  language change.

## Depends on
None, but should be done as several small commits (one verb group at a time) precisely because this is
the app host's SSH-exposed surface — never a single large rewrite of the forced-command path.
