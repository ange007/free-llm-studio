---
id: rig-panel-2026-09-24-a-rooms-ending-decisions-exist-only-as-telegram-buttons
project: free-llm-studio
source: audit
severity: major
depends_on:
  - rig-bridge-2026-09-24-the-bridge-does-no-room-work-without-a-bot-token
evidence:
  - "`bridge.py` `send_card()` at 6467fc9 (archive: «fix: a room ends with a card the owner can open»): `chat, thread = conv_target(cid)`, and `if chat is None: ...
    return False` comes before `card_update()`. With no allowed or paired chat, `main_chat()` is None, so no
    card record is written. `drive_cards()` only acts on recorded cards, so no preview is built either."
  - "`goal-watch.py` sets `merge_asked` only when `b.ask_merge()` returns true, so without a chat it
    re-runs `diff_smells`, `review_minors`, `merge_allowed` and the card on every 5-minute pass, for ever."
  - "Telegram-only actions on the verdict and merge cards (callback handlers ~15669-15980): `rvskip:`
    ('allow merge anyway' - sets `review_ok` and `review_overruled`), `rvfix:` (give the defects back),
    `rvtask:` (findings into a separate task, `findings_task()`), `rvmin:` and `/fix` (minor items and diff
    signs back to the room), `cfapply:`/`cfreject:` (conflict proposal), `pvup:` (preview again),
    `resend_card()`."
  - "What the panel shows of the same state: `item_of()` carries `review_note` as `verdict` and
    `review_ok`. review-server contains no reference to `merge_smells`, `review_findings`, `conflicts`,
    `review_overruled`, the card or its preview (grep, 6467fc9 (archive: «fix: a room ends with a card the owner can open»))."
  - "In progress elsewhere on 2026-09-24: another agent is moving the room-ending card and the merge actions
    into the panel. This file records what the no-Telegram case needs from that work, so the two can be
    checked against each other."
acceptance: "With no Telegram configured, for a room whose plan closed on a non-empty branch: (1) the panel
  (task modal and review page) shows the card the Telegram chat would have received - verdict, findings,
  review minor items, diff signs, gate state and reason, run line, merge target, preview URL and state,
  conflict proposal diff if any; (2) each of these actions exists on the panel and shows its result:
  merge, keep branch, independent reviewer, give defects back, allow merge anyway (recorded as overruled,
  visibly), findings to a separate task, send minor items, apply conflict, reject conflict, preview again,
  resend; (3) the card is recorded (`cards/<cid>.json`) whether or not a chat exists, so the preview is
  built and expired on the same rules; (4) `goal-watch` asks once per `merge_ask_key`, not every pass;
  (5) with Telegram configured, a decision taken in either place closes the card in the other."
generated_by: claude-opus-5.5
proposed_on: 2026-09-24
priority: P2
estimate_h: 2
triage: "narrowed: conflict apply/reject (bridge.py:8935 cfapply:/cfreject:) and 'resend the card' still Telegram-only (2026-10-13)"
status: done
outcome: "The panel carries the ending decisions without Telegram: devtools-stacks/rig-core/rigcore/panel/decisions.py and ending.py; landed in 966cec7e (rigcore: the bridge, rooms, reviews and merges). Earlier triage docs/research/triage-2026-10-13/panel-review-gate.md also said done. Triage 2026-11-02."
---

# A room's ending decisions exist only as Telegram buttons

The card a room ends with is the one message the owner acts on. It is only a Telegram message. The panel
has the verdict's text and a merge/park pair, and the pair goes through a loop that does not run without a
token (see the dependency).

## Shape: a room-actions view built on what the panel has

- **Where**: the task detail modal (`/api/dash/task`) and the review page (`/?cid=`). Both already render
  `gateBits()`, and the Rooms row already offers review. Add a "card" section fed by the card record and the
  goal record. No new page.
- **Record first, send second**: `send_card()` writes `cards/<cid>.json` (kind, text, keyboard as
  data, head, state `open`) before, and independently of, the Telegram send. The card's `msg` then becomes
  a delivery detail, like `delivered` in the notices inbox.
- **Actions**: one `POST /api/dash/room action=<name>` per button, each running the same bridge function the
  Telegram callback runs, in the tokenless loop. It returns the function's own result (`merge_failure_text`,
  `findings_task` id, the preview state) for the page to show. Refusals keep their reasons: the gate still
  decides a merge.
- **Overrides are visible**: an "allow merge anyway" is shown on the card and in the Rooms row afterwards,
  as the goal record already keeps it (`review_overruled`).

Related: `docs/telegram-dependency-audit.md` (gap 3).

## Status 2026-09-24 - mostly covered by d0724a9 (archive) (`rig/.the-panel-is-where-a-card-lives.py`), not closed

Covered, measured on LXC 109 with Telegram switched off (`data/telegram.off`) on throwaway room d0c0ffee:

- (3) `send_card()` writes `cards/<cid>.json` whether or not a chat exists (`sent: false`, card
  `state: open`); drive_cards ran the merge check for it.
- (1), review page only: `GET /api/card` + a card section above the comments showing kind, merge target,
  run line, gate and reason, verdict (with "перекрито" when overruled), findings, diff signs, preview URL /
  build errors / state with expiry, merge check, outcome, teardown and every note (with "лише тут" for the
  ones Telegram did not take). Rendered in a browser: "ворота: відкриті - …", "результат: злито · 22:25 UTC
  · panel", "дерево кімнати: removed by the app host …".
- (2) buttons for merge, keep branch, independent reviewer, give defects back, allow merge anyway, findings
  to a separate task, send minor items, preview again - all through `POST /api/decide` -> `card_act()`, the
  function the Telegram buttons (`mrg nomrg revsub rvfix rvskip rvtask rvmin pvup`) now call as well; the
  page waits for `reviews/<cid>.decision.result` and shows it. Measured: a merge refused ("основна тека
  components/pilot-teardown має незакомічені зміни: ?? stray-note.txt …") and then merged (master 2ef7ba4).
- (4) `send_card()` now returns true with no chat, so goal-watch's `merge_asked` sticks per key.

Not covered: the task detail modal (`/api/dash/task`) shows no card; review minor items are shown only as
findings, not as their own list; apply / reject a conflict proposal (`cfapply:`/`cfreject:`) and "resend
the card" have no panel button; (5) a decision taken in the panel updates the record but does not strip or
edit the Telegram card's buttons (a later press on them runs `card_act()` again and answers from the
branch's state, e.g. "уже було злито раніше").

## Triage note (2026-10-13)

Scope narrowed by the verifier (2026-10-13): card_act covers merge, park, overrule, fix, task, minors, reviewer, preview and automerge_stop. Open: applying or rejecting a conflict proposal is still Telegram-only (bridge.py:8935 `cfapply:`/`cfreject:`, no card_act action, nothing in task.html), and 'resend the card' has no panel action. On a rig without Telegram a conflict proposal can never be applied.
