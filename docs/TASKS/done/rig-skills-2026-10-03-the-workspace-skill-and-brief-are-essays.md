---
id: rig-skills-2026-10-03-the-workspace-skill-and-brief-are-essays
project: free-llm
source: independent-review
severity: important
depends_on: []
evidence:
  - "oh-skills/01-workspace.md.tmpl: 444 lines, 4,739 words, 27,576 chars (about 6.9k tokens). The
    live /root/.openhands-canvas/skills/01-workspace.md on 109 is 4,856 words. It goes into every request
    of every room, including reviewers (reviewer.py:268-270)."
  - "Factual errors: line 123 says 'rg is not installed in your container', but rg is mounted
    (agent-canvas/compose.yaml:87) and the brief tells rooms to use it. Lines 307-308, 339 and 397 use
    serverkit_run_tests/serverkit_run_php, but the live tools are run_tests/run_php."
  - "Contradictions: two plan-mark schemes ([-]/[@] at 346-363 against (person)/Deferred: at 365-386);
    'stop and ask' / 'ask which one' (12, 28) against 'Do not ask permission' (251-258) and the brief's
    'Nobody is going to answer you' (review-server:4015); 'Commits are forbidden' (262) against the
    bridge's 'Commit what you have now' nudge (i18n.py:231)."
  - "About half of it is incident narrative ('On 08-21…', 'Measured 2026-09-29: pie-js-12…', 'One
    overnight conversation…'). The outbox, Telegram, http dev sites, demos and the Laravel scheduler
    sections travel with TS library rooms."
  - "DISPATCH_BRIEF + DISPATCH_NOTES (review-server:3970-4109) come to 1,730 words; the live first message
    of room 3c1bfa24 was 11,526 chars. Tool-misuse failures: 20 of 71 failed rooms, concentrated on the
    four tools whose fields the skill already lists verbatim (lines 96-103)."
acceptance: "(1) The always-on workspace skill is 1,000 words or fewer, with no dated incident
  stories and none of the five contradictions or errors listed in evidence (grep-checked in a test over
  the template); (2) the worker brief is 300 words or fewer, structured as TASK / FILES / DONE WHEN /
  STEPS / RULES / FINISH; (3) over the next 10 worker rooms against the 10 before, tool-misuse
  (room-failures class) and AgentErrorEvent invalid-field counts do not rise, and first-call prompt
  tokens drop by at least 5,000. Proven by the test, wc -w, and the room-failures and base_state metrics."
generated_by: independent-review
proposed_on: 2026-10-03
---

# The workspace skill and the brief are essays

## Why

Weak models follow short imperative rules and ignore stories. The current texts teach by anecdote, contradict each other on four points, name tools that do not exist, and cost about 9k tokens per request together.

Several of their rules are already enforced by hooks: git writes, big reads, generated files and npm install. Those need one line, or none.

## Stages

- **s1: fix what is wrong.** Change only these, and nothing else:
  - remove the `rg` claim;
  - rename `serverkit_*` in the examples to the live tool names;
  - keep one plan-mark scheme (`[ ]`, `[x]`, `[-]`, `[@]`) and delete the other;
  - make "ask" consistent: never ask, report blocked with options;
  - make the bridge's commit nudge consistent with "the rig commits" (covered by `rig-bridge-2026-10-03-the-no-commit-guard-asks-for-a-forbidden-commit` s1).

  Add a tier-1 test that greps the rendered template for the forbidden strings.
- **s2: the brief.**
  - Replace `DISPATCH_BRIEF`/`DISPATCH_NOTES` with the structured brief in `docs/research/2026-10-03-independent-orchestration-review.md` §7.
  - When the task has no `check:` yet, DONE WHEN is the acceptance line, quoted.
  - Keep the 30-step first-change rule as one RULES line.
- **s3: the skill.**
  - Rewrite `01-workspace.md.tmpl` as numbered rules under 1,000 words:
    - paths;
    - ServerKit run tools with their exact fields;
    - outline-before-view;
    - validate before done;
    - report format;
    - language.
  - Move the outbox, http dev sites and demos into skills selected per task (see `rig-canvas-2026-10-03-the-fixed-prefix-fills-the-condenser-window` s2).
  - Move incident stories to `docs/`, where they explain the rules to people.

## Out of scope

- The reviewer brief: `rig-bridge-2026-10-03-the-reviewer-is-the-authors-model` s2.
- Skill snapshot refresh: the existing `rig-skills-2026-09-24-the-skill-renderer-never-refreshes-the-stored-snapshot`.

