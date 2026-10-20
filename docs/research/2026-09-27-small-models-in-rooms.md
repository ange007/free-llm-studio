
# Can the rig's small models and small limits actually help inside rooms?

Research and brainstorm only. No live change made. Written against `origin/main`
(worktree already matched it — `git fetch && git rebase origin/main` was a no-op).

## What "small" means on this rig, in numbers already measured here

From `devtools-stacks/litellm/providers.yaml`, `model-catalog.json`, `quality-index.json`,
`guard.json` (read live in this pass — right now `review` and `reasoning` are `dead`, only
`code`/`plan` are `usable_lanes`, confirming lane instability is a present condition, not a
hypothetical) and the two September pilots in `measurements/`:

- **Room requests are big.** `rig-model-2026-09-23-small-jobs-go-to-small-providers`: p10 of real
  room requests is 27,327 prompt tokens, p50 47,922; only 4% of 4,937 sampled calls fit under 6,144
  tokens. Only **nim** and **openrouter-free** can carry a full room-sized lane; every other free
  provider has a limit far below that: groq 8,000 TPM / 7,000-token request cap, mistral 2,000
  calls/day, llm7 1,200/day, cerebras 60,000 TPM, cohere 20 rpm/100-token cap, github_copilot 3
  rpm / 6 calls in a rolling window, google's real flash models 20/day (not the 14,400 the
  allowance counter was reading — see below), gemini flash-**lite** ~1,000/day unconfirmed. A local
  `granite4:tiny-h` on Ollama (8k ctx) has no rate limit at all but is measurably the weakest model
  benched (4/10 and 4/5 on two different prompts in `snippet-lane-bench-2026-09-23.md`).
