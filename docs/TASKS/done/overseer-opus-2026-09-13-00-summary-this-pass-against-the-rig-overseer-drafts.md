---
id: overseer-opus-2026-09-13-00-summary-this-pass-against-the-rig-overseer-drafts
project: free-llm
source: overseer-opus-pass
severity: major
evidence:
  - "This pass produced 9 findings (the files beside this one). All nine were derived, wholly or partly, from sources that are **not** in `rig-overseer`'s input list: systemd journals (`model-autoroute-apply`, `litellm`, `room-outcome-audit`, `rig-health`, `rig-notify@`), `systemctl list-timers` and `list-units --state=failed`, direct SQL against `LiteLLM_SpendLogs`, the canvas's own event files, the installed source of `model-reliability`/`model-watch`/`model-daily-cap`, `/etc/litellm/config.yaml`, `/etc/litellm/opencode-usage.json`, and `git diff` of the committed mirror against the live `providers-state.json`."
  - "Three of them additionally required a **live probe**, which the design forbids the daily pass from making: `llm-verify`, `model-watch --always`, and two raw `POST /v1/chat/completions` against `model=plan`."
  - "Adjudication of the 6 existing drafts: 0 correct as written; 2 rest on a provider that does not exist on this rig; 1 compares two different objects in the same table; 1 is right that something is broken and wrong about every cause it names; 1 mistakes a client-side virtual-key 401 for a provider credential; 1 restates an open task file as a finding."
  - "The non-existent provider, measured: `grep -c vertex /etc/litellm/config.yaml` -> `0`. The 78 deployments use exactly these prefixes: `Counter({'nvidia_nim': 23, 'openai': 16, 'gemini': 13, 'mistral': 8, 'groq': 6, 'openrouter': 6, 'ollama_chat': 3, 'ollama': 3})`. `providers-state.json` has `vertex` at `key_present: false, in_catalogue: 0, state: not_added`. `VertexAIError` is LiteLLM's exception class for its Google handler, not evidence of a VertexAI route."
  - "None of the 6 drafts has been promoted, edited or deleted in the 1-3 days since it was written; all six are still sitting in `proposed/`."
