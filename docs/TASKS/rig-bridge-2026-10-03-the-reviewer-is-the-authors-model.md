---
id: rig-bridge-2026-10-03-the-reviewer-is-the-authors-model
project: free-llm-studio
source: independent-review
severity: important
depends_on: [rig-bridge-2026-10-03-goal-watch-writes-back-a-stale-record]
evidence:
  - "Review rounds since 09-16 (58 goal records with review_rounds_history, which keeps the last 5):
    122 rounds, changes 65, diagnosis 16, no_verdict 16, ok 25. 5 of 81 rejections were followed by an ok
    in the next round. 0 of the 39 rooms rejected at least once were merged."
  - "Reviewer lanes by round: review-static 68, review 38, reasoning 16. Live review-static is headed by
    nvidia_nim/poolside/laguna-xs-2.1, unrated in the catalogue. Live review, code and reasoning are the
    same chain (openrouter/free head, nemotron-3-super fb1). In 7 days the review lane was served 57% by
    nemotron-3-super, which also served 48-61% of the worker lanes."
  - "next_review_lane (rigcore/review/static.py:153-181) compares a leading-letters family regex of lane
    names. It skips the check when either side is unknown (:175) and relaxes it once lanes run out
    (:178-180). review_models stores lane names, not served models (reviewer.py:951)."
  - "REVIEWER_BRIEF (bridge.py:6347) is about 885 words with 10 checks, including provenance and
    database-provenance rules. The reviewer gets the objective cut to 1,500 chars (reviewer.py:296), not
    the task file's acceptance line."
acceptance: "Over the next 15 reviewed rooms: (1) no round's served reviewer model (spend log for the
  reviewer conversation) equals the worker's dominant served model; (2) every finding names a file:line
  inside the diff, or it is dropped by the parser and counted; (3) the share of rejections followed by
  ok-or-merged within two rounds is 30% or more (baseline 6%). Proven by goal records with
  review_rounds_history and a spend-log join, with the query in the outcome section."
generated_by: independent-review
proposed_on: 2026-10-03
priority: P1
estimate_h: 3
triage: "s1 independence and s2 brief/anchors done (ca83461c (archive: «feat: the reviewer is chosen by the author's served model, findings…»), 964c80cb (archive: «fix: a review never goes to the author's own model while another…»); test_reviewer_independence); s3 only partial (arbiter once per head, 3df83a75 (archive: «arbiter: a dismissed blocker is put to it at most once per task per…»); no escalate after two upholds, arbiter family check not by served model); 15-room measurement not shown (2026-10-18)"
---

# The reviewer is the author's model, or a smaller one

## Why

A review is useful when the reviewer is stronger than, or at least independent of, the author, and when it judges against something objective.

Today the first reviewer is an unrated "xs" model. Later reviewers draw from the same chain as the worker. Both get a long checklist and no check result. The outcome: two thirds of rounds reject, and almost none of those rejections lead to an approval. Review is the dominant place rooms stall: 24 rooms ended on "changes" and 19 on "ok but not merged".

## Stages

- **s1: independence by served model.**
  - `next_review_lane` picks the reviewer lane whose 24 h dominant served model (from `rig-model-2026-10-03-lanes-serve-their-weakest-model` s1, or the spend log directly) differs from the worker's dominant served model and has the higher agentic rating.
  - Unknown means not independent.
  - Record the served model in `review_models` and in each `review_rounds_history` entry.
  - Do not use `review-static` as a rejecting reviewer while its head is unrated. It may still emit `minor` notes.
- **s2: a narrow brief.**
  - Replace `REVIEWER_BRIEF` with a short brief, about 150 words. The template is in `docs/research/2026-10-03-independent-orchestration-review.md` §7.
  - It gives the stage or acceptance text (not the truncated objective), the gate's test and check result, and the base...head diff command.
  - At most 5 findings, each anchored to a diff line.
  - `parse_findings` drops findings whose file:line is not in the diff and counts them as `dropped_unanchored`.
- **s3: findings converge.**
  - A finding repeated across two rounds without the room changing those lines goes to the arbiter once.
  - If it is not upheld, it is dropped.
  - If it is upheld twice, the room escalates. It does not get a third round.
  - The arbiter's own family check uses served models too (`rigcore/review/arbiter.py:95-110`).

