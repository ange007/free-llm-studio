---
id: rig-panel-2026-09-16-adding-a-provider-says-success-and-never-checks-it-routes
project: free-llm-studio
source: owner-request
severity: minor
evidence:
  - "The owner's own framing after seeing tonight's Cohere/Copilot findings: adding a service should be
    followed by a check of *that specific service* right then - discovered, probed, and confirmed it
    actually reaches a route - rather than waiting for the nightly full sweep, which already covers
    everyone and isn't the gap. «варто додавати перевірку саме доданого сервісу після його додавання і
    вбудовування його в маршрути. А повний прогін вже вночі»."
  - "Measured live 2026-09-16, two real instances of the same shape in one session: `github_copilot` was
    added via the panel 2026-09-15 (`providers.yaml` shows it enabled, `paid: false`, free tier) and its
    OAuth sign-in genuinely succeeded (`copilot-signin status` -> `state: signed-in, account: ange007`,
    ~30h old) - but `config.yaml` carries **zero** deployment entries for it, because `model-catalog` has
    no discovery path for a subscription-class provider at all (`model-catalog --provider github_copilot`
    -> `[!!] github_copilot   unknown service`) and its models must be named by hand, a step nobody has
    done. `cohere` was added tonight, its key answers live (`provider-discover cohere --write` recorded
    `note: 'answered: Ready! How can I assist you today?'`), 33 models landed in the catalogue - but
    `model-plan` excludes essentially all of them (`if not item.get(\"context\"): return False` - and
    discovery's own line says `1 state a context length` of 33), so zero reached any tier."
  - "In both cases the panel's own apply result said something that reads as success -
    `did: ['...enabled github_copilot...', 'a plan was proposed; model-plan --apply --write on the
    gateway installs it']` for Copilot, a clean live probe answer for Cohere - and nothing downstream
    ever closes the loop to confirm a route actually exists. The owner had to ask directly, twice
    tonight, 'why zero calls', for a gap that identical evidence already sat in reach of."
  - "The nightly full sweep (`model-widen`, `model-plan`'s own cadence) is not the gap and this task does
    not ask to change it - see `rig-model-2026-09-15-widening-the-pool-is-a-nightly-habit-not-an-answer-
    to-a-collapse.md` for the adjacent, already-filed question about whether widening should react to a
    collapse. This is narrower: one specific, just-added service, checked once, right after the action
    that added it."
acceptance: "Saving a new provider through the panel triggers, for that provider alone, a bounded
  same-session check: discovery (does the catalogue gain entries with usable metadata - context, at
  minimum one measured or declared tool-call result), and - if discovery succeeds - a cheap live probe
  (the `provider-discover --write` shape already used tonight) and a report of whether at least one
  candidate now clears `model-plan`'s own eligibility bar for at least one tier. The operator sees the
  real outcome in the same place the 'added' confirmation appears: 'added, N models discovered, 0 reached
  a route because <reason>' rather than a bare success message. Proven by re-running this check against
  today's live Cohere and Copilot additions and getting the two honest answers already known: Cohere -
  discovered, probed, blocked on missing context metadata; Copilot - enabled and signed in, blocked on
  no discovery path for a subscription-class service, needs its models named by hand."
generated_by: owner-request
proposed_on: 2026-09-16
priority: P2
estimate_h: 2
triage: "no post-apply \"routes > 0\" check in litellm/provider-apply (only line 268 on/off derivation). Unverified live (2026-10-13)"
---

# Two "added successfully" messages, two silent zeros

Twice tonight the panel told the owner a provider was added, and twice the real outcome was zero routes
and zero calls - for two different reasons, each individually diagnosable in under five minutes once
someone went looking. Nothing did.

Cohere's key is good and its models are real - `provider-discover --write` got back "Ready! How can I
assist you today?" - but 32 of its 33 catalogue entries carry no context-length metadata, which is a hard
exclusion in `model-plan`'s own eligibility check, so nothing from that basket was ever scored for any
tier. Copilot's sign-in is genuinely live, but it is a subscription-class provider with no discovery path
at all - `model-catalog` calls it "unknown service" outright - so its models were never going to appear
without someone naming them by hand, sign-in or not.

The nightly sweep already exists and already covers every provider on its own schedule; the owner is not
asking for a second one. What's missing is narrower and cheaper: the moment a provider is added, check
that one provider, and say what actually happened - not "added," but "added, and here is exactly why it
does or doesn't route yet."
