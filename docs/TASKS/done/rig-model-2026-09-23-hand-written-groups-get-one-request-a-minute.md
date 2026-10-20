---
id: rig-model-2026-09-23-hand-written-groups-get-one-request-a-minute
project: free-llm
source: measurement
severity: major
depends_on: []
evidence:
  - "`share_account_rates` in `model-plan` (md5 5d805df4 before, 93e63ffb after the snippet-lane patch)
    run in memory against the live config and policy on LXC 104, 2026-09-23 ~16:30 UTC, writing nothing
    (`.scratch/share-check.py` in the session that filed this): `codestral mistral/codestral-2508 rpm=1
    tpm=1000`, `devstral mistral/devstral-medium-latest rpm=1 tpm=1000`, `oss-groq groq/openai/gpt-oss-120b
    rpm=1 tpm=1000`. The live config carries the same values on those rows."
  - "Measured on the live gateway 2026-09-23 ~17:05 UTC, two 2,507-token requests to `codestral` 3 s
    apart: the first answered 200 in 0.5 s, the second answered 429 `No deployments available for selected
    model. No fallback model group found for original model_group=codestral` after 34.5 s (rpm_gate's
    bounded wait, then the refusal). One request a minute is the whole capacity of such a group, and
    `add_standbys()` documents that this refusal (`RouterRateLimitError`, a ValueError) does not walk a
    chain. Whether `tpm: 1000` on its own refuses a first request larger than 1,000 was not isolated: the
    first call went through."
  - "They are not only called by hand. Live fallback rows on 2026-09-23: `mistral: [devstral, agent]`,
    `devstral: [mistral, agent]`, `smart-reserve: [mistral, agent]`, `minimax: [smart-reserve, mistral,
    agent]`, `deep-review: [mistral, agent, review-paid]`. Each of those hops lands on a group rationed the
    same way."
  - "Why the numbers are that low: the share is the group's fraction of the account's measured demand,
    floored at 1 rpm and 1,000 tpm, so a group with little traffic gets the floor - and a group whose
    requests are refused by that floor never earns traffic. The same function exempts planned lanes
    entirely (`rpm` popped, `tpm` the provider's whole figure)."
  - "The `snippet` lane (rig-model-2026-09-23-small-jobs-go-to-small-providers) was the first hand-written
    chain to need the exemption and got it by tagging its rows `model_info.hand_lane: snippet`. Unpatched,
    the same function gave its groq links `tpm` 1,016-1,220 - below the lane's own 6,000-token cap."
acceptance: "Every hand-written group that is a fallback target of another group either takes two
  requests of its callers' measured p50 size inside one minute (the probe above, repeated per group), or
  is removed from the fallback rows that name it."
generated_by: measurement
proposed_on: 2026-09-23
status: done
closed: 2026-09-23
---

# Hand-written groups get one request a minute

`share_account_rates` divides each provider's documented per-minute allowance among the entries that
spend it. That is right for the account and wrong for an entry that is also a hop in someone else's
chain. The floor it applies (1 rpm, 1,000 tpm) lets one request a minute through, so the entry cannot
carry a chain's overflow, cannot earn traffic, and stays at the floor.

The fix is a decision rather than a patch. Either these groups get the lane treatment (tag them with
`hand_lane`, as `snippet` does, so their minute budget is the provider's), or they come out of the
fallback rows that name them. Taking the share away without measuring would put their traffic back on the
accounts the share exists to protect.

## Done (2026-09-23)

Two causes, not one. `model-repair` re-plans a single tier (`model-plan --tier <t> --apply --write`), so
`plan` held one lane and every other lane's rows were divided as by-name groups: in memory against the
live config with `plan={}` the old function gave `code-fb1..5`, `review-fb1..5`, `plan-fb1..5`,
`reasoning*` `rpm: 1`. And a by-name share was the group's fraction of the whole account's demand. Now
every policy tier is a lane in the share, the pool is (provider, model) where the provider counts per model
(`per_model_providers: [groq, google, mistral]`, `model_limits`), and a by-name group gets at least
`allowance // consumers` of its pool.

Per deployment, live config before -> after `--apply --write`: `codestral` rpm 1 -> 31 (Mistral says 125
for codestral-2508), `oss-groq`/`cloud-fast` 1 -> 10 (30 for gpt-oss-120b, shared with the snippet lane),
`smart-reserve`, `minimax`, `deep-review`, `nemo-mistral`, `nemotron-ultra-nim` 1 -> 2 (NIM 40 among 18
consumers), `gemini`/`vision`/`auto` 1 -> 5, `flash-lite`/`critic` 1 -> 7, `gemma26`/`cheap`/`flash-25`/
`flash-3`/`flash-lite-31` 1 -> 15, `ministral8` 1 -> 188, `ministral` 1 -> 750; every lane link rpm popped.
`devstral` and `mistral` are gone (see the devstral task): they had a zero allowance at Mistral.

Probe, two 2,500-token requests 3 s apart per group, 2026-09-23 21:11 UTC: `smart-reserve` 200/200,
`minimax` 200/200 (second served by `bulk`), `deep-review` 200/200 (second by `agent`), `gemma26`,
`flash-lite`, `flash-lite-31`, `codestral`, `oss-groq`, `cloud-fast` 200/200 on themselves. Before, the
same probe on `codestral` at 20:33 UTC: 200, then 429 "No deployments available" in 4.8 s.

Installed 2026-09-23 ~20:34 UTC on LXC 104 by `rig/.provider-limits-policy.py`, `rig/.provider-limits-model-plan.py` and `rig/.provider-limits-stream-deadline.py`, then the normal path: `model-plan --verify` (proposal, exit 0), `model-plan --apply --write` ("Proxy restart: ok"). model-plan md5 9039299e -> 446af247 (repo == host), stream_deadline.py efb44f27 (repo == host). Prisma query-engine RSS after each restart 27-33 MB.
