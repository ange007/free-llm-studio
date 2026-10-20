---
id: rig-i18n-73-the-bridge-speaks-to-the-model-in-ukrainian
project: free-llm
source: measurement
severity: high
evidence:
  - "Census of both repos for Cyrillic text reaching a model, traced call-by-call (not by keyword grep):
    401 files carry Cyrillic in `free-llm`, and the overwhelming majority is category 2 (human-facing
    Telegram/panel/CLI text, correct and deliberate here) or category 3 (source comments, no model ever
    reads them). Neither is a finding."
  - "But `devtools-stacks/oh-telegram/bridge.py` has 26 distinct call sites (~35 string literals) where
    Ukrainian prose is the actual content of a message sent to a room. The path is real and traced, not
    assumed: `inject(key, cid, text)` (L4223) -> `send_message(cid, text)` (L1992) -> `POST
    /conversations/<id>/events` with `{\"role\": \"user\", \"run\": true}` - a user turn in the
    conversation's own history, exactly as if a person had typed it. `set_goal`/`push_goal` ->
    `POST …/goal {\"objective\": …}`; `ask_agent` -> `POST …/ask_agent {\"question\": …}`;
    `start_conversation(text, …)` -> `initial_message.content[0].text` in `POST /conversations`."
  - "Confirmed directly, not only reported by a subagent: `bridge.py:4276-4290` (`batching_hint`, injected
    via `inject()` at L4282) reads in full 'Дрібне зауваження по ходу, роботу не перепиняй: з останніх %d
    команд у терміналі %d були читанням одного файла чи однієї теки за виклик…' - Ukrainian, sent as a
    user-role event, not printed anywhere."
  - "The other 25: `nudge_missing_tests` (4555), `nudge_silent_finish` (4677, via `ask_agent`),
    `nudge_project_notes` (4718), `handoff_ready`/`maybe_auto_handover` (4745, 7750-7762, the whole
    hand-off brief), `rereading` (4801), `goal_after_condense` (4861), `nudge_announced` (4893-4909, three
    variants), `escalate_broken_tools` (4943), `tier_ladder` (5315-5347, three variants),
    `push_unfinished` (5402), `stuck_recover` (5675), `ask_deadlines` (6232), `take_reviews` (6833-6846),
    `nudge_lost_call` (7941), `prep_brief` (8193-8197), `verdict_nudge_once` (9937),
    `maybe_redrive_goal` (11027), `resume_or_push` (11135-11142), and three sites in the conversation
    `handle()` itself (11995, 12438-12472, 12990) - a fresh project's own opening brief."
  - "The correct pattern already exists and is not hard to find - it sits a few functions away from every
    one of the 26 sites. `nudge_language()` (bridge.py:5093) is English, names no language, and shows the
    model the user's own last message as the sample to match; its own docstring records that until
    `rig-i18n-28` it said the wrong thing ('from now on write these in <one named language>') and was
    fixed for exactly this reason. `ASK_TOOL_SPEC`/`OUTCOME_TOOL_SPEC`/`REVIEW_TOOL_SPEC`/
    `CONFLICT_TOOL_SPEC` and `REVIEWER_BRIEF`/`CONFLICT_BRIEF`/`DISPATCH_BRIEF` all already follow it -
    English instruction, explicit 'answer in the language of X' clause. The 26 sites above are the
    exception to a convention the file otherwise keeps."
  - "The publication gate cannot see this class of problem at all. `rig/publish-audit.py`'s `LANGDIR`
    check (L199-218) matches an instruction verb next to a *named* language - it exists precisely to catch
    the old `nudge_language()` bug's shape - and measured now it produces 19 hits against the rig side,
    every one a quotation of that old bug in `log.md`, `setup.md`, or a `docs/TASKS/done/` file, not a
    live instance. None of the 26 sites here trip it, because none of them names a language; they simply
    are one. `grep -c 'Cyrillic\\|u0400' rig/publish-audit.py` is 0 - there is no script-detection check
    anywhere in the publication tooling, only the narrow verb+language-name regex."
  - "Cost is not free-form: `batching_hint`'s own text says the count in the room it fired in - '~62 тисяч
    токенів' per call - and every one of these 26 sites pays the same per-token overhead a weaker model's
    tokenizer gives Cyrillic relative to English, on text whose only job is to steer the next tool call
    correctly. This is the same class of waste `rig-model-*` measurements have flagged before on the
    provider side; here it is self-inflicted, in the one file every room reads before every step."
  - "One participant is genuinely different from the rest and does not obviously belong in the same fix:
    `bridge.py:9556` and `10582` substitute a single Ukrainian phrase ('прогону не зафіксовано' /
    '(не визначено)') into an otherwise-English `REVIEWER_BRIEF`/`CONFLICT_BRIEF` template - a
    placeholder value, not an instruction. Left for the fix to classify, not pre-judged here."
  - "Outside both repos, found while tracing this: the installed slash commands on this machine
    (`~/.claude/commands/rig-scan.md`, `rig-tasks.md`) carry Ukrainian `description:` frontmatter, while
    the checked-in `claude-commands/rig-scan.md`/`rig-tasks.md` are English and roughly twice as long -
    the installed copies are stale forks of an earlier version, not a render of the current one. Not a
    repository defect, but worth a line here since it is the one place this class of text is provably in
    a live model's context today, and whatever install step copies `claude-commands/*.md` onto a machine
    should be checked for why it silently stopped tracking edits."
