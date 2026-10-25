---
id: rig-model-2026-09-15-a-route-that-no-longer-exists-should-leave-the-catalogue-not-live-in-the-policy
project: free-llm-studio
source: owner-request
severity: minor
evidence:
  - "The owner's own framing, 2026-09-15, on being shown the oldest deny entries: «це мало б перевіритись
    декілька разів (може декілька днів підряд) - і видалитись взагалі з провайдеру чи ще десь, тримати це
    в політиці вічно немає сенсу»."
  - "Measured live, `/etc/litellm/providers.yaml` on the gateway, 2026-09-15. Entries whose stated reason
    is that the route does not exist, and which have therefore been carried unchanged for over a month:
    `kimi-k2.6` - 'NIM returns 404 for this model - checked twice on 2026-08-11' (35 days);
    `dots-3-note-preview` - 'OpenRouter 404 No endpoints found - no such route (2026-08-17)' (29 days);
    `llama-3.3-70b` - 'Groq retires it on 2026-08-16; replacement - gpt-oss-120b / qwen3.6-27b' (30 days,
    and the retirement date it names has itself passed). `gemini-3.1-pro-preview` - 'our key has no quota
    for it - 429 from the very first request (2026-08-11)' (35 days) is adjacent: the route exists, our
    account cannot use it."
  - "These bans are load-bearing precisely because the catalogue still lists the models. The deny map is a
    *routing* rule - it stops a planner from picking a model that `/etc/litellm/model-catalog.json` still
    offers. Nothing removes a model from the catalogue when the provider stops serving it, so the only
    place the fact 'this is gone' is recorded is a line of prose in the policy, where it must be kept
    forever or the planner will pick the model again."
  - "The re-check the owner asks for has a natural home already: `model-widen` runs nightly and its own
    docstring describes cheap probes of unmeasured models, and `model-daily-cap` already implements
    exactly the 'probe, and lift the block if it answers' pattern for its own temporal pauses ('pauses
    whose `retry_after` has arrived get one cheap request. Answered - the pause lifts'). What is missing
    is the same treatment for the structural case, and - unlike the temporal one - a place to record the
    outcome other than the deny list itself."
  - "Related but deliberately not merged into this task:
    `rig-model-2026-09-15-a-tool-call-failure-is-never-recorded-only-forgotten` (proposed/) covers the
    mirror-image gap in `bench-big.json`, where a measured failure is never written down at all. Both
    tasks are about the same missing idea - a durable record of 'we tried this and it did not work' that
    lives with the model rather than in a routing rule."
  - "**The re-check half now exists and this task is narrowed to the catalogue half** - see
    `docs/TASKS/done/rig-model-2026-09-16-a-ban-that-does-not-say-what-kind-it-is-or-how-long-it-lasts.md`.
    These entries now carry `kind: structural` and a `recheck_after`, and `model-daily-cap --recheck` on
    the nightly `model-deny-recheck.timer` (03:50, at most 3 probes) probes them and writes the outcome
    into a `recheck` field. It deliberately **never lifts one**, which is this task's own conclusion: a
    route that answers once after a month of 404s is an outage recovering, and the durable fix is to take
    the model out of the catalogue. What is still missing is exactly the place to put that answer."
  - "Two findings from building that re-check bear directly on how this task must be done. First,
    **`route_for` ignores a deny entry's `providers:` scope**: `mistral-large-2512` is denied on `mistral`
    and `route_for` resolves it to `zenmux:mistralai/mistral-large-2512`; `kimi-k2.6` has six routes in the
    catalogue (`nim`, `opencode-go`, `cline_pass`, `novita`, `ollama_cloud`, `zenmux`) and is denied on
    one. A catalogue retirement must therefore be **per provider**, never per model id - `scoped_route_for`
    in `model-daily-cap` is the resolver that does this correctly. Second, three of the entries named above
    have **no route in the catalogue at all** today (`llama-3.3-70b`, `dots-3-note-preview`,
    `stealth/ox-alpha`), so for them the deny rule is already the only thing standing and there is nothing
    left to retire - the rule can simply go once something records the fact elsewhere."
  - "Re-measured live 2026-09-16 as part of that work: `model-probe --force nim:moonshotai/kimi-k2.6`
    still returns **HTTP 404 Not Found in 249 ms**, thirty-six days after the entry was written. That is
    one more check on one more day; the acceptance below asks for several."
acceptance: "A model whose provider no longer serves it is confirmed gone by more than one check, spread
  over more than one day (a single 404 is an outage until proven otherwise), and is then removed from the
  catalogue for that provider - with the finding recorded where the catalogue is built, so a later refresh
  does not silently bring it back. Its deny entry goes away with it, because a rule against a model
  nothing offers has nothing left to do. Proven on the three entries named above: each re-checked against
  its provider's live API, each either retired from the catalogue (and its deny line removed) or, if it
  answers, restored with the measurement that showed it answering. The deny list gets shorter as a result,
  and the entries remaining in it are ones a person still needs to see."
generated_by: owner-request
proposed_on: 2026-09-15
priority: P2
estimate_h: 3
triage: "providers.yaml:537-546,654-660 still carry structural denies of retired routes; model-prune handles aliases only (2026-10-13)"
---

# A ban is a routing rule, not a place to store the fact that something is gone

Three of the oldest rows in the policy exist because a model disappeared upstream: NIM stopped serving
`kimi-k2.6`, OpenRouter has no endpoint for `dots-3-note-preview`, Groq retired `llama-3.3-70b` on a date
that has since passed. Each is a correct ban today, and each will still be a correct ban in a year, which
is the tell that it is in the wrong place.

The catalogue is what offers these models to the planner, and nothing ever takes a model out of it. So
the deny list is doing the catalogue's job: carrying, forever, in prose, the fact that a route no longer
exists. That works, and it quietly grows - and it makes the list a person has to read longer every month,
diluting the rows that actually want attention.

The owner's instinct is the fix: check it more than once, over more than one day - a single 404 is an
outage until proven otherwise - and then take the model out of the catalogue rather than keeping a rule
about it. The probe-and-lift machinery for this already exists for temporal pauses; what is missing is
somewhere to put the answer for the structural case.

As of 2026-09-16 the checking exists and the somewhere still does not. The nightly re-check probes these
entries on their own provider's route, records what it found in a `recheck` field on the entry, and moves
`recheck_after` on. It accumulates the repeated evidence this task asks for, in the deny entry - which is
still the wrong place for it, and is precisely the point. The remaining work is the catalogue: a model
retired from a provider's catalogue entry with the finding recorded where the catalogue is built, so a
refresh does not bring it back, and then the deny line removed because nothing offers the model any more.