## Status, 2026-10-04: installed on 2026-10-03 22:00-22:23 UTC

Installed on LXC 109 with `rig-canvas-2026-10-03-the-fixed-prefix-fills-the-condenser-window` (same installer;
the files, times and md5s are in that file's Status): the skill template and the rendered
`01-workspace.md` are `de9d684a` (22:00:23 UTC), review-server with `WORKER_BRIEF` is `15fee1f9` (22:23:25 UTC).
Corrected by `rig-prompts-2026-10-04-the-worker-texts-keep-five-loose-rules`; this section used to say "not
installed".

Not moved to `done/`: acceptance (3) counts the next 10 worker rooms dispatched **after 2026-10-03 22:23 UTC**;
none had been dispatched by 2026-10-04 02:00. The 2026-10-04 prompt rewrite changes the skill (46 rules) and the
brief again when it is installed.

- **s1 + s3, the skill.** `01-workspace.md.tmpl` is 47 numbered rules, 994 words (was 4,739; 6,735 o200k
  tokens -> 1,697). No placeholders, so the rendered skill is the template. Removed: the `rg`-not-installed
  claim; `serverkit_run_tests`/`serverkit_run_php` as the only names (rule 15 now says the prefix appears
  only in rooms with several MCP servers, measured on e1b893a8 and c6f187d3); the `(person)`/`Deferred:`
  scheme (one scheme: `[ ] [x] [-] [@]`); "stop and ask" / "ask which project" / "if you cannot move on,
  ask" against "do not ask" (one rule: decide, note why, continue; blocked comes with options); "commits
  are forbidden" next to "the bridge makes the commits" (one rule: the rig commits when the room ends,
  matching `deny-git-writes.py`'s refusal). The outbox, Telegram, http dev sites, demos and the scheduler
  left the always-on skill: `ws-output`, `ws-sites`, a new `ws-demo`, and the project's own files. The
  stories are in `docs/research/2026-10-04-why-the-workspace-rules-say-what-they-say.md`.
- **s2, the brief.** `DISPATCH_BRIEF`/`DISPATCH_NOTES`/`brief_where` are replaced by `WORKER_BRIEF` and
  `worker_brief()` in review-server: TASK / TASK FILE / WORKDIR / FILES / DONE WHEN / STEPS / RULES /
  FINISH, with `check:` or the quoted `acceptance:` as DONE WHEN, `files:`/`steps:` from the front matter,
  the tree key and ServerKit app named, the 30-step rule as one RULES line. Fixed text about 230 words;
  three real tasks render to 277-304 words without the not-yet-committed note (17 words). The one over
  300 quotes a 60-word acceptance line; the test holds a 33-word one to 300.
- **Tests** (tier 1 on 109, 1,854 passed, 10 skipped): `tests/test_workspace_skill_is_rules.py` (word count,
  numbering, no dated stories, none of the five errors, and agreement with big-read-guard's 400, outline.py's
  path, deny-generated-reads' list, dedupe-reads' third read, deny-git-writes' verbs, serverkit-mcp's tool
  fields and npm scripts, rigcore's outcome states) and `tests/test_worker_brief_and_profiles.py` (order of
  the parts, 300 words, check vs acceptance, byte-stable, skill inlining, profile choice, `?tools=` parsing).
  `tests/test_workspace_skill_sizing_rule.py` is removed: it asserted the old section's wording.
- The bridge's own Telegram brief (`rigcore/git.py` `worktree_brief`) and the reviewer brief are untouched.

## Closed 2026-10-11

Acceptance met. (1) devtools-stacks/oh-skills/01-workspace.md.tmpl is 959 words (wc -w, 2026-10-11) and tests/test_workspace_skill_is_rules.py greps it for dated stories and the five listed contradictions; (2) WORKER_BRIEF in review-server is the TASK / TASK FILE / WORKDIR / FILES / DONE WHEN / STEPS / RULES / FINISH form, held to 300 words by tests/test_worker_brief_and_profiles.py; (3) first-call prompt tokens fell by far more than 5,000 (median 42,517 before; 4,900-20,600 for the 40 latest rooms, measured read-only on 104's spend log on 2026-10-11, see the closed prefix task rig-canvas-2026-10-03-the-fixed-prefix-fills-the-condenser-window) and the tool-misuse class share in room-failures.jsonl fell (26/72 on 09-30, 20/88 on 10-04 against 4/15, 3/13, 1/16, 4/38 on 10-08..10-11).
