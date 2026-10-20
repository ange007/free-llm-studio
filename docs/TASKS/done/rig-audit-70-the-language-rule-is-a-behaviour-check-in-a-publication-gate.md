---
id: rig-audit-70-the-language-rule-is-a-behaviour-check-in-a-publication-gate
project: free-llm
source: audit
severity: minor
depends_on:
  - rig-split-69-three-repos-not-two-and-a-staged-panel-boundary
evidence:
  - "`rig/publish-audit.py`'s `LANGDIR` rule counts like a secret - it blocks publication on both
    `--side core` and `--side rig`. Measured 2026-09-14 on the canonical tree (no stale worktree copies):
    **19 hits, and not one of them is a directive a model will ever read.** Every hit is a *quotation of*
    or *narration about* `rig-i18n-28`, which is the incident the rule was written for and which was fixed
    before the rule existed."
  - "**Every quotation below brackets the language name** - `[Ukrainian]` where the source reads
    `Ukrainian` - for one reason: quoted verbatim, this file would add seven more hits of exactly the class
    it is filed about, and the rig side's count would go from 20 to 27 because somebody wrote a task file.
    That is the finding, demonstrated rather than argued."
  - "The hits, read individually. `log.md:441` - `\"reply in [Ukrainian]\" version failed twice: first the
    answer was Ukrainian but`; `log.md:486` - `3. **\"Reply in [Ukrainian]\" never said \"not Russian\".**`;
    `setup.md:390` - `**Write the rule in the target language.** \"Reply in [Ukrainian]\" written in
    English,`. Three pieces of writing *about* the failure mode, in the two files that record it."
  - "`devtools-stacks/host-scripts/review-server:2183` - `rig-i18n-28 removed a literal that told every
    model to answer in [Ukrainian], mid-conversation, over the top of the neutral rule. This is
    deliberately the opposite shape`. The docstring of the code that *fixed* the problem is flagged as the
    problem."
  - "`docs/TASKS/done/rig-canvas-48-...md:157` - `The probe answered \\`I will answer in [English],
    matching the language of your request.\\`` - a model's own reply, quoted as the evidence that the
    neutral rule works, flagged as a hardcoded directive."
  - "`docs/TASKS/done/rig-i18n-28-a-language-nobody-chose.md` supplies 7 of the 19 on its own, because its
    `evidence:` block quotes the removed literal verbatim (`Далі пиши їх [українською]`, `перекажи його
    [українською]`) - which is what a task file is supposed to do."
  - "`plans/monetization-kontrl-vicus-transcript.md:99` - `переклади план та твоє останнє повідомлення
    [українською], і відповідай [українською]` - the owner's own message to a model, in a saved transcript.
    A person may instruct a model in any language they like; that is not a repository defect."
  - "`rig/publish-audit.py` and `rig/publish-audit-language-directive-rule.py` supply 4 more between them,
    by carrying the rule's own documentation and its own installer payload. The detector reports itself."
  - "Against that, the rule's true-positive count in this tree is **zero**, and has been since it was
    written: all three real instances (`bridge.py`'s `nudge_language()`, `system-suffix.md`'s baked `**uk**`,
    `language-consistency/SKILL.md`'s \"currently Ukrainian\") were fixed on 2026-09-12/13, before
    `rig-i18n-28` added the rule on the way out."
acceptance: "a decision is recorded, by the owner, on which of the two boundaries this rule belongs to -
  and whichever is chosen, `rig/publish-audit.py --side core` and `--side rig` stop counting prose that
  merely quotes a directive as a finding that blocks publication; if the rule moves, the behaviour check
  that replaces it runs over prompt-facing files only (the system suffix, the skills, the profile
  renderers, the brief builders) and names the file it would send to a model, not the file that describes
  one."
generated_by: audit
proposed_on: 2026-09-14
---

# The rule is right; the boundary it sits on is not

`rig-i18n-28` was a real incident and the rule it left behind describes it exactly: an instruction verb
next to a named language, with a word or two of slack for a pronoun. It does not fire on
`litellm/model-advise`'s correct and neutral "Answer in the language of this prompt, briefly". As a
*pattern* it is well made and this pass deliberately did not touch it.

What it cannot do is tell an instruction from a quotation of one, and that distinction is the whole
question when the tree being scanned is a rig that writes down its own incidents. This repository keeps
`log.md`, `setup.md` and 75 closed task files whose job is to quote the exact strings that went wrong.
Every one of the 19 hits is that: the fix's docstring, the task file's evidence block, the owner's own
transcript, and twice over, the rule's own source.

## Why it does not belong in a publication gate, as the gate is currently framed

The tool's own docstring states the question it answers: *"Would this tree be safe to publish, and what
exactly is in the way?"* - and the reason it must run before `git add` is that *"a git history keeps a
secret forever"*. A `secret` is unsafe to publish because publishing it hands somebody access. A
`private` reference is unsafe to publish because it tells strangers about this network.

A hardcoded language directive is neither. Publishing one makes the **product behave wrongly for whoever
installs it** - the finding `rig-i18n-28` actually filed - but nothing leaks, nothing is granted, and
unlike a key it is fully reversible after publication by an ordinary commit. It is a *behaviour* defect
caught by a *disclosure* gate, and it is checked over the whole tree at the one moment when the cost of a
false positive is highest: the moment somebody is deciding whether to believe the verdict at all.

The measurable consequence is the one `rig-split-69` names. On the rig side the gate reads "20 findings
block publication", of which **19 are this rule** and one is a real key hash quoted in a task file. A
reader who checks the first three hits finds three sentences of ordinary prose and stops reading. That is
the exact failure the mDNS false positive caused on the core side, and it is worth more than the rule.

## Why it might still belong, argued fairly

Two things can be said for keeping it where it is:

* **It is the only automated check of this class that exists.** `rig/language-rule-neutral.py` patched
  `/etc/openhands/system-suffix.md` once; it is a one-shot installer on a host, not a standing check over
  the repository. If `LANGDIR` is removed from the audit, nothing at all would catch a fourth
  `nudge_language()`, and there have already been three.
* **The publication moment is when a stranger first reads the prompts.** A baked `**uk**` in a shipped
  `system-suffix.md` is arguably exactly a publication defect: it is the difference between shipping a
  product and shipping this installation.

Both arguments are about *prompt-facing files*, and neither is about `log.md`.

## The shape a fix would take, if the owner wants one

Not a weaker pattern - the pattern is fine. A narrower **domain**:

1. Run `LANGDIR` over prompt-facing paths only: the system suffix, `devtools-stacks/*/skills/**`, the
   profile renderers, the brief builders in `bridge.py`, `agent-rules.md`. Anything whose text reaches a
   model. `log.md`, `setup.md`, `docs/TASKS/**` and `plans/**` are records, not prompts.
2. Or keep it tree-wide and stop counting it as blocking - report it, exit zero on it, the way `private`
   is reported but not counted on the rig side. That is a one-line change to `main()` and it keeps the
   signal without the veto.
3. Either way, a rule that reports its own source file is a bug in its own right; `SKIP_RELDIRS` or an
   explicit self-exclusion for `rig/publish-audit*.py` costs nothing.

Option 1 is the honest one: it puts the check on the boundary the incident actually crossed.

## Boundaries at the time of filing

Nothing here was changed in `rig/publish-audit.py`. The `LANGDIR` list, its regex, its comment and its
unconditional `bad +=` in `main()` are byte-identical to what `rig-i18n-28` installed, and the tool's
self-test now pins all three of its documented behaviours (the `пиши їх [українською]` injection fires,
"Answer in [Ukrainian]" fires, "Answer in the language of this prompt" does not) so that whoever takes
this decision can move the rule without re-deriving what it was for.


# Decided and done, 2026-09-15

**The owner's decision, given 2026-09-15: option 1 - narrow the domain, not the pattern**, with option 3
(the detector must not report its own source) folded in because it costs nothing. The regex is
byte-identical to what `rig-i18n-28` installed; it was never the defect.

## What the rule now runs over

`scan()` takes a `domain` predicate, and `LANGDIR` is the only rule set that is given one:
`prompt_facing(rel)` answers "does this file's text reach a model?" from an explicit **allowlist**,
`PROMPT_PATHS` - 177 files in the tree as it stands. Decided by reading the tree rather than the list in
this task: the system suffix, both backends' `skills/**`, both copies of `oh-subagents/**`,
`oh-skills/*.tmpl`, `agent-rules.md`, `rig/AGENTS.md` and `canvas-workspace/AGENTS.md`, the brief
builders (`oh-telegram/bridge.py`, `host-scripts/review-server`, `host-scripts/project-brief`), the
renderers that write prompt text onto a host (`canvas-agent-profiles`, `oh-suffix-patch.py`,
`oh-skills-snapshot-patch.py`, `oh-topology-skill`, `oh-workspace-skill`, `oh-workspace-scan.py`), and
`devtools-stacks/litellm/*`, whose advice, probe, bench and triage tools all put a prompt in front of a
model - the file the rule's own comment already cited as the neutral example, `litellm/model-advise`,
lives there. Two paths the task named are not on the list and here is why: `canvas-llm-profiles` renders
lanes and models, carrying no prompt text at all, and `litellm/llm-agent` is a zero-byte file.

Two additions neither the task nor the owner had named. **`claude-commands/*.md`** - `/rig-scan` and
`/rig-tasks` are prompts, and this repository holds their canonical text. **A second
`oh-subagents/`**, at `devtools-stacks/openhands/oh-subagents/`, one per backend; the task's path had
only found the top-level copy.

An allowlist was chosen over a denylist of record paths deliberately, and the reasoning is in a comment
above `PROMPT_PATHS` so nobody has to re-derive it: a denylist makes a *record* added later inherit
"scanned", which is precisely the false positive filed here, and this repository adds records weekly. An
allowlist makes a *prompt* added later inherit "not scanned", which is the worse failure - so that one
gets a tripwire. `PROMPT_SHAPES` prints, uncounted, any path shaped like a prompt (`*/skills/*`,
`*SKILL.md`, `*system-suffix*`, `*AGENTS.md`, `*/oh-subagents/*`, `*/claude-commands/*`, `*.md.tmpl`)
that the allowlist does not cover. It earned itself on the first run: that is how the second
`oh-subagents/` was found. It now reports zero.

## The one thing a path could not fix

`review-server` is prompt-facing - `brief_language()` builds the line a dispatched brief carries - and it
is *also* where the incident is written down, in that same function's docstring. Narrowing by path alone
would have meant choosing between scanning the file that most needs watching and reporting the sentence
that explains it. So `documentation_lines()` drops a program's comments and docstrings, and only those: a
triple quote that opens a statement is documentation, a triple quote after an `=` is a value and stays
scanned. `review-server` holds its dispatch brief as `BRIEF = """..."""` four lines above that docstring,
which is why every triple quote in a file has to be tracked rather than only the ones that look like
documentation - the first, naive version read that closing `"""` as an opening one and let the docstring
through. This narrows *which lines are prompt text*, not what the pattern matches.

## Counts, measured 2026-09-15 on the worktree

| | before | after |
|---|---|---|
| `--side rig`, verdict | **21 findings block publication** | **1 finding blocks publication** |
| ... of which `hardcoded answer-language` | 20 | **0** |
| ... of which real | 1 | 1 |
| `--side core`, verdict | 1920 | 1900 |
| ... of which `hardcoded answer-language` | 20 | **0** |
| ... of which `private references` | 1899 | 1899 (untouched) |
| `--self-test` | 56 cases, 0 failed | **73 cases, 0 failed** |
| prompt-shaped paths outside the allowlist | n/a | 0 |

The task measured 19 hits on 2026-09-14; the count was 20 by 2026-09-15 because `SETUP-NEW-RIG.uk.md`
and `rig/panel-who-may-act-and-default-lang.py` had since been written - the growth the task predicted,
arriving inside a day.

The one remaining finding on both sides is the pre-existing `assigned secret` at
`docs/TASKS/done/rig-model-13-no-request-can-be-traced-to-a-room.md:389`: a real key hash quoted in a
closed task file, already in the mirror, and deliberately not touched here.

## Proof that it still fires

The self-test keeps the three behaviours `rig-i18n-28` documented, pinned at the pattern level through
`match_line` so a change to the domain cannot be mistaken for a change to the pattern. Seventeen new
`LANG_CASES` pin the domain end to end, through the real `prompt_facing` + `scan_text` path: a directive
fires in `system-suffix.md`, in a `SKILL.md`, in a sub-agent definition, in `claude-commands/`, in
`litellm/model-advise` and in a string `bridge.py` uses; the same sentence does not fire in `log.md`,
`setup.md`, a `docs/TASKS/done/` file, a saved transcript, `SETUP-NEW-RIG.uk.md`, a captured
`requests/*.result.json`, this tool's own source, its installer, or a docstring in either `bridge.py` or
`review-server`.

Beyond the fixtures, the rule was run against a throwaway tree holding five real directives in five
prompt-facing paths and four quotations of one in records: **5 findings, all five the directives**, and
the docstring two lines under one of them silent.