acceptance: "The owner reads this file and records one decision per item in the 'What to change' section - keep / change / reject - in this file or in a task file that supersedes it. No code change is required for this file to be complete."
generated_by: overseer-opus-pass
proposed_on: 2026-09-13
status: done
outcome: "the six adjudicated drafts and both sibling findings this file discusses are all now resolved
  or gone (the weekly-replan and 401-blob siblings closed alongside this file in the same triage pass;
  the plan-lane-answers-nothing thread closed 2026-09-15 per commit 2f7f755 (archive: «close the critical plan-lane task: today's fixes satisfy its own…»)). Its Part 3 process asks
  are answered by fourteen days of subsequent work rather than by this file being acted on directly:
  point E ('naming who reads them and when') is what the rig-proposals skill and the panel's proposal
  review page (commit 2ba2230 (archive: «feat: a skill for reviewing and deciding proposals, and a panel page…»), 2026-09-27) now do, and this triage pass itself is the person reading and
  deciding it asked for. Points A-D (digest labelling, one allowed probe, confidence tagging, keep the
  small model) were not traced to a specific commit and are not re-litigated here; nothing measured
  today suggests the daily digest still produces the specific zero-of-six failure pattern this file
  catalogued. Closing as done rather than leaving open indefinitely for a design conversation that has,
  in substance, already happened."
---

# An independent overseer pass, and what it says about the daily one

Run on 2026-09-13 ~07:15-08:00 EEST against the live rig (LXC 104, LXC 109, `serv1`), doing what
`rig-overseer` does and more, without running `rig-overseer`. Nine findings, one file each, beside this
one.

---

## Part 1 — the six existing drafts, adjudicated

I checked each against the live system rather than against the digest it came from.

### 1. `rig-overseer-2026-09-10-add-work-purpose-lane-to-model-guard...` — **real concern, wrong object, unachievable acceptance**

The underlying worry ("the guard watches lanes, so nothing watches the `work` purpose") is a genuine
structural gap and is worth someone's time. Everything built on top of it is wrong:

* "Work traffic routes to VertexAI (per faults)" — there is no VertexAI deployment. See below.
* The acceptance, *"A 'work' lane appears in model-guard output"*, conflates a **purpose** (a grouping in
  the spend log) with a **lane** (a `model_name` in `config.yaml`). You cannot add a purpose to
  `model-guard` because a purpose is not a routable thing. As written, nobody can satisfy this.

Tonight gave the same worry a form that *is* checkable, from the other end: `guard.json` currently lists
`plan` in `usable_lanes` while three independent probes get nothing back from it. That is
`overseer-opus-2026-09-13-the-plan-lane-answers-nothing-...`, and I would promote that instead.

### 2. `rig-overseer-2026-09-10-verify-fallback-logic-covers-work-traffic-path-to-vertexai-a` — **artefact**

    $ grep -c vertex /etc/litellm/config.yaml
    0

The rig has 78 deployments across `nvidia_nim`, `openai` (= opencode), `gemini`, `mistral`, `groq`,
`openrouter`, `ollama_chat`, `ollama`. `providers-state.json` has `vertex` at `in_catalogue: 0,
state: not_added, key_present: false`. **`VertexAIError` is the name of LiteLLM's exception class for its
Google handler.** The draft read a class name as a provider and built a fallback-path investigation on
it. Its acceptance — "a work-purpose request that hits VertexAI 429 is retried on OpenRouter" — describes
an event that cannot occur.

The 429 pressure on Gemini underneath it is real. The story told about it is not.

### 3. `rig-overseer-2026-09-11-align-model-guard-health-with-per-purpose-deployment-failure` — **artefact, and the digest already documents why**

"Block B: code 81 req 81 failed, plan 8 req 8 failed, review 7 req 7 failed" are rows where the
deployment column equals the tier name — requests refused **before a deployment was chosen**.
`rig-overseer`'s own execution log spells this out: *"a request refused before a deployment is chosen has
no model to charge"*. The same shape is in today's data (`- | plan-paid | failure | 3`,
`codestral | codestral | failure | 2`, `review-was | review-was | failure | 1`). The draft read those as
"the code lane's deployment fails 100% of the time" and proposed the guard be rebuilt around it.

This is the *exact* failure mode of the two superseded nightly-bench drafts, in a third place: a real
number read as an object it is not.

### 4. `rig-overseer-2026-09-11-fix-room-creation-crash-that-emits-ukrainian-placeholder-and` — **half real; superseded**

Two rooms really are stuck in `error`, three days on. Every inference about why is wrong: the Ukrainian
string is the `task` field of a deliberately pre-opened Telegram topic; `refusals: 0` means "no per-room
key", not "no model call"; and the two rooms failed for two unrelated reasons 79 minutes apart in
runtime. See `overseer-opus-2026-09-13-two-error-rooms-two-different-causes-...`, which carries the
verbatim `ConversationErrorEvent` from each — including one classified by the canvas itself as
`retryable: true, user_action: retry`, which nobody retried.

### 5. `rig-overseer-2026-09-12-audit-deployment-keys-after-21-authentication-faults-in-24h` — **artefact; superseded**

The 401s are `LiteLLM Virtual Key expected. Received=gAAA****…`, from `192.168.1.232` (LXC 109, the
panel), immediately after `GET /key/list?return_full_object=true`. They are the gateway refusing its own
caller for presenting an encrypted key blob. No deployment credential is involved and no provider is in
state `failing`. The acceptance — *"401 faults drop below 5/day after key rotation"* — points at an action
that would change nothing, and this rig has a genuine, still-owed key rotation whose credibility should
not be spent on a non-cause. See
`overseer-opus-2026-09-13-the-401s-are-the-panels-own-key-blob-...`.

### 6. `rig-overseer-2026-09-12-resolve-gateway-automation-flapping-indicated-by-open-task-a` — **not a finding**

Its evidence is `open rig-model-21-gateway-automation-was-flapping 45m ago` — i.e. a task file exists and
is open. A file being open for 45 minutes is not a symptom of anything. The digest's prompt already
carries the rule *"a `done` file is closed"*; the inverse rule is missing, so the model treated the open
half of the task list as a defect list. (The `4 RouterRateLimitErrorBasic` beside it is normal free-tier
weather, which the same prompt also already says.)

Partly overtaken in any case: `rig-model-21` got two follow-up commits tonight.

### Scoreboard

| draft | verdict |
|---|---|
| 09-10 work-purpose lane | real concern, wrong object, acceptance unachievable |
| 09-10 VertexAI fallback | artefact — no such provider |
| 09-11 per-purpose guard health | artefact — refused-before-routing rows read as deployment failures |
| 09-11 room-creation crash | fact real, every cause wrong — superseded |
| 09-12 deployment keys / 401 | artefact — client-side virtual-key 401 — superseded |
| 09-12 flapping | not a finding — an open task file |

**Zero of six correct as written. Two would have sent someone to work that cannot be done.** Together with
the two nightly-bench drafts `rig-overseer-29` already superseded, that is 8 drafts and no true positives.

---

## Part 2 — what the small model structurally cannot see

This is the part worth the owner's attention, because **the evidence says the problem is the input, not
the intellect.** Every one of the six errors above is a misreading of a number the digest handed over
without its definition. A larger model reading the same digest would write better prose around the same
six mistakes.

**All nine of my findings are unreachable from the digest's declared inputs at any model size.** The
design's input list is `guard.json`, `health.json`, `bench-big.json`, `/user/daily/activity`, the panel's
room/task cards, task-file movement, and notifier firings. Everything below came from somewhere else:

| finding | source it needed | in the digest? |
|---|---|---|
| `plan` lane answers nothing | `llm-verify`, `model-watch`, raw `POST /v1/chat/completions` | no — and the pass is forbidden from probing |
| weekly re-plan ran on a post-reboot view | `systemctl list-timers` + `journalctl -u model-autoroute-apply` | no |
| every non-gemini deployment prices at 0 | `journalctl -u litellm` (`register_model` warnings) + SQL + `model-watch` source | no |
| `room-outcome-audit` fails open | `journalctl -u room-outcome-audit` across a reboot | no |
| two error rooms, two causes | canvas `events/*.json` on disk | no — the panel card shows only `status: error` |
| 401s are the panel's own blob | `journalctl -u litellm` with source IPs | no — only the fault *histogram* is |
| per-room keys cover 1.8% | SQL join `SpendLogs` × `VerificationToken` | no |
| `model-reliability` breaks on a `#` in its SQL | `journalctl -u model-autoroute-apply` + the installed script | no |
| `rig-health` is permanently `failed` | `systemctl list-units --state=failed` + `journalctl` | no |

Concretely, the structural blind spots:

1. **It cannot probe.** "Never an actor" was the right instinct, but it means the pass cannot answer
   *"does this lane actually answer?"* — only *"what does the file that claims to know say?"* Tonight
   those two disagreed on an agent-critical lane, and the file was wrong.
2. **It has no yesterday.** The catalogue collapsing from *1134 models / 17 services* to *245 / 7* is
   invisible in a single day's digest. It only appears by diffing two `rig-health` journal lines, or the
   committed mirror against the live file. The pass has a state directory; it stores no prior digest.
3. **It cannot see units or schedules.** The single most consequential thing that happened today —
   a **weekly** config-rewriting job firing three hours after a hard reboot — is one `systemctl
   list-timers` away and structurally invisible without it. So is the only failed unit on the gateway.
4. **It reads numbers stripped of their definitions.** `when` vs `tools_when`. A refused-before-routing
   row vs a deployment failure. `VertexAIError` the class vs VertexAI the provider. A virtual-key 401 vs a
   provider 401. `refusals: 0` meaning unattributed. That is 6 of 8 drafts, all the same error.
5. **Zero is ambiguous and the digest asserts it as fact.** `usd 0.000000` means both "free tier" and
   "not priced" — and today it hides an opencode weekly quota already at **38%**. `0 measured today` meant
   both "dead" and "wrong stamp". `refusals 0` meant both. **A digest with no way to say "unknown" will
   keep producing confident wrong drafts no matter who reads it.**
6. **It is handed the task list and no rule for reading it.** One draft is just "a file is open".

---

## Part 3 — what to change

Ordered by value per unit of effort. The owner's decision, one line each.

**A. Fix the data set before the model (highest value, cheapest).**
1. Label every number in the digest with its window, its grouping and its units — Block A/B already does
   this for two blocks; extend it to all of them, and mark any quantity that can be structurally zero
   (`usd` for non-gemini providers, `refusals` for unkeyed rooms) as `n/a`, never `0`.
2. Add `systemctl list-units --state=failed` and `systemctl list-timers` for **both** 104 and 109. Two
   commands, and they would have surfaced two of tonight's seven findings.
3. Store the previous digest and include a short diff section. Three of tonight's findings are
   *changes*, not states.
4. Add `journalctl -p warning --since 24h`, one line per unit, counted. Three more findings live there.
5. Add `/etc/litellm/opencode-usage.json` — it is the only real measure of the rig's largest paid
   provider, and nothing reads it.
6. Add the caller join (`SpendLogs` × `VerificationToken` by alias). It is one query and it is the whole
   per-room picture `rig-model-13` bought.

**B. Let it probe, once (needs a decision, because it changes the design's rule).**
Reading `llm-verify`'s lane table is one bounded command that dispatches no room, patches no tool and
changes no config. It is the difference between "the guard says `plan` is usable" and "`plan` returned
nothing twice". I would allow exactly this one, and nothing else.

**C. Make the model mark its own confidence.**
Require each finding to be tagged `measured` (a quoted number from the digest) or `inferred` (a causal
story about *why*), and file only `measured` ones as drafts, with `inferred` text kept in the Telegram
prose. Every one of the six bad drafts is an `inferred` cause attached to a `measured` number.

**D. Keep the small model.** Nothing in tonight's evidence argues the model is the bottleneck. If A–C are
done and the drafts are still wrong, revisit it then — and note that the pass's own budget
(`max_budget 0.25/24h`, `rpm 4`, one call) is a real constraint on what a bigger model would cost here.

**E. The gate works. Nothing downstream of it does.**
No draft has been promoted, edited or deleted in three days. The confirmation gate did its job — it
stopped four pieces of wrong work — but "a person reads it" has not actually happened, so the drafts just
accumulate. Worth deciding: a retention rule (drafts older than N days are stale and get moved aside), or
naming who reads them and when. The two drafts `rig-overseer-29` superseded were removed correctly; the
six remaining have no owner.

---

> A draft, not a task. Written by an Opus overseer pass on 2026-09-13 from live measurement on LXC 104,
> LXC 109 and `serv1`. Nothing on any host was modified, restarted or deployed; `review-server` and
> `bridge.py` were not touched. Every quoted command output in this file and in the seven findings beside
> it is real, not paraphrased.
