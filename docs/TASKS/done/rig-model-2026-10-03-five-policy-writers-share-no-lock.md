
## Triage 2026-10-18 (fix/policy-writers-lock)

- **Acceptance 1, done on `installed`.** `gateway_store.plan_lock` is the one lock; `update_config`, `update_policy`, `write_policy` (three-way merge when a run
  probed in between) and `restore_config` take it, read again under it and install atomically. Every script that writes `config.yaml` or
  `providers.yaml` goes through them: `tests/test_single_writer.py` finds no bare write in `devtools-stacks/`, and no `write_config` caller
  without the lock. `model-bootstrap` was the last one (f6e63117 (archive: «model-bootstrap writes the starter config under the plan lock; test…»)).
- **Still open, done in this branch.** (a) `model-prune` rewrote `quarantine.yaml` (the `keep:` list `prune_guard` reads) non-atomically, with no lock,
  from a copy read before minutes of probing: a `keep:` entry added or a `--restore` made in between was erased. It now goes through
  `gateway_store.update_yaml` under the plan lock, and the config row and the quarantine entry change in one hold of the lock. Two
  `model-prune` runs at once could overwrite each other's strike counters: a run lock `/run/model-prune.lock`. (b) `plan_lock` was re-entrant by
  a process-wide flag, so a second thread of one process walked through it unlocked: it is now an RLock plus the flock. (c) The lock
  order (plan lock first, a store's `<file>.lock` second) is now written down and checked statically.
- **Proof.** `tests/test_policy_writers_take_turns.py`: threads and separate processes writing one policy, one JSON store (guard.json shape) and the
  quarantine all land; a policy writer and a config writer interleaved; the plan lock and a store's lock together do not deadlock; no script asks
  for the plan lock from inside a store's lock.
- **Acceptance 2 (retire `model-repair`) is not done** and is independent of the lock: its writers already go through the store (`request_plan`,
  `copy_config`/`restore_config`), so it can no longer lose another writer's change; retiring it is a decision about its probe, not a lock fix.
- **Acceptance 3** needs seven live days after the install.
- **Known and left:** scripts that `read_json` a store and later `write_json` it (`model-watch`, `model-health`, `oh-model-audit`,
  `model-refusals`, `model-repair`, `litellm-reload`, `quota-replan`, `provider-upstream`) are each the one owner of their file and
  run under a systemd timer (one instance); `model-refusals`, `model-repair`, `litellm-reload`, `quota-replan` also hold a run lock. Not ported to
  free-llm-core here.

## 2026-11-10: acceptance 2 decided, and the writers share one loop

- **model-repair is kept, not retired.** 11-05..09 it re-planned four lanes whose head answered prose to a tool call, while model-guard
  skipped most passes on its budget gate and rated the same head fit: its probe is the one that catches that.
- The writers this task counted (and the five more found since) now run as stages of the core's `model-policy`: one policy write and one
  planner run a pass; see rig-model-2026-10-05-one-policy-loop-on-the-routers-own-features, "Progress 2026-11-10".
