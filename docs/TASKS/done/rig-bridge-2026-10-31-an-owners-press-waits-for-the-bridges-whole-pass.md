---
id: rig-bridge-2026-10-31-an-owners-press-waits-for-the-bridges-whole-pass
project: free-llm-studio
status: done
priority: P1
evidence:
  - "2026-10-31 20:30 (CT 109 clock): four merges posted from the panel (/api/decide). Results: cdec7488 merged 20:34, 52af3422 20:38, a5657902 taken 20:40, ced26954 still waiting at 20:42 - one decision per bridge pass, 4-8 min each; the first one an owner presses after a batch waits behind all the others."
  - "The bridge log between them is the whole supervision pass (auto-merge pass 6-20 s, watcher passes, webhook batches): the decision mailbox (`decide.take_reviews` / mailbox pass) is one step of the long loop."
  - "Owner, 2026-10-31: 'the rooms do not react to my actions' - part of it was the refusals (fixed in f52d4937), part is this wait: a press shows nothing for minutes."
acceptance: "An owner's decision (merge, fix, continue, park, overrule) starts within 10 s of the press: the mailbox is served by its own worker (or the loop serves it between every step), decisions of different projects run in parallel and those of one project in order; the card shows 'taken' at once and the result when it lands; a test posts 4 decisions on 2 projects and sees both projects start before either finishes."
---

# An owner's press waits for the bridge's whole pass

The panel answers the press at once, but the bridge takes one decision per pass of its supervision loop, so a batch of presses lands
4-8 minutes apart and the card looks dead meanwhile. Serve the owner's decisions out of band: a worker that waits on the mailbox (inotify or
a short poll), one lane per project (merges of one project stay serial: the squashed merge rebuilds on a moved base anyway), and a card
state 'taken' the moment the worker picks the decision up.

## Outcome (2026-10-31, branch `press-now`)

Measured first: the mailbox already had its own thread since 2026-10-25 (`loop.decisions_loop`), so the wait was not the supervision pass
but that thread carrying the whole folder out one file at a time. The bridge log of 2026-10-31 shows the merges back to back in it:
cdec7488 (pie-js) 20:31:17 -> 20:34:46, 52af3422 (vbb) -> 20:38:31, a5657902 (vbb) -> 20:43:49; the same thread also re-checked ~20
waiting fix notes per pass (20:29:05 -> 20:29:32).

- `rigcore/presses.py` (layer 12): `serve_forever` replaces `decisions_loop`. A 2 s scan (listdir; no inotify in the stdlib) plus a wake
  when a lane ends; each file runs `decide.take_reviews([name])` in its own thread once its keys are free: `room:<cid>` always,
  `project:<p>` for a decision (one project's decisions in press order, by mtime). `LANES` presses at once (env `RIG_PRESS_LANES`, 2),
  notes on one lane of their own; a put-back file waits `RETRY_S` (10 s) unless something new is posted to it.
- Locks: the claim (rename) as before; the merge's tree lease is taken from the lane's own thread, so the automatic merge sees it busy or
  waits as another writer. `mailbox.waiting` no longer puts claimed files back (with concurrent lanes that would have handed a running
  merge to a second lane); `mailbox.recover` does it once at bridge start.
- The card: `panel.decisions.pending` carries `taken`; the deciding reason (`/api/inbox`, `/api/state`, the task page) carries it;
  `cards.js` says «рішення прийнято, rig ще не взяв його… 0:05» before the claim and «зливаю… 0:45» after; the inbox's rig line shows it.

Evidence (CT 109 slots, `rig/slot-test press-now`):
- `tests/test_an_owners_press_is_taken_at_once_2026_10_31.py` (7 tests): 4 decisions on 2 projects, both projects start before either
  finishes, a project's two run in press order and never overlap; the worker wakes on a lane's end (not the 30 s scan); a claimed file is
  taken once and reads `taken`; a press and a note of one room never run at once and a press never queues behind a note; a put-back note
  waits the retry; the real `take_reviews` in a lane holds the tree lease, so the automatic merge's check is busy and its write waits; the
  loop no longer takes decisions.
- The related tier-1 set (28 files incl. test_rigcore_layers, test_user_text_catalogue, test_waits_registry_2026_10_23): 457 passed.
  tier2 `test_panel_batch_5_api.py`: 6 passed. tier3 (press-is-taken, batch-5 pages, refused-action card, inbox, task page): 73 passed.
- `--affected` (baseline f87e9f33): 5577 passed, 2 failed, 3 skipped. `test_modelplan_layers::test_no_module_is_over_the_size_limit`
  (ordering 929 lines) is in the baseline; `test_panel_reads_through_owners::test_the_dispatcher_and_the_bridge_agree_with_the_gate_on_a_waiting_task`
  is order-dependent under xdist (a `waits_for_person` stub) - it passes alone and in one worker beside the new tests (51 passed).
- Not proven live: nothing was installed; the first real batch of presses after the ship is the proof (see "Watch" in docs/OPERATOR.md).
