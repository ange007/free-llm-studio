---
id: rig-ship-2026-10-19-lock-journal-parity-and-a-real-rollback
project: free-llm
source: independent-review
severity: major
priority: P1
estimate_h: 4
depends_on: []
evidence:
  - "Opus review of docs/research/2026-10-19-ship-from-the-panel-design.md, 2026-10-19 (the panel-ship feature itself was dropped by the owner the
    same day; these findings stand for the operator's own ships):"
  - "rig-ship has no lock, no run journal and no pre-flight health check; two ships at once are possible."
  - "`rig-ship installed --from installed --dry-run` takes the empty-diff `record_only` path and never reads a host, so it cannot show live drift;
    there is no real parity mode (md5 of every table target vs `installed`)."
  - "After a VERIFY failure only files in the NEXT diff are drift-checked: a sibling candidate that does not touch the failed ship's files ships
    green and moves `installed` while hosts keep unrecorded files."
  - "Exit 4 can happen after writes (VERIFY live_md5s and `git branch -f installed` are not tolerant), and record-step failures (push, reset, bundle)
    still exit 0."
  - "A rollback by `git revert <tip>` reverts only the tip of a multi-commit ship; a file the failed ship created becomes a deletion that rig-ship
    refuses; table rows the ship added are not undone."
  - "The record step's `git reset --mixed installed` in the main checkout moves whatever branch is checked out there."
  - "If WSL dies mid-ship, rig-autodispatch.timer stays stopped (the finally never runs)."
  - "script_rollback recomputes the date, so a write and a rollback across midnight `rm -f` the live files instead of restoring them."
acceptance: "(1) An flock lock and a journal on the operator machine (begin/end per host). (2) `--parity`: md5 of every table target against
  `installed`, reported. (3) Exit codes and a `--json` phase output that say exactly how far a ship got; record() returns a status. (4) The record
  step refuses unless the main checkout HEAD is the old `installed` and there is no index.lock. (5) The autodispatch timer stop is journaled with a
  dead-man restart on CT 109. (6) A documented rollback: a commit with tree = installed^{tree} and parent = the failed sha, shipped with --from
  <failed sha> from the journal; created files listed for manual removal. (7) script_rollback takes the write's date. Tests for each."
generated_by: operator
proposed_on: 2026-10-19
status: done
outcome: "all seven acceptance items built on branch fix/rig-ship-hardening (not merged, not shipped; rig-ship was only run with --parity, once,
  against the live hosts). (1) rig/rigship_journal.py ShipLock (flock) + Journal (fsynced JSONL, begin/phase/host_begin/host_end/timer/end) and
  rig-ship run_mode/recover_stale: a dead ship is named, its timer restarted, its entry closed. (2) rig-ship --parity (parity_targets, parity).
  (3) exit codes 0-8 (rigship_journal.EXIT_TEXT), --json phase lines + a result line, record() returns a per-step status table (record_failures,
  finish_record), VERIFY's host read-back no longer exits 4 after writes. (4) record_refusal: HEAD must be the old installed, detached, no
  index.lock; checked before any host is written and again in record(). (5) script_timer_stop/script_timer_start: a transient systemd dead-man
  (30 min) armed before the timer is stopped, cancelled by a clean start, journaled. (6) rig-ship --rollback builds the commit (tree =
  installed^{tree}, parent = failed sha), lists the files the failed ship created from the journal, and a rollback ship accepts the deletion of
  exactly those files once they are gone (settle_created); documented in docs/OPERATOR.md under 'rig-ship: one command to install a commit'.
  (7) script_write prints STAMP <date>; script_rollback(sha, writes, date, created) takes it. Extra: after a failed ship pending_ships /
  pending_check drift-check every file it began to write (also on the record-only path). The guard (rig/guard-committed) now also hashes the
  helper module, because rig-ship imports it. Tests: tests/test_rig_ship_hardening.py (60), plus changes in test_rig_ship.py and
  test_operator_tools_run_committed_code.py. Known limits: a failed ship from before the journal has no created-files list; SIGKILL and a WSL
  crash are covered by the dead-man (30 min) and the stale-entry recovery, not by a finally; a partly failed record step is finished by hand
  (re-running rig-ship reads installed as already moved). Review round 1 (same day), all fixed with behaviour tests in
  tests/test_rig_ship_review_fixes.py: a rollback needs no journal (its tree equals installed's); a created new-target file is expected absent
  when the commit's table does not map it; the dead-man is re-armed per host and before litellm-reload; a dead ship's timer is started only while
  its dead-man waits, and --close-stale closes a dead entry by hand; --rollback prints the git revert that follows the merge of installed; a
  failed daemon-reload fails the ship and the write rollback's result is printed; --json covers exit 5 and the recovery refusal; a torn journal
  line no longer eats the next entry; the helper is executed from the HEAD blob, python runs isolated (-I, re-exec) so a planted rig/json.py is
  never imported; a standalone clone's refusal names its cause and fix. Limit that stays: rig-ship's own source is read by python before the
  guard hashes the file, so a swap in that gap is not caught (it is for the helper)."
---

# rig-ship: a lock, a journal, a parity check and a real rollback

rig-ship can run twice at once, cannot show whether the hosts still match the installed line, and has no rollback that actually restores a
failed multi-commit ship. Its exit codes do not say how far a ship got.
