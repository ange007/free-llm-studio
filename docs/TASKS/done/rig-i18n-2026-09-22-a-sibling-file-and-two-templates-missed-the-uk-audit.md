---
id: rig-i18n-2026-09-22-a-sibling-file-and-two-templates-missed-the-uk-audit
project: free-llm
source: analysis
severity: moderate
evidence:
  - "`devtools-stacks/oh-telegram/goal-watch.py:590-593` builds a conversation's `objective` and posts
    it through `b.set_goal(cid, note)` - a real instruction a model reads, exactly the mechanism
    `rig-i18n-73` fixed - but the text is hardcoded Ukrainian with no `DEFAULT_LANG`/`tr()` gate:
    `\"У плані лишається %d незакритих пунктів...\"`. `goal-watch.py` dynamically loads `bridge.py` as a
    module (goal-watch.py:17-18) but never calls `tr()`/`MSG_EN`/`MSG_UK`; `rig-i18n-73`'s own evidence
    only enumerated call sites inside `bridge.py` itself, so this sibling file was never in scope."
  - "`devtools-stacks/host-scripts/review-server:2867`, inside `DISPATCH_BRIEF` - the template sent to
    every dispatched room on every rig regardless of `DEFAULT_LANG` - names one accepted heading
    spelling as literal Ukrainian: 'under a heading `Потрібно більше даних` / `Need more information`'.
    The same file's `brief_language()` (review-server:2916) is the correct pattern (append a language
    instruction only when `DEFAULT_LANG` is set, otherwise say nothing) sitting a few hundred lines from
    a spot that does not follow it."
  - "`devtools-stacks/openhands-canvas/skills/cross-project-work/SKILL.md:6` (and its duplicate at
    `devtools-stacks/openhands/skills/SKILL.md`) still carries `спільний, залежність, рефактор` etc. in
    its `triggers:` list. Commit `98fbdc0` (archive: «fix: a trigger word lives in the rig's own boilerplate, and…») fixed the identical bug on the English side of this exact
    file (`shared`, `dependency`, `both`, `refactor` were firing on the rig's own English boilerplate)
    and left the Ukrainian equivalents untouched. No proven live misfire today (`DISPATCH_NOTES`/
    `DISPATCH_BRIEF` are English-only), but the corpus is known to carry Ukrainian task-file prose
    (`rig-autodispatch`'s own `WANTS_A_PERSON` comment says so), so it is the same bug class, just not
    yet caught firing."
  - "Separately: `devtools-stacks/host-scripts/oh-apply-config:32` carries a `TRIGGERS` dict with the
    same Ukrainian+English word list, but it is dead code for every skill except `project-selection` -
    the sync loop (`oh-apply-config` ~lines 40-46) only overwrites `project-selection`'s `triggers:`
    line; every other skill name hits a `continue` once a `triggers:` line already exists. Editing that
    dict to fix #3 above would do nothing; the `SKILL.md` files are the real source."
acceptance: "goal-watch.py's redrive note goes through the same DEFAULT_LANG gate bridge.py's messages
  use (either by importing tr()/MSG_EN/MSG_UK, or by moving the string into bridge.py proper and calling
  it from there); DISPATCH_BRIEF's 'need more information' heading is English-only, with the Ukrainian
  spelling only added via brief_language() when DEFAULT_LANG=uk (matching every other room-facing string
  in that file); and cross-project-work's Ukrainian trigger words are re-checked against the same test
  98fbdc0 (archive: «fix: a trigger word lives in the rig's own boilerplate, and…») used (does the word appear in the rig's own English+Ukrainian boilerplate) before being kept
  or dropped."
generated_by: analysis
proposed_on: 2026-09-22
---

# A sibling file and two templates missed the Ukrainian audit

`rig-i18n-73` (closed 2026-09-14, commit `29aa515` (archive: «bridge: a real uk/en language switch, and the live translations…»)) did the real work: gave `bridge.py` a proper
`DEFAULT_LANG`-gated `tr()` system and replaced ~140 hardcoded Ukrainian messages. It was scoped to
`bridge.py` itself, traced call-by-call - correctly, that is how you catch every real site in one file.
What it could not catch is a second file that loads `bridge.py` as a module and posts its own text
through it, or two templates that were never call sites *inside* `bridge.py` at all.

None of the three below is urgent - the DISPATCH_BRIEF heading is a naming inconsistency with no proven
parser depending on it, and the skill triggers have not been caught misfiring - but they are the same bug
class the rig already spent effort fixing once, sitting one file and one commit away from the fix that
was supposed to cover them.

## Fix, in order of how directly a model reads it

1. `goal-watch.py:590-593` - `set_goal()` output is read by the agent as its own objective. This is the
   one with a real, if narrow, blast radius: an operator who sets `DEFAULT_LANG=en` still gets Ukrainian
   redrive prompts.
2. `review-server:2867` - cosmetic today (no parser keys on the Ukrainian spelling specifically), but it
   is the one line in `DISPATCH_BRIEF` that doesn't follow the file's own established pattern.
3. `cross-project-work/SKILL.md` (×2 copies) - re-run `98fbdc0` (archive: «fix: a trigger word lives in the rig's own boilerplate, and…»)'s own test (grep the rig's English *and*
   Ukrainian boilerplate for each trigger word) rather than removing words on suspicion; some may turn
   out fine.

Do not "fix" #3 by editing `oh-apply-config`'s `TRIGGERS` dict - confirmed dead code for this skill name,
would silently change nothing.

## Status (2026-09-22, second pass)

**#1 (goal-watch.py) — done.** `goal-watch.py:590-593`'s inline Ukrainian literal now reads
`b.tr("unclosed_items_note", row.get("objective") or "", chr(10) + chr(10), left)` - reusing the exact
key `maybe_redrive_goal()` (bridge.py:12391) already carries behind the same gate, rather than duplicating
its text outside one. Deployed to the live host (192.168.1.232) at
`/opt/stacks/oh-telegram/data/tools/goal-watch.py` via `rig/.goal-watch-i18n-redrive-note.py` (idempotent,
re-run confirmed no-op); md5 `92cc22bb8a169cf9dd34cd108c062310` on both repo and host. Proof, run inside
the live `oh-telegram` container through the installed `tr()`/`set_goal()` machinery (not by reading
source): with `DEFAULT_LANG=en` the note reads "4 unclosed items remain in the plan (`- [ ]`). The work is
not finished..."; with `DEFAULT_LANG=uk` it reads "У плані лишається 4 незакритих пунктів (`- [ ]`).
Робота не завершена...". Also found: `goal-watch.py` has no repo mirror or bind mount at all (already
tracked separately in `rig-bridge-2026-09-14-goal-watch-py-had-no-repo-mirror-or-bind-mount.md`) - the live
file had to be hand-patched, same as every other `.bak-*` change already sitting next to it.

**#2 (review-server DISPATCH_BRIEF heading) — done.** DISPATCH_BRIEF's `Need more information` heading
(review-server:2867) is now English-only; `brief_language()` (review-server:2915) - the file's own
established DEFAULT_LANG-gated pattern - gains a `heading_note` that adds the Ukrainian spelling
(`Потрібно більше даних`) only when `DEFAULT_LANG` is exactly `uk`, appended ahead of the existing
"write your report in <want>" line. Re-read live before patching (another agent had it open earlier in
this task's own history): md5 `2f80c6eb699d3d999def5b88dde4639a` on `/usr/local/bin/review-server`
(devtools LXC 109, 192.168.1.232), unchanged since that pass - confirmed before this one touched it.
Deployed via `rig/.review-server-dispatch-brief-heading-lang.py` (idempotent, re-run confirmed no-op);
md5 `dce26ce68796b1e6b606ebc33b10171c` on both repo and host after install. Proof, run through the
installed code path (imported the live module directly, DISPATCH_BRIEF % {...} + brief_language(), no
server start): with `DEFAULT_LANG=en` the brief carries "under a heading `Need more information`," and no
Ukrainian text anywhere; with `DEFAULT_LANG=uk` (this rig's own value) the same English heading stays in
the template, and `Потрібно більше даних` appears once, via the added note. `review-server.service`
restarted (`systemctl restart` → `active (running)`), panel answers `HTTP 200` on `:8099` afterward.

**#3 (cross-project-work triggers) — done, both copies.** Re-ran 98fbdc0 (archive: «fix: a trigger word lives in the rig's own boilerplate, and…»)'s own test (does the word appear
in rig boilerplate a *model* actually reads - DISPATCH_NOTES/DISPATCH_BRIEF, bridge.py's `worktree_brief()`
and `project_brief_commission`/`loop_extra_errors` nudges, the workspace skill, the task-file templates -
as opposed to Telegram-operator `say2()` text or review-server's own browser-UI dictionary, neither of
which a model ever sees) against every Ukrainian trigger still in the list, not just the three named above.
Two literal hits, both found in bridge.py text sent straight into a room's own conversation:

| trigger | found in (model-facing) | verdict |
|---|---|---|
| `спільна` | `worktree_shared_folder` ("`%s` - спільна тека проєкту...", sent by `worktree_brief()` with every dispatched room's assignment) + `loop_extra_errors` ("причина зазвичай спільна", sent by `send_message()` as a stuck-loop nudge) | dropped |
| `залежності` | `worktree_vendor_note` ("гілка справді змінює залежності") + `project_brief_commission` ("локальні залежності, що вже написано в репо") - both sent via `send_message()`/`worktree_brief()` | dropped |
| `спільний`, `спільного`, `спільне` | only in review-server's browser-UI dict and bridge.py `say2()` operator messages (human-facing, never in a room's own context) | kept |
| `залежність`, `залежить` | no occurrence found anywhere in the corpus | kept |
| `перетин`, `перетинається`, `використовує`, `використовується`, `хто ще`, `вплив`, `рефактор`, `пакет` | no occurrence found in any rig-generated boilerplate a model reads (only a Telegram-input complexity-classifier word list, human `say2()` text, or the dead `oh-apply-config` `TRIGGERS` dict) | kept |

Both `SKILL.md` copies (`devtools-stacks/openhands-canvas/skills/cross-project-work/` and
`devtools-stacks/openhands/skills/cross-project-work/`) edited identically via
`rig/.cross-project-work-triggers-uk-audit.py` (idempotent, re-run confirmed no-op). Deployed to the live
canvas account on 192.168.1.232 at `/root/.openhands-canvas/skills/cross-project-work/SKILL.md`
(md5 `dcc5258ac003cc0273b72248c5b6ba4c`, matching both repo copies), then `oh-skills-lint` (0 errors) and
`oh-skills-snapshot-patch.py` (the sanctioned refresh step, run rather than edited) to push it into the
GUI-conversation settings snapshot. Proof, read back live from the canvas settings API rather than from
source: the stored `trigger.keywords` array for `cross-project-work` now has 23 entries, starting
`['спільний', 'спільного', 'спільне', 'перетин', ...]`, with `спільна`/`залежності` confirmed absent.
Bridge-dispatched rooms read the skill straight from disk (`oh-skills-snapshot-patch.py`'s own docstring),
already covered by the disk-file update.

**Contradicts the task file's framing:** the evidence block for #3 said "No proven live misfire today
(`DISPATCH_NOTES`/`DISPATCH_BRIEF` are English-only)" - true for those two specifically, but
`bridge.py`'s `worktree_brief()` (sent with *every* dispatched room's assignment, in whichever language
`DEFAULT_LANG` picks) is a third source of always-sent boilerplate that 98fbdc0 (archive: «fix: a trigger word lives in the rig's own boilerplate, and…»)'s own commit message never
lists as checked, and it does carry live misfires: not just the two Ukrainian ones dropped above, but the
English word `dependencies` (kept by 98fbdc0) also appears in that same text (`worktree_vendor_note`:
"branch genuinely changes dependencies"; `project_brief_commission`: "local dependencies") - a plausible
gap in the original fix, left unfixed here since only the Ukrainian side of trigger `cross-project-work`
was in scope for this pass.

Two files remain modified by pre-existing, unrelated executable-bit noise across the tree (mode
100755→100644 on ~116 files, present before this session started) - not touched or committed here.
