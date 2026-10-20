# Queue hold reasons are English on Зараз

Found while checking the live-review-1 fixes (16fa04a (archive: «panel: evidence for the live-review-1 fixes, phone dark at 360 and…»)). Shot: `docs/TASKS/evidence/rig-panel-2026-10-04-live-review-1-fixes/now_p360_dark.png`.

The queue's "Тримаються — чому" group prints the dispatcher's raw reason, for example "2 rooms already working (limit 2)", "audit mark: a person is needed", "room cef83df6 is in error" and "the rig's own repo: a person starts it". The rest of the page is in Ukrainian.

## Acceptance
- rig-autodispatch writes a reason code next to the text in `last.json`. `rigcore/panel/now.py` turns the code into Ukrainian, using one map kept beside the states vocabulary. An unknown code falls back to the scrubbed text.
- Tier 1 test: every code the dispatcher can emit has a Ukrainian line.
- Tier 3 test: at 390 px, the queue block has no sentence written only in Latin script.

## Outcome (rig, 2026-10-04)

Done, with the live-review-3 fixes (`docs/research/panel-redesign-2026-10-04/live-review-3.md`, must-fix 2).

- rig-autodispatch writes a reason `code` on every held group in `last.json` (`HOLD_CODES`: the first needle found in the sentence
  `project_usable()` / `judge_task()` returned; all 23 sentences have one). The sentence stays as `why`.
- `rigcore/panel/holds.py` is the one dictionary: `HOLD[code] = (Ukrainian line, pattern)`. The numbers in the line (2 of 2 rooms, 8.7 h,
  24 h cool-off) are read out of the dispatcher's own sentence. `now.dispatch_queue` returns each group as `{project, code, category,
  line, raw, count, tasks}`: `raw` is the sentence scrubbed and cut, and the page folds it under the line. A code the table does not know,
  or a group written before the codes, shows the raw text and nothing else.
- Tier 1 (`tests/test_panel_live_review_3.py`): every code the dispatcher writes has a line and every sentence gets its code; the live
  groups of 2026-10-04 get their lines. Tier 3 (`tests/tier3/test_now_page.py`): at 390 px no held reason is written only in Latin.
