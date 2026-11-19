# Pre-smoke tasks for fl-orchestrate

## Done this session
- Language: chat-facing in user's language; code/comments/artifacts English by default.
- Fast-fail on unexpanded `{{args}}` template (TEMPLATE_UNFILLED).
- Premium checkpoint no longer opens for stage-reported "blocked".
- No-progress cycle detection (repeated failure fingerprint stops retries).
- `--write` en-dash/em-dash normalization.
- durable-runner test fixture fixed (startedAt epoch bug).
- agent-tools/ under git (59 files staged).
- 13/13 tests green.

## Before live smoke
1. Update live fl-coordinator prompt: `node setup.js install` (or manually edit opencode.jsonc ~line 347).
   Current live prompt lacks the language clause.
2. Add `"language": "ukrainian"` to fl-orchestrate-settings.json (Windows side) if desired.
3. Remove stray `nul` file from repo root (already gone).

## Live write smoke scenario (P0.3)
- Create isolated project dir with a simple JS/Python file + one test.
- Run `/fl-run --write <small change description>`.
- Verify: implementer → tester (native exit 0) → independent reviewer → revision if needed → done.
- Check: diff matches changedPaths, no stray files, cancel leaves no unconfirmed writer.
- Test permission denial, model error, timeout, cancel paths.

## Ideas / future
- Rename "fl-coordinator" → "Orchestrator" (cosmetic, separate commit after smoke).
- Usage accounting per task (P2) — needed before economy claims.
- Money budget (not just session count).
- OS matrix + OpenCode version compat (P1).
- GUI progress display polish (P0.4).
- Assessment contract: reject tasks < N chars / template placeholders (server-side).
- `/fl-resume` user-provided StageResult → mark as passed-unverified, propagate flag.
- "blocked" semantics: use assessment escalation_conditions instead of blanket premium.
