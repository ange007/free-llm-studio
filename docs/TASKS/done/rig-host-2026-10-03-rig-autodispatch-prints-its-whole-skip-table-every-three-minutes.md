---
id: rig-host-2026-10-03-rig-autodispatch-prints-its-whole-skip-table-every-three-minutes
project: free-llm
source: measurement
severity: minor
evidence:
  - "109 `journalctl -u rig-autodispatch`, 2026-10-03 19:35 and 19:38: each pass is ~33 lines, 12 of them the per-task `not eligible (12):` table (project, task id, reason), identical but for `dispatched 13.9 h ago` -> `14.0 h ago` and the order of `room(s) de9f914d, 0877cd56, dc8598cc`. The timer is every 3 minutes: ~36k journal lines in 3 days."
  - "The decisions worth keeping every pass are the other lines: mode, last dispatch, lane, budget, lanes in use, projects locked, pool counts, and the refusal or dispatch."
acceptance: "The per-task table is printed only when it changed since the last pass (ignoring ages that tick and the order of a room list) or once an hour, and a hand `--dry-run` always prints it; the dispatch logic is unchanged; tests/test_rig_autodispatch_skip_table_prints_when_it_changes.py passes on 109 and the installed file is md5-equal to the repo; the journal shows a pass with the one-line `same as the last pass` form."
generated_by: claude (host-fixes agent)
proposed_on: 2026-10-03
---

## What changed

`devtools-stacks/host-scripts/rig-autodispatch`: `skip_table_signature()` hashes the table lines after replacing durations (`13.9 h`, `24 h`, `5 min`) with `N` and sorting each run of 8-hex room ids; `skip_table_due()` keeps `{sig, at}` in the existing state file under `skip_table` and says print when the signature changed or an hour has passed. When the table is held back the pass prints `not eligible (N): same as the last pass, ...` so the count is still visible. `force_dry` (`--dry-run`) always prints and never writes the mark.

## Out of scope

Everything that decides what to dispatch (`judge_task`, `project_usable`, ranking, the breaker) is untouched.

## Outcome

Installed on 109: before c8de0b290d10f66d64b5a22f8f7de42a (= origin/main), after 1236928539409c56bbdc12c2c62dce36 (= repo); backup
`/usr/local/bin/rig-autodispatch.bak-skip-table-on-change`. Tier 1 on 109 PASS. See the final report for the journal
evidence after install and which passes reached the table (passes during the VM 105 outage stop earlier at
`refusing: the canvas would not say which agent profile is active`).
