# A decision (merge, send back, overrule) shows no lasting state while the rig carries it out

The owner reported on 2026-10-04: "при спробі «злиття» нічого не змінюється візуально".

Live code at 12f115d (archive: «docs: independent review of the gateway no-stall design (P1-P4)») works like this:
- `review.js` `decide()` asks to confirm, posts `/api/decide`, and shows a 2-second toast «рішення передано».
- `waitDecision()` then polls `/api/decide/result` every 3 s for up to 5 min, toasts the outcome and reloads the page.
- Between the first toast and the outcome, nothing on the page changes. The buttons stay live, the checklist still says «не злито», and nothing says "merging".
- The merge runs in the bridge and can take minutes: the gate, the validate run, the push. To the owner the click looks lost, so they click again or leave.

A related confusion: the design mockups in `docs/research/panel-redesign-2026-10-04/` (variant-a..d, `shared/theme.js`) answer every button with «макет: …». The live panel is at http://192.168.1.232:8099/ and never shows that. Each mockup page should say plainly at the top that it is a mockup and link to the live panel.

## Acceptance
- After a confirmed decision, the decision row is replaced by a lasting status line until the result arrives, for example «зливаю… 0:45 · перевірка гілки». The buttons are disabled with that reason. The page keeps the status line across a reload: it reads the pending decision from `/api/decide/result`, not from page memory.
- `states.py` gets a transient state for "a decision is being carried out". Зараз, Потребує мене and Проєкти show the task in that state, so all four pages agree.
- The outcome is shown in place: merged (with the commit, and the task moves to closed) or refused (with the reason in Ukrainian and the decision row back). A toast alone is not enough.
- A timeout after 5 min says so in place and offers "check again". The decision is not shown as lost.
- Tier 3 on a stubbed slow `/api/decide/result`: the status line appears at once, survives a reload, and resolves to merged and to refused. Run at desk, 390 and 360.
- The mockup pages carry a "макет, не панель" banner with the live link.

## Outcome (rig, 2026-10-04, panel batch 5)

Done, except the stage after the clock (see `rig-panel-2026-10-04-the-decision-row-names-no-stage.md`).

- `rigcore/panel/decisions.py` is the one reader: a `reviews/<cid>.decision.json` that is still there IS the decision being carried out (the bridge
  removes it after it writes `<cid>.decision.result`). `/api/decide/result` answers `{result, pending}`; `pending` carries the action, the age and
  `slow` (five minutes). A second click on a room that has one is refused by `/api/decide`, a stuck one (slow) may be replaced.
- `states.py` has the transient state `deciding` (next actor: the rig). `inbox_answer`, `projects_answer`, `now_answer` and `taskpage` take the pending
  decisions, so Зараз, Потребує мене (not a card any more: a line of the rig's own), Проєкти and the task page say the same. The words are
  `cards.js`'s (`dc_<action>`, `tr_deciding`): «зливаю… 0:45».
- `review.js`: the status row replaces the decision row at once, the buttons are disabled with the reason, a reload keeps it (read from the server),
  the outcome replaces it in place (merged: the bridge's own text with the commit; refused: why, and the buttons are back), and five minutes say so
  with «перевірити знову». The old `waitDecision` and its toast-only ending are deleted.
- The mockup pages carry the «макет, не панель» banner with the live link (`shared/theme.js`).
- Tests: `tests/test_panel_batch_5.py` (tier 1), `tests/tier2/test_panel_batch_5_api.py` (the lifecycle through the API), `tests/tier3/test_panel_batch_5_pages.py`
  (a stubbed slow `/api/decide/result` at desk, 390 and 360: at once, survives a reload, resolves to merged and to refused, slow says so).
