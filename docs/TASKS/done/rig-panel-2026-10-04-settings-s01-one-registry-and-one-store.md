---
id: rig-panel-2026-10-04-settings-s01-one-registry-and-one-store
project: free-llm
source: measurement
severity: important
status: proposed
depends_on: []
evidence:
  - "docs/research/2026-10-04-settings-review.md sections 4.2 (item 7) and 5."
  - "Panel state lives in settings.json plus four best-effort mirrors: /data/panel-settings.json, project-policy.json
    in /var/lib/review-server, the bridge's /data and the canvas hooks dir, and /data/starting-instruction.txt.
    A failed copy is logged and the save still reports success (rigcore/panel/settings.py mirror_*)."
  - "Owner settings are spread over SETTINGS_SCHEMA (review-server:6671), project_policy_schema(), about 135
    os.environ reads in rigcore/common/config.py and rig-autodispatch env reads."
---

# One settings registry in rigcore, one store

## What to do

1. Add `devtools-stacks/rig-core/rigcore/common/settings.py`, using only the standard library. It holds:
   - a `Setting` dataclass: key, kind, default, group, choices, min, max, scope, store, reload,
     confirm_uk, uk/hint_uk/en/hint_en;
   - the `SETTINGS` tuple;
   - `get(key, project=None)`, `values()`, `write(changes, who)` and `undo(key, who)`.

   Kinds and the key table are in section 5 of the research file. No `secret` kind exists.
2. Store everything in `/var/lib/rig/settings.json` on 109:
   - write it atomically, mode 0644;
   - keep a 50-entry `history` of `{at, who, key, was, now}`.
3. Bind-mount the **directory** `/var/lib/rig` read-only:
   - into `oh-telegram` as `/rig`;
   - into `agent-canvas` for `deny-npm-install.py`.

   `litellm-usage-push` carries this file in place of the panel-settings copy.
4. Migrate the current `settings.json` and `project-policy.json` values into the store once. Do this with
   an idempotent patch script under `rig/`.
5. Make `settings_answer()`, `settings_write()` and `project_policy_*` in `rigcore/panel/settings.py`
   project from the registry. `SETTINGS_SCHEMA` in review-server becomes a view of `SETTINGS`.
6. Delete what this replaces:
   - `mirror_settings_to_bridge`;
   - `mirror_project_policy_to_bridge`;
   - `starting_instruction_write`;
   - the readers of the mirrored copies, which use `rigcore.common.settings.get` instead;
   - the mirrored files, after one release.
7. Add the `rig-setting <key>` CLI for shell readers. It prints one value.

## Acceptance

- `grep -rn "panel-settings.json\|starting-instruction.txt" devtools-stacks/` finds no reader or writer,
  except the migration script.
- `project-policy.json` exists only as migrated history. The bridge, rig-autodispatch and the canvas hook
  read the policy from the registry. Prove it by switching pie-js's level on /projects; the bridge's
  `project_policy_all()` returns it within one read and no file copy happens.
- Saving any setting on /settings adds one history entry with the old value. `undo` restores it.
- A test in `tests/` covers that `write()` refuses:
  - an unknown key;
  - an out-of-range number;
  - a choice not in `choices`;

  and that `get()` ignores `os.environ`.
- The page renders the same cards as before, checked by screenshots with digits masked.

## Closed 2026-10-11

Done by d45591cd (archive: «settings: one registry, one store, autodispatch mode and…») (S01): rigcore/common/settings.py is the one table, /var/lib/rig/settings.json the one file; write() validates kind, choice and range and keeps a 50-entry history with undo(); the old mirrors and constants are deleted. Verified at HEAD: no match for panel-settings.json or starting-instruction.txt anywhere under devtools-stacks; tests/test_settings_registry.py and tests/test_settings_s01_s03_install_script.py.
