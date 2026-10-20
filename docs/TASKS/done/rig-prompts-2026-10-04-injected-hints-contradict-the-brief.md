---
id: rig-prompts-2026-10-04-injected-hints-contradict-the-brief
project: free-llm
source: independent-review
severity: major
depends_on: []
evidence:
  - "i18n.py:165-169 loop_body_bad_args: 'for `run_tests` that is `app` and `filter`, without `timeout` or anything
    else of your own'. That drops `worktree`, which skill rule 16 and worktree_test_key_note (git.py:685: 'Without
    the key ... I don't count it') require."
  - "stale_build and missing_tests (i18n.py:59-70) name `serverkit_run_npm_script` and `serverkit_run_tests
    <project>`. In single-MCP worker rooms the tools are run_*, the field is `app`, and no worktree is given."
  - "ladder_to_code (i18n.py:125-130): 'Do not start the implementation yourself: ask me one question ... and
    wait.' Worker profiles stand on the `plan` lane (live llm_profile_ref: plan), so tier_ladder
    (handover.py:30-85) fires on panel rooms. Panel rooms have no ask tool and the brief says 'Nobody answers
    questions'. 6 rooms of the 91 newest got it, and 5 of them ended the turn right after."
  - "ladder_save_plan asks to 'duplicate the same items in task_tracker'. Worker profiles have no task_tracker.
    ladder_to_review switches a worker to the `review` lane to review itself, one step before the independent
    reviewer. loop_tail says 'If you don't see a way forward - ask me'. loop_body_empty, loop_body_same_output and
    loop_extra_variations say 'read the whole file', which big-read-guard refuses over 400 lines. batch_hint quotes
    'around 62 thousand tokens' per call; the prefix is now 12-20k with a 45k condenser."
  - "All bridge hints are Ukrainian on this rig (DEFAULT_LANG=uk; tr() picks MSG_UK) and reach rooms whose
    brief, skill, suffix and tool descriptions are English. Some hard-code a gender: 'Ти заявила'
    (reviewer.py:441), 'Ти написав', 'де стала'. done/rig-i18n-73 routed the hints through the language setting;
    it did not separate model-facing from person-facing text."
  - "Same-cycle conflicts: on a `finished` poll nudge_announced runs (bridge.py:10218-10222) and then the cascade
    (10288-10341), where tier_ladder can inject the opposite order. inject() has a 120 s cooldown, but loop
    advice and the commit guard use send_message directly (3529, 3558, 3639, 3651), silent_finish uses
    ask_agent, and push_unfinished's result is not assigned to `acted` (10306)."
  - "Counts in the 91 newest rooms: rereading 36 messages in 17 rooms, no_tool_call_stopped 36 in 22, reply_cut_off
    18 in 15, tools_rejected_schema 9 in 8, batch_hint 8 in 8, lost_tool_call 5 in 4."
acceptance: "(1) Model-facing hint text is English and one key set (person-facing notices keep DEFAULT_LANG);
  a ratchet test fails on Cyrillic in any string passed to inject/send_message/set_goal/ask_agent for a room;
  (2) a tier-1 test checks every hint against the skill: every ServerKit call it shows has `app` and
  `worktree`, names a tool in the room's profile, and no hint says 'ask', 'wait' or 'read the whole file';
  (3) tier_ladder, project_notes and the ladder texts do not fire for a conversation tagged
  source=panel-dispatch; (4) at most one model-facing message per room per poll cycle, through one function
  (test); (5) over the next 10 worker rooms, 0 rooms end the turn within 2 events after a bridge hint
  (baseline: 5 of 6 after ladder_to_code)."
generated_by: independent-review
proposed_on: 2026-10-04
---

# Injected hints contradict the brief

## Why

The hints name real failures, but seven of them give an order the brief, a hook or the room's tools contradict. They arrive in a second language, and two can land in one cycle with opposite orders.

For a weak model, a late user turn outranks the system prompt, so a wrong hint undoes a right rule.

## Stages (one slice)

- **Rewrite** the model-facing keys in English (`docs/research/2026-10-04-model-instructions-by-role.md` R11). Keep `MSG_UK` only for the person-facing `*_op`, stall, lane and Telegram keys.
- **Gate by room kind.** Panel-dispatched rooms get no `tier_ladder` (all three steps) and no `project_notes`. The plan-lane auto-switch is the "plan → code switch" the 10-03 review §9 asked to delete. Delete it for panel rooms now.
- **One door.**
  - Every model-facing message, including loop advice, commit guard, `ask_agent` and goal re-sets, goes through `room.inject` with its cooldown.
  - The `finished` cascade stops after the first message sent.
  - `push_unfinished` returns whether it acted.
- **Test.** Assert the skill-agreement rules in acceptance (2) over `MSG_EN`.

## Out of scope

- The fix-round text and the git commands in it: `rig-prompts-2026-10-04-fix-texts-order-git-writes-the-hook-refuses` and `rig-prompts-2026-10-04-a-fix-round-forgets-the-task-and-restates-old-fixes`.
- The person-facing message catalogue: `rig-core-2026-09-30-user-facing-text-is-hardcoded-ukrainian`. This task only splits the model-facing keys out of it.

## Outcome (2026-10-04): built and tested, not installed

Moved to `done/` on the owner's instruction; acceptance (1)-(4) are met by tests, (5) counts the next 10 worker
rooms after the install (steps in `rig-prompts-2026-10-04-a-fix-round-forgets-the-task-and-restates-old-fixes`,
Outcome).

**What changed.**
- `i18n.MODEL_KEYS` (68 keys): what the bridge says to a model is English whatever DEFAULT_LANG is; those keys
  have no `MSG_UK` entry (96 -> 26 Ukrainian keys: the person-facing `*_op`, stall, lane and Telegram keys and
  the chat-room frames stay). Rewritten per R11; the model-facing hints are 1,395 English words (were 2,167
  English / 1,764 Ukrainian), e.g. `batch_hint` 83 uk -> 34 en, `rereading_files` 78 -> 30,
  `no_tool_call_stopped` 45 -> 15, `silent_finish` 52 -> 14. No gendered forms.
- Every ServerKit call a hint shows carries `app` and `worktree` (`stale_build`, `missing_tests` get the room's
  app and key from the bridge); `loop_body_bad_args` keeps `worktree`; no "read the whole file"; `loop_tail` ends
  with `submit_task_outcome_v2 state=blocked` instead of "ask me".
- Gated by room kind: `tier_ladder` (all three steps) and `project_notes` never act on a panel task's room or its
  heirs (`room.is_panel_room`). The ladder still serves a person's Telegram room.
- One door: `room.inject(key, cid, text, via=None)` is the only sender of model-facing hints, with its cool-down
  kept per room as well as per binding; loop advice (`stuck_recover`), the commit guard and the silent-finish
  question (`via=ask_agent`) go through it; a fix-round goal marks the cycle (`mark_spoken`); the `finished`
  cascade stays quiet after `nudge_announced` spoke; `push_unfinished` returns whether it acted.

**Tests:** `tests/test_hints_agree_with_the_brief.py` (9): model keys English under `lang=uk` while a person's
key stays Ukrainian; every `run_*(...)` a hint shows is a real tool with `app` and `worktree`; no ask/wait/whole
file outside the chat-only ladder keys; ladder and map notes refused for a panel room; a second hint in a cycle
refused (message and `via`); the cascade and `push_unfinished`; no `send_message` in the three senders; the
rewritten model texts hold no Ukrainian; a ratchet (`tests/model-text-cyrillic-ratchet.json`) over every function
that sends to a room - Cyrillic literals outside person-facing calls may only fall (160 now, mostly the person's
Telegram `handle`/`card_act`/`handle_callback` text). Pre-fix code: 9 of 9 fail.
