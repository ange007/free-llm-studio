# Merge gate and review loop: the plan after two independent reviews (2026-11-03)

Inputs: 2026-11-03-merge-gate-review-independent-review.md (Opus) and 2026-11-03-merge-gate-review-second-review.md (Fable). Operator-verified:
the efi breaker trip at 21:14 UTC was false (base-failures.json: base-before da509fb3 re-measured red on the same pack-smoke id, `was: green`;
9 of 16 efi base heads red on that one test) - reset by the operator 21:4x UTC; room 1d29941e was reset 10 times today for its own
docs/TASKS/room-notes-s3.md (`gate/rounds.own_doc` matches only files named after the task).

Steps (each replayed from recorded data in a test before install; each names its own switch):

| # | change | metric today -> target | replay |
|---|---|---|---|
| 1 | breaker re-measures a red `after` once; trips only when the same new id repeats | false trips -> 0 | today's efi entries |
| 2 | round guard: one reset per (room, reason set); a repeat keeps the snapshot and goes into the next review brief | repeat resets 80/192 -> 0; resets/day 24 -> < 5 | the 192 recorded resets |
| 3 | guard scope = own-over-base minus best's own; docs/TASKS, docs/plans (incl. room notes) and hygiene junk never scope | outside resets 114/161 -> 0; the 43 test resets still reset | the 161 outside resets |
| 4 | gate recomputed on read; inbox reads merge_code; BLOCKED only for a non-done outcome | stale refusals 1 -> 0 | 49 blocked + 297 published records |
| 5 | review starts only on a head whose suite is green too | rounds on red suites 90/587 -> < 10 | the 587 rounds |
| 6 | reviewer room = model-selection S3 fit set, exclude author, min bar (after S2/S3) | weak rounds 217 -> < 20; 158 -> ~65 min to merge | recorded picks |
| 7 | delete the weak-round machinery after 6 holds 7 d | ~400 lines | reviewstrength tests |
| 8 | breaker measures the gate's suite set, after 1 | missed base breaks 2 -> 0 | 11-01 efi head |

Corrections kept from the second review: lost source lines per reset median 2 (not 168); stale refusals 1 (0061c36f); done-but-red 31.
Lifecycle A stays: it does not cause the reset loop, the guard does (steps 2-3).
