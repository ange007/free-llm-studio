---
id: rig-prompts-2026-10-04-review-prompts-disagree-on-what-a-finding-is
project: free-llm
source: independent-review
severity: moderate
depends_on: []
evidence:
  - "rigcore/review/brief.py:24-26 tells the agent reviewer that findings outside the diff 'are not findings and
    are discarded'. Since 1191b2a (archive: «fix: a review whose findings all point at unchanged lines does not…»), land_review_round keeps unanchored blocker/major findings when nothing else is
    left (reviewer.py:957-959), because 'caller not updated' points at an unchanged line. The brief now tells the
    reviewer not to raise exactly that finding."
  - "brief.py:24 writes the finding format as `blocker|major | file:line | what is wrong -> exact fix`, with the
    field separator as 'or'. findings.parse_findings (findings.py:180-190) splits on '|', so a literal copy
    gives severity=blocker, where='major'."
  - "Three finding vocabularies: the agent brief says blocker|major; REVIEW_TOOL_SPEC (reviewer.py:519) allows
    minor and says `where` may be 'the file alone'; STATIC_REVIEW_SYSTEM (static.py:193-206) allows
    minor|nit and 'file or file:line', has no cap of 5 and no `diagnosis`. anchors.filter_findings drops minor,
    nit and bare files."
  - "ARBITER_SYSTEM (arbiter.py:43-50) asks the model to 'quote what you were given'. apply_arbiter_rulings
    (:23-42) matches the quote back by loose containment, so a paraphrase drops nothing or the wrong finding. The
    'room's claim' is outcome_note, one or two sentences."
  - "reviewer_scope_note and reviewer_duty_note (89 Ukrainian words about PROJECT-BRIEF.md) are appended to
    every English review brief (reviewer.py:294-306), whether or not the diff touches that file."
  - "Baseline (rig-bridge-2026-10-03-the-reviewer-is-the-authors-model): 66% of rounds reject, 5 of 81 rejections
    followed by ok."
acceptance: "(1) The agent brief, the tool description and the static prompt state one finding rule: severity
  blocker|major, where = path:line, at most 5, a missing caller change named at the caller's line (grep test over
  the three texts); (2) a tier-1 test feeds the literal example line of the brief to parse_findings and gets
  where = a path:line; (3) the arbiter answers by finding id and the test shows a paraphrased `why` still
  dismisses the right finding; (4) the PROJECT-BRIEF line appears only in briefs for diffs that touch it; (5) over
  the next 15 review rounds, dropped_unanchored per round and rejection-then-ok are reported against the
  baseline."
generated_by: independent-review
proposed_on: 2026-10-04
---

# The review prompts disagree on what a finding is

## Why

Three reviewer texts give three rules for a finding, and the code applies a fourth. A weak reviewer that follows its brief either suppresses the defect the code now wants, or writes the example format literally and loses the location.

The arbiter is asked to quote back, and a loose string match then decides which finding it meant.

## Stages (one slice)

- **Agent reviewer.** `REVIEW_BRIEF` per `docs/research/2026-10-04-model-instructions-by-role.md` R5:
  - DONE is the stage's `check:` when present, else the acceptance;
  - say how to read a large file with `sed -n`;
  - `verdict_as_text` in English.
- **Tool.** `submit_review_v2`: severity enum blocker|major, and `where` is "path:line". Keep reading v1.
- **Static.** `STATIC_REVIEW_SYSTEM` per R6.
- **Arbiter.** R7: findings get ids `F1..Fn` in the prompt, and rulings are matched by id.
- **PROJECT-BRIEF note.** One English line, only when the diff touches `PROJECT-BRIEF.md`.

## Out of scope

- Reviewer independence by served model, and stage s3 (a repeated finding goes to the arbiter once, then escalates): `rig-bridge-2026-10-03-the-reviewer-is-the-authors-model`. That task's s3 is still open; do it with the arbiter change here.
- The reviewer's prefix and profile: `rig-prompts-2026-10-04-bridge-made-rooms-skip-the-worker-and-reviewer-profiles`.

## Outcome (2026-10-04): built and tested, not installed

Moved to `done/` on the owner's instruction; acceptance (1)-(4) are met by tests, (5) counts the next 15 review
rounds after the install (steps in `rig-prompts-2026-10-04-a-fix-round-forgets-the-task-and-restates-old-fixes`,
Outcome). Stage s3 of `rig-bridge-2026-10-03-the-reviewer-is-the-authors-model` (a repeated finding goes to the
arbiter once, then escalates) is not part of this change and stays open there.

**What changed.**
- One rule, `review.brief.FINDING_RULE`: a defect (wrong behaviour, broken caller, missing test for new
  behaviour, red check); severity blocker or major; `where` = path:line inside the diff, or the caller's
  path:line the diff should have changed; `what` = what is wrong -> the exact fix; style is not a finding; at
  most 5. The agent brief (R5, 196 words; was 179 + an 89-word Ukrainian PROJECT-BRIEF note on every review),
  the static prompt (R6, 156 words; was 128 with minor/nit and "file or file:line") and the tool state it.
- `submit_review_v2`: severity enum blocker|major, `where` required as path:line; `REVIEW_TOOL_NAMES` reads v1.
- The text form uses a concrete example line (`major | src/cart/total.ts:42 | ... -> ...`), and
  `parse_findings` drops a second severity word, so the old `blocker|major | f:3 | x` copy still gives
  `where="f:3"`.
- DONE for the reviewer is the stage's `check:` when present, and step 2 reports the check's own state
  (`brief.check_result`); big files are read with `sed -n 'A,Bp' FILE`; `verdict_as_text` and the retry nudge
  are English and name v2.
- Arbiter (R7, 61 words; was 81): findings are listed as `F1 [major] path:line - what`, rulings are matched by
  id only (`finding_ids`), a ruling with no known id dismisses nothing, and the card gets the finding text back
  (`label_rulings`). The static reviewer may answer `diagnosis`.
- The PROJECT-BRIEF line is one English sentence, only when the diff touches that file (`changed_file_paths`).

**Tests:** `tests/test_one_definition_of_a_finding.py` (8), plus `test_review_that_converges.py` and the
review-tool canary updated to ids and v2. Pre-fix code: 8 of 8 fail.