## Out of scope

- Head-bound approval and a single verdict consumer: `rig-bridge-2026-10-03-goal-watch-writes-back-a-stale-record`.
- An executable check for done: `rig-bridge-2026-10-03-a-stage-is-done-when-its-check-passes`.

## Delivered 2026-10-04 (committed, not installed; acceptance needs 15 reviewed rooms after install, so the task stays here)

- **s1, the lane rule** - `rigcore/review/independence.py`, called by `start_reviewer`:
  - The author's model is the dominant served model in the room's spend rows by key alias (the `room-failures`
    query). The bridge container has no management token, so there it falls back to the head of the lane the room
    stands on and records `author_source: "lane head"`.
  - A free lane is eligible when its head (heaviest deployment) is not the author's model and its rating
    (quality index `agentic`, else `overall`) is known and at least the author's. An unknown author model or an
    unrated head is never eligible. The highest rating wins; a lane this task has not used breaks ties.
  - With no eligible lane the best available is used: a different model first, then the higher rating. It is
    recorded as `same-model review`, `lower-rated reviewer`, `unrated reviewer` or `author model unknown`.
  - The model name match is by index key, with a size tail allowed (`nemotron-3-super` finds
    `nemotron3super120ba12b`) and a version tail refused (`laguna-xs-2.1` is not `lagunaxs2`).
  - Live gateway, 2026-10-03: author on `code` served nemotron-3-super (11.2) -> `strong` (kimi-k3, 80). `plan`
    (gemini-3.5-flash-lite, 59.7) is also eligible; `review`/`reasoning`/`code` are headed by `openrouter/free`
    (unrated); `review-static` is headed by laguna-xs-2.1 (unrated, so it is not a rejecting reviewer).
  - Each `review_rounds_history` entry now has `author_model`, `reviewer_model`, `same_model`, `independence`;
    the task has `same_model_reviews` and a compact `review_round_log` ([round, verdict, same_model], 40 kept).
- **s2, the brief and the rules** - `rigcore/review/brief.py` (about 190 words, the task file's acceptance, the
  gate's check line, `git diff base...branch`) and `rigcore/review/anchors.py`. In `land_review_round`, before the
  arbiter: minor findings, findings with no `file:line` inside a hunk of the diff, and style-only findings
  (style words and no defect word) are dropped; at most 5 are kept, blockers first. Counts go to the round's
  `filter` and the task's `review_dropped`. A rejection whose findings all fall to the rules lands `ok`. The tool
  schema is unchanged (a schema change needs a new tool name).
- **Not done:** s3 (a finding repeated across two rounds goes to the arbiter once, then escalates). The arbiter
  still compares families by lane name. `review-static` is no longer first, but is still a fallback.
- **Install needs:** the quality index reaches the bridge through `litellm-usage-push` (now carries
  `quality-index.json`) and a new read-only mount `/quality-index.json` in `oh-telegram/compose.yaml`. Without it
  the bridge rates nothing and degrades to "best available, unrated".
- **Reading the effect:** `model-outcomes` writes a `review` block: `before` (records with only the old
  five-round history; baseline 25 of 122 rounds ok, 5 of 81 rejections followed by ok) and `after` (records with
  `review_round_log`): `approval_per_round`, `rejection_then_ok_rate`, `same_model_share`, `by_independence`,
  `dropped`. Acceptance (1) is `same_model_share` 0 outside "no lane answered" cases, (2) is `dropped` plus the
  anchor shape, (3) is `after.rejection_then_ok_rate` against 0.06 (the within-two-rounds form still needs the
  spend-log join in the outcome section).

## Audit 2026-10-26 (PARTLY)

Met: s1 independence and s2 brief/anchors (ca83461c, 964c80cb, test_reviewer_independence); 2026-10-26 added b1bef153 (a second review counts only at the bar) and 7dc96b0c (no weak first reviewer; with no model at the bar the first round is the author's own model in a fresh room - a deliberate fallback that breaks acceptance 1 for those rounds). Remains: s3 (arbiter escalation after two upholds, arbiter family check by served model) and the 15-room measurement of the acceptance (served reviewer model vs worker's dominant served model; rejections followed by ok within two rounds >= 30 %), which nobody has read. Re-cut: run the spend-log join over the last 15 reviewed rooms and record the three numbers.
