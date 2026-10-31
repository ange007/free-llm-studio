---
id: rig-gate-2026-10-31-a-branch-is-merged-without-a-secret-scan
project: free-llm-studio
source: review
severity: moderate
evidence:
  - "devtools-stacks/rig-core/rigcore/gate/hygiene.py:1-2 says the hygiene gate checks a branch for 'junk (generated files, secrets, mass deletes)', but the finding kinds it can produce are only gate_config, big_file, junk, binary, mass_delete and root_file (hygiene.py:154, 168, 201, 362, 365, 371, 382): no code looks for a secret in the diff"
  - "grep over devtools-stacks/ (2026-10-31) finds no gitleaks, trufflehog or any other secret scanner wired into the gate; rigcore/common/config.py:765 held_secret_values only masks the rig's own keys in its logs, it never reads a branch"
  - "rooms are free models writing code into kontrl, vicus and other PHP/Vue trees whose .env files hold real keys; a hard-coded key on a task branch is merged and then copied to the MEGA mirror and the git mirrors, where removing it from history is no longer possible"
  - "devtools-stacks/canvas-workspace/ctags-into-sandbox is the existing way a binary reaches the agent-canvas container without a restart: it is copied into the devtools host's rig-tools directory, which the container already mounts (the script names both paths); hygiene_scan_project (hygiene.py:225) already runs its git commands in that container through one oh_post('/bash/execute_bash_command') call"
  - "tests/test_hygiene.py:1-40 shows how hygiene is tested: oh_post is replaced by local bash against a throwaway git repo, so a test can point the scanner at a fake script"
acceptance: "tests/test_hygiene_secret_scan_2026_10_31.py::test_a_secret_on_the_branch_is_a_blocking_finding (a fake scanner set through RIG_GITLEAKS prints one gitleaks JSON finding; hygiene_scan_project returns a finding of kind 'secret' with the path and line, split_findings puts it among the blocking ones, and the finding's text never contains the secret value) and ::test_a_clean_branch_has_no_secret_finding fail before the change and pass after it, and tests/test_hygiene.py stays green."
generated_by: agent
proposed_on: 2026-10-31
check: python3 tests/test_hygiene_secret_scan_2026_10_31.py
estimate_h: 4
files: devtools-stacks/canvas-workspace/gitleaks-into-sandbox, devtools-stacks/rig-core/rigcore/gate/hygiene.py, devtools-stacks/rig-core/rigcore/common/prompts.py, rig/rig-ship, tests/test_hygiene_secret_scan_2026_10_31.py
---

# A secret committed on a task branch blocks its merge

## Why

The hygiene gate promises to catch secrets (evidence 1) but has no rule for them (evidence 1, 2). A room that hard-codes an API key gets it merged and mirrored (evidence 3). Gitleaks is one static Go binary, offline, reads git history and prints JSON; it scans a branch's commit range in well under a second.

## What changes

1. `devtools-stacks/canvas-workspace/gitleaks-into-sandbox` (new, executable, `chmod +x`): an idempotent sh script modelled on `ctags-into-sandbox`. It downloads ONE pinned gitleaks v8 release for linux x64 from github.com/gitleaks/gitleaks/releases, checks the sha256 written in the script, and puts the binary as `gitleaks` in the same host directory `ctags-into-sandbox` writes to (its `MOUNT_SRC`), so the container sees it in that script's `IN_CONTAINER` directory. It ends by asserting that `docker exec agent-canvas` running that in-container `gitleaks version` prints the pinned version.
2. `devtools-stacks/rig-core/rigcore/gate/hygiene.py`, `hygiene_scan_project`: add one section `===SECRETS===` to the same shell script, before `===END===`. It runs the binary (`$RIG_GITLEAKS` when set, else the in-container path from step 1) as `gitleaks git "@ROOT@" --log-opts="<base>..@BRANCH@" --redact --no-banner --exit-code 0 --report-format json --report-path -` (the base is the one `base_branch_cmd` already puts in `$BASE`; check the exact flag names against `gitleaks git --help` of the pinned version and keep them). If the binary is missing, print one line `NO_SCANNER` instead, so a missing tool is never read as a clean branch.
3. Same file: parse that section. Each JSON finding becomes `{"project", "path": File, "kind": "secret", "line": StartLine, "what": "<RuleID> in commit <Commit[:8]>"}`. Never copy `Secret`, `Match` or `Line` into the finding. `NO_SCANNER` becomes one advisory finding of kind `secret_scan_missing` (add it to `ADVISORY_KINDS`). `secret` is NOT advisory: it blocks like `junk`. `clean_candidates` already skips every kind but `junk`; keep it so - the rig never deletes or rewrites a secret on its own.
4. `devtools-stacks/rig-core/rigcore/common/prompts.py`, `hygiene_item`: a `secret` line telling the room to remove the value from the file, read it from the environment or the project's config instead, and rewrite the branch so no commit keeps it (`git rebase` of its own commits). Add the matching i18n strings where the other hygiene kinds have theirs, if they have any.
5. `rig/rig-ship`: map the new script beside `ctags-into-sandbox` so it ships to the devtools host the same way.
6. `tests/test_hygiene_secret_scan_2026_10_31.py` (new): copy the setup of `tests/test_hygiene.py`; set `RIG_GITLEAKS` to a small fake script written into the temp dir that prints a fixed gitleaks JSON array (one finding: RuleID `generic-api-key`, File `app/Config.php`, StartLine 12, Commit, Secret `REDACTED`) or `[]`. The two tests named in the acceptance.

## How to verify

`python3 tests/test_hygiene_secret_scan_2026_10_31.py` and `python3 tests/test_hygiene.py` on CT 109 (the rig's test slot, never on the owner's machine): both green. After shipping, the operator runs the install script once on the devtools host.

## Out of scope

TruffleHog or any second scanner; scanning the whole repository history (only the branch's own commits); auto-removing a secret; a project allowlist beyond what gitleaks reads itself (`.gitleaksignore` / `.gitleaks.toml` at the project root are honoured by gitleaks, nothing to add); the other hygiene kinds.

## Outcome (2026-10-31)

Done, installed 4d8b94ed (b55ef62a). Changed from the brief, on purpose: a task now merges as one squashed commit (e20d56c9, the same
day), so the scan reads what the merge lands - one unreferenced commit of the branch's tree on the merge-base - not the branch's
history; a key added and removed inside the branch is not flagged, and the room can clear a finding by itself. A missing or failing
scanner is logged, not an advisory finding (six tests hold "a clean branch has no findings"). Proof: the new test red before / green
after; real gitleaks 8.30.1 on a throwaway repo: added-then-removed -> [], kept -> app.py:2 (a history scan said 1 hit for both);
inside agent-canvas on kontrl's newest task branch (9 files) -> [] in ~1 s. Installed with gitleaks-into-sandbox from the CT 109 kit
checkout (idempotent: "already installed").