- **Refusals are not rare.** Per this task's brief, 2026-09-26 saw 1,697 of 2,128 gateway calls end
  in a refusal (a figure from live measurement outside this repo; the committed snapshots here are
  stale — `reliability.json` is dated 2026-09-14, and I could not reach the gateway host directly
  from this worktree to pull the day's `/user/daily/activity` myself, `ssh root@192.168.1.162`
  answered `Permission denied`). What the repo *does* show are three concrete mechanisms that would
  produce a number that large: (1) `gemini-3.5-flash-lite` on the `review` lane silently declines a
  measured 19.8% and 28.1% of calls in two rooms that touch auth/checkout code, while five sibling
  rooms on the identical model+queue see 0% (`docs/TASKS/proposed/rig-bridge-2026-09-27-a-refusal-
  streak-keeps-retrying-the-same-model.md`); (2) the allowance counter measures every Google model
  against the **wrong** per-day number (`capacity.google: 14400`, which is Gemma's ceiling) instead
  of `model_capacity` (`gemini-3.5-flash: 20`), so quota 429s land while the counter still reads
  "3.7% of the day used" (`rig-model-2026-09-22-the-allowance-counter-cannot-see-a-real-quota-
  refusal.md`); (3) a refusal streak is retried on the very deployment that is refusing, with no
  failover, so every refused call is pure waste and the count climbs unbounded within one room.
  **Any design below that adds calls to small/free providers inherits this risk** and should default
  to deterministic (no-model) behaviour wherever the common case allows it, exactly as most of the
  options below already do.
- **Two pilots already spent real budget on this question and both came back "no measurable saving"
  or "net loss."** Their failure mechanisms matter more than their conclusions, because they name
  exactly what a new design must not repeat:
  - `snippet-lane-bench-2026-09-23.md` (`write_code`, a bare one-shot completion tool, no agent
    loop): offered, 0 of 4 rooms ever called it; directed to use it, the room still read the file,
    pasted the returned code into `file_editor`, ran the tests, and fixed failures itself — arm C
    took **158 steps against arm A's 99** (no tool at all), tool availability alone cost ~350 tokens
    on every step whether used or not, and pass rate did not move (3/4 in both). **The mechanism
    that produced zero saving: a bare-text return the room must still apply and verify itself.**
  - `measurements/subagent-lane-pilot-2026-09-24.md` (`implementer`, an in-conversation `TaskAction`
    sub-agent with `terminal` + `file_editor`, model `snippet`, no condenser): the first request was
    small as designed (6,874–7,138 tokens, fits groq/mistral/llm7), but **0 of 9 runs finished** — 7
    hit the router's 20k-token context cap after only 3–8 LLM calls, because a single `file_editor
    insert` echo ran to 22,376 characters and a `vitest run ... 2>&1 | tail -40` command was executed
    *without* the `tail -40`, returning 20,523 characters raw. Growth was 2–9k tokens/call against
    the 1.5–3k the design assumed. Delegating this way (named in the brief, arm E) made the *parent*
    room worse too: +44% main-lane prompt tokens (9.97M vs 6.91M) and 1 of 4 hidden tests passed
    against the no-delegation control's 3 of 4. **The mechanism that produced a net loss: verbose
    tool observations filling a small context cap faster than the model could be told to trim them —
    an in-prompt instruction to `tail -40` was ignored in 3 of 3 rooms that hit it.** The pilot's own
    follow-up task ranks the fix in order: *"1. Trim at the source, not by instruction... 2. Terminal
    only... 3. A larger cap"* — i.e. it already concluded the fix has to be structural, not a prompt.
  - `room-delegation-01`/`-02`/`-04`: the delegation *mechanism* itself (an in-conversation
    `TaskAction`, not a second conversation) is now proven live and working — a real subagent runs on
    its own lane, gets its own decrypted key, and returns a non-error answer. So the subagent-lane
    pilot's 0-of-9 failure is **not** a broken mechanism; it is a workload-shape problem (unbounded
    tool echoes) riding on top of a mechanism that works. That distinction matters: fixing the echoes
    does not require re-litigating the delegation plumbing.
- **Why rooms don't finish at all** (`docs/research/2026-09-27-why-rooms-do-not-finish.md`,
  measured the same day as this task): across 6 rooms, **13.5–52% of all actions are plain `view`
  re-reads with no edit** (up to 96.5% of one room's `file_editor` calls specifically); the same test
  command was re-run verbatim up to 9 times in a row in two rooms; one room independently
  rediscovered the same `df -h` disk-exhaustion fact 10 times by hand; the condenser
  (`llm_summarizing`, `max_tokens: 70000`) holds steady-state context in check for 4 of 5 rooms
  sampled, but **twice in one room a single tool observation alone pushed one call's prompt to
  253k–284k tokens — 4x the condenser's own trigger and 8.4% past the model's 262k context window —
  before the condenser got a turn to act on it.** That is the same failure shape the subagent pilot
  hit, at room scale instead of subagent scale.

These five facts are the constraints every option below is judged against.

## Options

### 1. Single-file edit agent (strong model specifies, small model applies)

*What it replaces:* the room writing an edit's actual code itself, token by token, as output in its
own expensive step.

*Already tried, in its simplest shape, and it did not save anything* — this **is** the `write_code`
pilot above. A bare completion the room must still paste, run and fix costs a *round trip* on top of
what the room would have written anyway; it doesn't remove any of the room's own steps, because the
room still owns applying and verifying the result. Aider's architect/editor split (a strong model
proposes, a separate model turns the proposal into a diff) gets real numbers on *format compliance*
for weak models — Qwen2.5-Coder-32B went from 92% well-formed edits solo to 100% paired with an
editor — but that number is about output-format correctness, not about removing a room's own
apply-and-verify steps, and o1+DeepSeek/o1-mini's 85% SOTA combo used the slow "whole-file" format,
explicitly noted as impractical for interactive use. **Verdict: do not re-pilot this shape
unchanged.** A version worth trying has to *apply the edit and run the test itself* and only report
pass/fail back — which converges with option to build a proper worker instead of a bare tool, i.e.
with the trimmed-sub-agent shape the 2026-09-24 pilot already started (see below) rather than being
a new, ninth option.

*Fit:* mistral codestral-2508 (10/10 in-bench, 0.9s p50, already the `snippet` lane's head), groq
gpt-oss-120b/qwen3.8-27b, llm7 codestral-latest — all already measured on this exact prompt.

*Score:* low. Already disproven in the shape that was piloted; only worth revisiting as part of #2/#3.

### 2. Context/observation compressor

*What it replaces:* raw tool observations (file_editor echoes, terminal/test output) entering a
room's or sub-agent's context verbatim, uncompressed, every time.

*Expected saving, from outside sources with numbers:* SWE-Pruner (arXiv 2601.16746) — a **0.6B**
parameter "neural skimmer" trained to keep only the lines relevant to the agent's current goal —
measures 23–54% token reduction on SWE-bench Verified multi-turn tasks and up to 14.84x on
single-turn retrieval tasks, **while improving** SWE-bench success rate rather than costing anything
against it. Squeez (arXiv 2604.04979), a **2B** task-conditioned tool-output pruner, measures 40–70%
reduction specifically on tool-output tokens and reports it beats LLMLingua-style generic
compression because it is conditioned on the current task rather than compressing everything
equally. Both are purpose-built small models, not a prompt asking a big model to "please be
concise."

*Why this does not repeat the subagent pilot's failure:* the pilot's own diagnosis was that a single
`file_editor insert` echo (22,376 chars) or an untrimmed test run (20,523 chars) filled the cap in
3–8 calls, and that **telling the model to trim was ignored in 3 of 3 rooms that hit the cap**. A
compressor that runs structurally on every large observation *before* it is appended to context —
whether that is a hard byte/line cap enforced by a hook (free, no model call) or a cheap-model
summary only above that threshold — removes the dependency on the model choosing to comply, which is
exactly the thing measured to fail. It also directly targets the two 253k/284k single-call spikes in
`0b043ca4` from `why-rooms-do-not-finish`: those happened *because* one observation landed whole
before the condenser's own end-of-turn check could fire; per-observation pruning at insertion time
closes that gap in a way an end-of-turn condenser structurally cannot.

*Fit:* no purpose-trained pruner exists on this gateway yet; the fast `snippet`-lane heads (groq
qwen3.8-27b, 0.3s p50; granite4:tiny-h locally, zero rate limit, 8k ctx — plenty for one
observation) can serve a "cut this tool output to the lines relevant to `<task>`" prompt cheaply,
never competing with room-sized capacity because one observation is a few KB.

*How it plugs in:* the OpenHands SDK already has condenser types (`LLMSummarizingCondenser`,
`ObservationMaskingCondenser`) that operate on the rolling history at the *end* of a turn; the gap
here is *per-observation*, at insertion time, which is closer to what `oh-hooks-apply` already
writes into every sub-agent definition (`hooks:`, generated per room-delegation-04) than to a new
condenser type. Cheapest version: a `PostToolUse`-shaped hook enforcing a hard cap (e.g. 2,000 chars)
on `file_editor` and `terminal` observations, escalating to a cheap-model summary only when a hard
cut would lose the one thing that matters (a failing assertion, an error line) — same "do nothing
extra in the common case" shape as the other structural fixes below.

*Cheap pilot:* re-run 2–3 of the four pie-js jobs from the 2026-09-24 pilot with the same
`implementer` sub-agent, but with observations passed through the hard cap before the model sees
them (zero model calls in the base version). Metric: sub-agent LLM calls to a clean `STATUS: done` +
passing test. **Pass/fail threshold: at least 1 of 4 finishes clean under the router's ~20–24k
provider-token cap, against 0 of 9 today**, with first request still ≤8k tokens.

### 3. Test runner / log digester

*What it replaces:* the room piping a test command's raw stdout/stderr into its own context, and
re-running the identical command to see whether an instructed trim ("`| tail -40`") actually
happened.

*Expected saving:* LogDx-CI (arXiv 2605.28876) measures CI failure logs at a median 5k lines (max
200k) and finds a real "abstain cliff" past which even Sonnet/Haiku cannot reliably diagnose the
failure from the raw log — i.e. an untrimmed log is not just wasteful, it is actively worse for
diagnosis past a threshold. Docent (TransluceAI), which surfaces what actually broke instead of a
raw transcript, raised one benchmark's solve rate from 68.6% to 78% across 79 tasks. Our own data:
`0c6429f5` ran the identical `npx vitest run packages/core...` 9 times, `af4b7d15` ran `npm test` and
a vitest command 9 times each — the model kept re-running the same untrimmed command hoping for a
different (shorter, clearer) answer rather than getting one.

*Why this does not repeat the subagent pilot's failure:* it is the same "trim at the source, not by
instruction" fix the 2026-09-24 pilot's own follow-up task names as the **first** thing to try,
ranked above a terminal-only tool list and above a larger context cap — precisely because the
instructed version (`... 2>&1 | tail -40` in the prompt) was measured ignored in 3 of 3 rooms.
Enforcing the trim in the wrapper itself (the test command the room is handed already runs through a
capping wrapper, deterministically) removes the dependency on the model remembering to add the pipe.

*Fit:* often needs **no model at all** — a deterministic wrapper (run test, grep for
FAIL/Error/Exception lines ± N lines of context, hard-cap total output) covers the common case for
free. Fall back to a cheap model (groq qwen3.8-27b, granite4:tiny-h) only when the deterministic grep
can't isolate a single clear failure from a wall of unrelated warnings.

*How it plugs in:* parallel to the serverkit MCP's existing `run_tests(app, filter)` for kontrl/vicus
PHP (which a sub-agent cannot reach today — see `rig-canvas-2026-09-24-a-sub-agent-cannot-run-php-
tests.md` — a wrapper-based digester sidesteps that gap entirely, since it needs no new MCP surface,
just a shell wrapper any test command is piped through); for JS, a wrapper injected the same way
`hooks.json` is generated into every profile today.

*Cheap pilot:* re-run the two rooms measured re-issuing the identical test command (0c6429f5,
af4b7d15) with the wrapper in place. Metric: count of identical-command re-runs, and per-call test-
output tokens. **Threshold: repeat-run count drops from 9 to ≤3** (the number a real edit→test→fix
loop would need) at an equal or better hidden-test pass rate.

*(Options 2 and 3 are the same underlying fix — deterministic trimming at the point an observation
enters context — applied to two observation types. They should be piloted together, and are the
first recommendation below.)*

### 4. Read-cache / file-summary service (attacks the 13.5–52% re-reads directly)

*What it replaces:* a repeat `view` of a file the room has already read and not touched since.

*Expected saving:* a 2026 write-up on Claude Code tool-result caching measured 40–60% of a 3-hour
session's tokens attributable to redundant reads of unchanged files, and roughly halved total
session tokens (800k–1.2M → 400k–600k) once caching was added. SWE-Pruner's own motivation cites
read operations at 76.1% of a coding agent's token budget in general — the same shape, a different
number, as our own measured 13.5–52% of *actions* (not tokens) being non-mutating `view` calls
across six sampled rooms, up to 96.5% of one room's `file_editor` calls specifically.

*Failure mode unique to this option, and how to avoid it:* staleness. A cached read must invalidate
the instant the room's own edit (or anything else) touches that file — an mtime or hash check before
honouring the cache — or the room silently works from stale content, which is worse than a slow
re-read. This is a correctness risk the other options don't carry, because it's the only one that
changes what a read *returns* rather than what a room *does with* what it already got.

*Fit:* none needed for the cache itself — pure engineering (per-conversation path→content+mtime map,
checked before honouring a `view`). A model is only useful for the optional "summarise this large
file's structure/exports instead of returning the whole thing again" variant — granite4:tiny-h or
groq qwen3.8-27b are adequate and cheap for that.

*How it plugs in:* this is the one option that touches **no model lane at all** — it belongs in the
`file_editor` tool's own implementation, or a `PreToolUse` hook on `view`, answering "unchanged since
your read at call N" instead of resending full content. Lowest-risk item on this list for exactly
that reason: it cannot interact badly with the refusal or lane-capacity problems above, because it
never calls a model.

*Cheap pilot:* reproduce one of the six named rooms — `0c6429f5`, which touched `overlays.ts` 125
times — with a hook answering an unchanged repeat `view` with a one-line notice. Metrics: total
actions and total prompt tokens for an equivalent hidden-test pass. **Threshold: total prompt tokens
below the room's own historic run** (a smaller drop than the action-count share would suggest, since
`view` payloads are typically smaller than the file_editor-echo/test-output spikes options 2–3
target — worth measuring both numbers, not inferring one from the other).

### 5. Localiser: find files/lines before the room starts

*What it replaces:* the room's own early grep/ls/view exploration cycle at the start of a task,
before it starts editing anything.

*Expected saving:* Agentless (arXiv 2407.01489) — a strict localise→repair→validate pipeline that
never lets the model choose its own exploration actions — beat every contemporary *agent* on
SWE-bench Lite at $0.34–0.70/issue with a 27–32% solve rate, precisely by doing hierarchical
localisation (file → module/class → line) with prompting + embedding retrieval instead of letting
an agent hunt file by file. Its practical retrieval-design numbers (arXiv 2510.20609): dense
retrieval (E5-large, Voyager-3-Code ≈0.72 NDCG) beats sparse BM25 (≈0.57) for natural-language→code
localisation specifically (the opposite holds for code-to-code completion).

*Why this does not repeat the subagent pilot's failure:* the subagent pilot failed from *within-
conversation* context growth — tool echoes accumulating turn over turn inside a live back-and-forth.
A localiser runs entirely **before** the room conversation exists and returns a short, fixed answer
(a file/line list) into the room's initial brief; there is no tool loop for echoes to accumulate in,
so the failure mode that sank the subagent pilot has no analogue here.

*Fit:* the `snippet` lane's already-benched fast heads (codestral-2508 10/10, gpt-oss-120b,
qwen3.8-27b) suit the single-shot prompting half. The retrieval half needs an embedding model not
currently in the catalog — **this is the one option that needs genuinely new infrastructure**, not
just pointing an existing lane at a new job, which raises its effort relative to 2–4 and 8.

*How it plugs in:* a pre-dispatch step, either in `rig-autodispatch` or wherever the panel composes
a room's initial brief from a task file — the localiser's answer is injected into that brief once,
before any room or conversation exists.

*Cheap pilot:* for 2–3 already-measured tasks with a known most-touched file (pie-js-15 →
`overlays.ts`, kontrl-tariff-34 → `en.json`), check whether a single cheap-model call given only the
task brief + a file listing names that file, without touching an embedding index at all (prompting-
only Agentless-Mini shape, cheaper to pilot than the full embedding version). **Threshold: correct
file named in ≥2 of 3, in a single call under ~2k tokens.**

### 6. Reviewer pre-pass: cheap lint/diff sanity check before the expensive reviewer

*What it replaces:* nothing about the reviewer's own model cost — the `review` lane already runs a
small model (`gemini-3.5-flash-lite`), so "make the reviewer cheaper" is not the opportunity here.
What a pre-pass could catch is a review round spent on a draft that fails something mechanical
first — exactly the shape `0c6429f5`'s round-4 merge attempt failed on: **uncommitted changes in the
main checkout**, discovered only after a review round, not before it.

*Why this is not recommended as a new pilot:* the review→fix→re-review loop is explicitly named
out-of-scope in both this brief and `why-rooms-do-not-finish` ("already being worked by others"), and
it is already the single largest blocker to a merged room (53% of finished rooms, section 1 of that
doc). Layering a **second** cheap-model call in front of a lane that is *already* the most
refusal-prone one measured (19.8%/28.1% on two rooms) adds exposure to exactly the risk flagged
above, without the seat/capacity accounting (`room-delegation-00`, still unresolved) that would make
adding more small-model calls to that lane safe. `gate_run` (the bridge's existing pre-review gate,
running the project's test suite) already covers the mechanical half this option would add.

*Recommendation:* do not pilot; extend `gate_run`'s existing mechanical checks instead, inside the
already-owned review-loop work.

### 7. Commit-message and task-note writer

*What it replaces:* checked directly in `bridge.py` (`git_commit_task`, line ~9760) for this pass —
today's commit message is **deterministic boilerplate**, not model-written at all:
`"робота агента: <task title, truncated to 64 chars>"` plus an optional extra line and the
conversation id. No LLM call happens here today.

*Expected saving:* **none in load** — there is no existing model call to replace, and a commit
message is a single short generation with no tool loop, so it cannot exhibit the context-growth
failure of options 1–3. CommitLLM (arXiv 2607.17532, QLoRA-tuned Mistral-7B) reports 98% Conventional
Commits format compliance (vs 22% for a vanilla model) and a judge-score improvement from 1.97 to
3.68/5 — a genuine **quality** improvement over free-text generation, but not applicable to *our*
boilerplate today at all, since ours isn't generated text to begin with.

*Fit:* any `snippet`-lane head, trivially small request, if pursued at all.

*Verdict:* lowest-leverage item on this list purely on load economics — there is nothing to save.
Worth doing only as a commit-log-readability upgrade, decoupled from every other item here, and
ranked last regardless of pilot outcome.

### 8. Pool of small daily limits for background work

*What it replaces:* nothing about room work directly. It protects room-serving capacity by pointing
background jobs (nightly bench, `quality-index-build`, `model-context-bench`, audits,
`model-refusals`) at the many small per-provider allowances that model-plan's own gating already
excludes from every agent lane (`midchain_unsafe: google`, tool-verdict floors) — i.e. capacity that
is otherwise idle, not capacity taken from a room.

*Expected saving:* none in tokens — the saving is in **avoided contention**. `room-delegation-00`'s
own evidence log shows concurrent load degrading a lane live, the same night as this research:
`llm-verify -> plan FAIL 150.1s timed out`, two raw completions timing out at 90s while rooms were
live. This session's own read of `guard.json` shows `review` and `reasoning` **dead right now**,
only `code`/`plan` usable — lane instability is present, not hypothetical, and background jobs
competing for the same nim/openrouter-free capacity rooms need makes it worse, not better.

*Failure mode unique to this option:* a background job silently starving a room later in the day by
consuming a shared daily cap — guarded against only by the seat/budget accounting
`room-delegation-00` proposes and has not yet built. This is a **prerequisite, not an alternative**;
without it, "pool the small limits" can make things worse in exactly the way `room-delegation-00`'s
starvation argument warns about, just for background jobs instead of subagents.

*Fit:* the same small-limit floor tier already benched (codestral-2508, groq gpt-oss-120b/qwen3.8-27b,
llm7 codestral-latest/GLM-5.3-Flash, granite4:tiny-h) — nothing new to measure model-side, since
`snippet-lane-bench-2026-09-23.md` already did it.

*How it plugs in:* `providers.yaml` already has the right-shaped mechanism, `volume_reserve` (today:
`tiers: [code, review, reasoning], min_capacity: 5000`) — extend it, or add a parallel
`background_reserve`, rather than invent a new one.

*Cheap pilot:* point one already-scheduled background job (`model-context-bench` or
`quality-index-build`) at the `snippet` chain for one real run. Metric: does the job finish in its
normal wall-clock, and does `usage.json`'s per-provider daily count for nim/openrouter-free move at
all during that run. **Threshold: zero movement on nim/openrouter-free — total non-interference.**

## Cross-cutting: none of this is safe to widen without the refusal-streak fix

Every option that adds calls to a small/free provider (2 and 3's escalation path, 5, 8) inherits the
refusal risk this task was asked to weigh: a streak is retried on the same declining deployment today,
with no failover (`rig-bridge-2026-09-27-a-refusal-streak-keeps-retrying-the-same-model.md`), and the
allowance counter can read "almost unused" while a model is actually out of quota
(`rig-model-2026-09-22-the-allowance-counter-cannot-see-a-real-quota-refusal.md`). This is why the
recommended pilots below default to **no model call in the common case** (2, 3, 4 and 8 all have a
zero-model-call base version) — the exposure to a bad refusal rate scales with how often a new
subsystem actually reaches for a model, and the cheapest, most robust version of each of these
options reaches for one rarely.

## Ranked summary

Qualitative 1–5 scores (saving × likelihood ÷ effort, effort inverted so higher is better overall):

| # | option | saving | likelihood | effort | score | verdict |
|---|---|---:|---:|---:|---:|---|
| 2+3 | trim tool/test observations at the source (hook, model only on escalation) | 4 | 4 | 2 | 8.0 | **pilot first** |
| 4 | read-cache for unchanged-file re-reads | 3 | 4 | 2 | 6.0 | **pilot second** |
| 8 | background jobs draw from idle small-limit pool | 2 | 4 | 1 | 8.0 | **pilot third (parallel, config-only)** |
| 5 | localiser before room start | 3 | 3 | 3 | 3.0 | worth a cheap prompting-only trial later |
| 1 | single-file edit agent (bare completion) | 1 | 1 | 2 | 0.5 | already disproven as piloted; do not repeat |
| 6 | reviewer mechanical pre-pass | 2 | 2 | 2 | 2.0 | defer — out of scope, owned elsewhere |
| 7 | commit-message writer | 1 | 4 | 1 | 4.0 | trivial but zero load saving; last priority |

(Effort scored inversely: 1 = trivial/config-only, 3 = needs new infrastructure such as an embedding
index. #8 and #7 score arithmetically high only because they are cheap and safe, not because they
save much — read the saving column, not the score alone, before treating the ranking as an ROI
figure.)

## Recommended first 2–3 pilots

1. **Options 2+3 together** — a hard, structural cap on `file_editor` and terminal/test observations
   before they enter context, escalating to a cheap-model summary only when truncation would lose the
   failing assertion. Re-run on the same `implementer` sub-agent and the same four pie-js jobs the
   2026-09-24 pilot already used, so the comparison is apples to apples. **Pass: ≥1 of 4 finishes
   clean (against 0 of 9 today) with every call under the lane's context cap.**
2. **Option 4**, the read-cache — lowest risk on this list (no model, no lane, no refusal exposure),
   attacks the largest single documented waste category (13.5–52% of all actions), and can run
   concurrently with #1 without interacting with it. **Pass: lower total prompt tokens than the
   room's own historic run on the same task, with an mtime-based staleness check verified never to
   fire incorrectly.**
3. **Option 8**, pointing one existing background job at the already-benched `snippet` chain —
   almost free to try (a config change to an existing mechanism, `volume_reserve`), and it is the one
   pilot that provably cannot make a room worse, since it never touches a room's own lane. **Pass:
   the job completes and moves nim/openrouter-free's daily count by zero.**

Localiser (5) is worth a cheap, prompting-only trial (no embedding infrastructure yet) once 1–3 have
results, since it is the one option that would need new infrastructure to do properly and should not
compete for the same near-term slot.

## Which past failures each recommendation avoids, and how

- **`write_code` (bare completion, saved nothing):** its failure was a round trip — the room still
  had to apply and verify a returned text blob, adding a step rather than removing one. None of 2, 3,
  4 or 8 ask the room to delegate optional work at all; they change what enters context or which
  provider serves an unrelated background job, not what the strong model chooses to call. There is no
  "offered but unused" failure mode possible here, because nothing is offered to the room's own
  judgement.
- **`implementer` sub-agent (0 of 9 finished, from unbounded tool echoes):** its failure was
  measured precisely — a 22,376-character file_editor echo, a 20,523-character untrimmed test run,
  and an in-prompt instruction to trim that was ignored in 3 of 3 rooms that hit the cap. Options 2
  and 3 are exactly the fix the pilot's own follow-up task already named as the first thing to try,
  and they enforce the trim **structurally** (a hook, a wrapper) rather than asking the model to
  remember it — which is the specific thing already measured not to work.
- **`room-delegation-01` "named in brief" arm (0 of 9, main lane +44% tokens):** same root cause as
  above (verbose observations, not a broken delegation mechanism — `room-delegation-04` proves the
  mechanism itself works). Fixing the observation shape fixes this pilot's failure mode too, without
  needing to touch the (now-working) delegation plumbing at all.
- **`room-delegation-00`'s seat-starvation warning:** applies directly to option 8 and is named as an
  explicit prerequisite, not brushed aside — the pilot proposed for 8 is designed to prove zero
  interference before anything wider is built on top of it.
- **The 2026-09-26 refusal rate and the refusal-streak/quota-blindness mechanisms found in the
  repo:** every recommended pilot defaults to no model call in the common case, so the marginal
  exposure to a bad refusal rate this adds is close to zero at pilot scale; scaling any of them past
  the pilot needs `rig-bridge-2026-09-27-a-refusal-streak-keeps-retrying-the-same-model` (or an
  equivalent failover) landed first, and that dependency is stated plainly above rather than assumed
  away.

## Sources

- Aider architect/editor mode and benchmarks: [Separating code reasoning and editing](https://aider.chat/2024/09/26/architect.html), [Code editing leaderboard](https://aider.chat/docs/leaderboards/edit.html), [Architect mode benefit on code format (issue #2401)](https://github.com/Aider-AI/aider/issues/2401), [Edit formats](https://aider.chat/docs/more/edit-formats.html)
- OpenHands condensers and SWE-bench numbers: [Improve performance of LLM summarizing condenser (PR #6597)](https://github.com/OpenHands/OpenHands/pull/6597), [OpenHands Context Condensation for More Efficient AI Agents](https://www.openhands.dev/blog/openhands-context-condensensation-for-more-efficient-ai-agents), [Context Condenser docs](https://docs.openhands.dev/sdk/guides/context-condenser), [The OpenHands Software Agent SDK paper](https://arxiv.org/html/2511.03690v1)
- Routing/cascade research: [RouteLLM / LLM Model Routing overview](https://neuraltrust.ai/blog/llm-model-routing), [FrugalGPT explainer](https://nexos.ai/blog/frugal-gpt/), [Implementing FrugalGPT](https://portkey.ai/blog/implementing-frugalgpt-smarter-llm-usage-for-lower-costs/), [A Unified Approach to Routing and Cascading for LLMs (cascade routing)](https://tianpan.co/blog/2025-11-03-llm-routing-model-cascades), [UCCI: Calibrated Uncertainty for Cost-Optimal LLM Cascade Routing](https://arxiv.org/html/2605.18796)
- Agentless / pipeline-not-agent: [Agentless: Demystifying LLM-based Software Engineering Agents (arXiv 2407.01489)](https://arxiv.org/abs/2407.01489), [Dissecting the SWE-Bench Leaderboards](https://arxiv.org/html/2506.17208v1), [Practical Code RAG at Scale (arXiv 2510.20609)](https://arxiv.org/pdf/2510.20609)
- mini-swe-agent / harness-over-model: [mini-swe-agent GitHub](https://github.com/SWE-agent/mini-swe-agent/), [Underrated AI Coding Agent Harnesses in 2026](https://dev.to/rigor120000/underrated-ai-coding-agent-harnesses-in-2026-pi-mini-swe-agent-crush-plandex-amp-and-more-5c0a)
- Context/observation compression with small models: [SWE-Pruner: Self-Adaptive Context Pruning for Coding Agents (arXiv 2601.16746)](https://arxiv.org/abs/2601.16746), [Squeez: Task-Conditioned Tool-Output Pruning for Coding Agents (arXiv 2604.04979)](https://arxiv.org/pdf/2604.04979), [LLMLingua](https://www.microsoft.com/en-us/research/blog/llmlingua-innovating-llm-efficiency-with-prompt-compression/), [LongLLMLingua (arXiv 2310.06839)](https://arxiv.org/pdf/2310.06839), [LLMLingua-2 (arXiv 2403.12968)](https://arxiv.org/pdf/2403.12968), [Cross-Lingual Token Arbitrage: local-LLM prompt preprocessing (arXiv 2606.03618)](https://arxiv.org/abs/2606.03618)
- Test/log digestion: [LogDx-CI: Benchmarking Log Reduction Tools for LLM Root-Cause Diagnosis (arXiv 2605.28876)](https://arxiv.org/html/2605.28876), [awesome-auditable-ai (Docent, Laminar)](https://github.com/yzhao062/awesome-auditable-ai)
- Read-caching in coding agents: [Claude Code Tool Result Caching in 2026](https://jsmanifest.com/claude-code-tool-result-caching-2026), [Five ways your AI coding agent wastes tokens](https://dev.to/newtorob/five-ways-your-ai-coding-agent-wastes-tokens-and-how-to-fix-each-one-2m28)
- Claude Code / orchestrator-subagent patterns: [How to Use Sub-Agents in Claude Code](https://www.mindstudio.ai/blog/claude-code-sub-agents-explained), [How to Use a Smart Orchestrator Model to Direct Cheaper Sub-Agent Models](https://www.mindstudio.ai/blog/smart-orchestrator-cheaper-sub-agent-models-claude-code), [Claude Code as an Orchestrator: Using Cheaper Models to Ship Real Projects](https://andresleiva.com/blog/claude-code-orchestrator-pattern/)
- Speculative decode-style draft/verify: [Speculative Decoding Explained](https://www.mindstudio.ai/blog/speculative-decoding-explained-ai-agents), [An Introduction to Speculative Decoding (NVIDIA)](https://developer.nvidia.com/blog/an-introduction-to-speculative-decoding-for-reducing-latency-in-ai-inference/)
- Commit-message generation by small/fine-tuned models: [CommitLLM: A Fine-Tuned Pipeline for Git Commit Message Generation (arXiv 2607.17532)](https://arxiv.org/abs/2607.17532), [Brevity is the Soul of Wit (arXiv 2509.15567)](https://arxiv.org/pdf/2509.15567)
- Small-model code RAG / localisation: [RAG for Scientific Code Understanding](https://arxiv.org/pdf/2609.12190), [CodeNib: Multi-View Data System for Serving Repository Context](https://arxiv.org/pdf/2607.25431)
- Repo evidence (this pass, `origin/main`): `docs/TASKS/proposed/rig-canvas-2026-09-24-a-subtask-with-a-fresh-context-and-its-own-test-loop.md`, `.../rig-canvas-2026-09-24-the-implementer-fills-its-context-in-five-calls.md`, `.../rig-canvas-2026-09-24-a-sub-agent-cannot-run-php-tests.md`, `.../room-delegation-00-a-lane-has-a-seat-count.md`, `.../room-delegation-01-a-room-may-hand-work-to-a-subagent.md`, `.../room-delegation-03-the-reviewer-stays-a-separate-conversation.md`, `docs/TASKS/done/room-delegation-02-*.md`, `.../room-delegation-04-*.md`, `docs/TASKS/proposed/rig-model-2026-09-23-small-jobs-go-to-small-providers.md`, `docs/TASKS/proposed/rig-model-2026-09-22-the-allowance-counter-cannot-see-a-real-quota-refusal.md`, `docs/TASKS/proposed/rig-bridge-2026-09-27-a-refusal-streak-keeps-retrying-the-same-model.md`, `docs/research/2026-09-27-why-rooms-do-not-finish.md`, `measurements/subagent-lane-pilot-2026-09-24.md`, `measurements/snippet-lane-bench-2026-09-23.md`, `devtools-stacks/litellm/{providers.yaml,guard.json,quality-index.json}`, `devtools-stacks/oh-telegram/bridge.py` (`git_commit_task`, ~line 9760).

## Correction, measured by the operator on 2026-09-27
The "1,697 of 2,128 calls refused" premise used above was measured afterwards in `LiteLLM_SpendLogs` on 104
(2093 calls, 1564 failed on 2026-09-26 UTC). **1410 of the failures were one runaway pilot room's key**
(`room-daeb0119-pilot-supervise-chain`, `ProxyRateLimitError` on its own key, 73-74 an hour until it was
deleted), 142 were a keyless caller on devtools, and the rest were a few dozen provider 429s and timeouts.
Over the next 12 h: 56 of 1656 failed (3.4%). So the refusal rate is **not** a reason to hold back pilots
that add calls. The per-room refusal streaks on auth/payment code (64 and 113 calls in two rooms) are real
and are being fixed separately. See the allowance-counter task for the queries.