acceptance: "every one of the 26 traced sites either becomes an English instruction (matching the file's
  own working pattern - `nudge_language()` and the four brief templates) or is deliberately left as-is
  with a one-line reason recorded next to it (rig-canvas-25's `CYR` transliteration table and the
  `(можна кілька)` marker are both examples of a considered exception, not an oversight) - proven by
  re-running the same call-by-call trace this task's evidence used and finding zero untriaged Ukrainian
  strings reachable by `inject`/`send_message`/`set_goal`/`push_goal`/`ask_agent`/`start_conversation`;
  and the two placeholder substitutions at 9556/10582 are explicitly classified (kept as data, or moved
  to English) rather than silently carried over. The stale installed command files are out of scope for
  this task - note only, no fix required here."
generated_by: measurement
---

# The convention is right here in the file; twenty-six call sites just don't follow it

This is not a case of nobody having thought about it. `bridge.py` already carries the fix, several times
over, in the same file: `nudge_language()` is a named, working example of the *correct* pattern (English
instruction, no hardcoded language, model matches the user's own last message), fixed once already
(`rig-i18n-28`) for saying the wrong thing. `REVIEWER_BRIEF`, `CONFLICT_BRIEF`, `DISPATCH_BRIEF` and all
four client-tool specs already follow it. The 26 sites this task lists are everything in the file that
*doesn't* - the bridge's own self-initiated nudges: batching hints, stale-build warnings, missing-test
nudges, the whole hand-off brief, the tier ladder, stuck-recovery, project-notes reminders.

Every one of them is prose written by a person, in that person's language, and then sent as if the model's
own user had typed it. It is not addressed to a person; nothing about the audience changed between the
sites that got fixed and the ones that didn't. The fix is mechanical once decided: translate the
instruction to English, keep any protocol tokens the bridge itself parses back out unchanged (the
`(можна кілька)` marker at `00-defaults.md:79` is the model for how to do that correctly - it is data, not
prose, and stays as-is on purpose, recorded in `log.md:6155`).

## Two things worth deciding before translating, not after

1. Whether the fix belongs in the strings themselves or in one shared wrapper. Given `inject()` already
   centralises delivery ("Everything that speaks for the user … goes through here, so they cannot pile
   onto each other" - its own docstring), a shared `nudge_language()`-style suffix appended once at that
   chokepoint might cost less than editing 35 literals individually - but only if every site's intent
   survives being wrapped rather than rewritten. Read `inject()`'s actual call sites before choosing;
   don't assume the chokepoint is the right layer without checking what each caller actually needs.
2. Whether the publication gate should grow a Cyrillic-reachability check once this is fixed, so a
   regression is caught mechanically rather than by the next person who happens to read `bridge.py` start
   to finish. That question already has its own task
   (`docs/TASKS/proposed/rig-audit-70-the-language-rule-is-a-behaviour-check-in-a-publication-gate.md`) -
   don't duplicate the decision here, just note that this measurement is the concrete case that argument
   was missing.

## What "closed" means

Re-run the trace this task's evidence used (follow `inject`/`send_message`/`set_goal`/`push_goal`/
`ask_agent`/`start_conversation` back to every Ukrainian literal that reaches them) and get zero untriaged
hits. A hit that was looked at and deliberately kept - with a one-line reason next to it, the way
`(можна кілька)` has one - counts as closed. A hit nobody looked at does not.
