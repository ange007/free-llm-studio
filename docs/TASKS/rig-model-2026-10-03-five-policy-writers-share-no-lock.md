---
id: rig-model-2026-10-03-five-policy-writers-share-no-lock
project: free-llm-studio
source: independent-review
severity: moderate
depends_on: []
evidence:
  - "providers.yaml is rewritten by model-guard (:395, :434), model-repair (:495, :531), model-refusals
    (:288, :305), model-daily-cap (:1631) and litellm-unpin (:155), each with a non-atomic
    io.open(POLICY,'w').write(...) after a read and a text edit."
  - "Locks: model-guard /run/model-guard.lock (:115), model-repair /run/model-repair.lock (:59),
    model-refusals /run/model-refusals.lock (:59). model-daily-cap and litellm-unpin take none.
    PLAN_LOCK (model-plan:4148) exists because 'three guards held three different ones', but only
    model-plan and last-chance-scrub (:46, :147) take it."
  - "model-repair:948 restores config.yaml from its snapshot with shutil.copy2 (not atomic), which
    discards any change another writer made in between. model-guard's own header says it replaces
    model-repair's 200-token probe. Both are live (guard every 45 min, repair every 2 h)."
  - "Live 104: daily-cap, refusals and guard all fire within 22:00-22:30 EEST. refusals, health,
    cloudflare-watch and litellm-snapshot fired together at 22:19:51."
acceptance: "(1) Every writer of providers.yaml and config.yaml on 104 takes PLAN_LOCK (blocking, with
  a timeout) and writes through one atomic helper, proven by grep in a tier-1 test over
  devtools-stacks/litellm/* that finds no bare open(POLICY|CONFIG,'w'); (2) model-repair is retired
  (timer disabled, file moved to attic/) and its tier-dead probe is covered by model-guard, proven by
  model-guard handling a forced dead tier in its test; (3) 7 days live with no 'restart reads a short
  model_list' or YAML parse error in the litellm journal."
generated_by: independent-review
proposed_on: 2026-10-03
priority: P0
estimate_h: 1.5
triage: "2026-10-19: acceptance 1 done on installed: one writer plus plan_lock (gateway_store.py, tests/test_single_writer.py) and the second round of fix/policy-writers-lock (merge ca5223fd (archive: «Merge branch 'fix/policy-writers-lock' into ship/batchA»): model-prune's quarantine under the lock, a run lock, plan_lock is an RLock plus the flock; tests/test_policy_writers_take_turns.py). Open: acceptance 2 (retire model-repair: still live, model-repair.timer is enabled on 104) and acceptance 3 (7 days with no short model_list or YAML parse error in the litellm journal, awaiting live proof)"
---

# Five policy writers share no lock

## Why

The lane policy changes many times a day through five independent writers. Two writers in the same minute can lose a deny, a pin or a lift. A reader can also see a half-written file. A whole-file rollback can silently undo another writer's change.

Each writer has a measured reason to exist. The fault is only that they do not take turns.

## Stages

- **s1: one lock, one write.**
  - Add `policy_io.py` beside `model-plan`, holding `with plan_lock(timeout=120): text = read(); …; atomic_write(path, text)`.
  - Use it in all five writers and in `model-prune` and `model-autoroute`.
  - Replace `shutil.copy2` restores with `atomic_write`.
  - Add a tier-1 grep test.
- **s2: retire model-repair.**
  - Check its last 14 days of actions in its journal against model-guard's.
  - Port anything model-guard does not already do: the pin with an expiry.
  - Disable the timer and move the script to `attic/`.
- **s3, optional: one loop.** Run guard, refusals, daily-cap and unpin as stages of one `model-policy` timer that plans once at the end. Do it only if s1 still shows overlapping passes in the journal.

## Out of scope

- Porting these files to free-llm-core: note it in the commit, per the repo split rule.

## Audit 2026-10-26 (PARTLY)

Acceptance 1 done (single writer plus plan_lock, tests/test_single_writer.py, test_policy_writers_take_turns.py) and acceptance 3 measured 2026-10-26: 0 YAML parse or short model_list lines in the litellm journal over 7 days. Remains acceptance 2: model-repair.timer is still enabled on CT 104; retire it (timer off, file to attic/) and cover its dead-tier probe in model-guard.
