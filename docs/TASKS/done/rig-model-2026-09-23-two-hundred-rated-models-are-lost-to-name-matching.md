---
id: rig-model-2026-09-23-two-hundred-rated-models-are-lost-to-name-matching
project: free-llm
source: analysis
severity: moderate
evidence:
  - "docs/model-rating-sources.md (5537c21 (archive: «docs: which external model ratings are worth feeding the planner»)), measured against the committed model-catalog.json: of 669
    chat deployments with no quality rating, 221 are rated by BenchLM and lose their rating only because
    `model-catalog`'s `enrich()` cannot match the name. Examples: `deepseek-v4-flash` against BenchLM's
    `-0731` suffix, a leading `~`, dated snapshots. LMArena rates 85 more that BenchLM does not. 363
    have no source at all, and those are mostly old or small NIM models."
  - "quality-index-build has two further faults. If the BenchLM fetch fails while EvalPlus succeeds, the
    index is rewritten from 553 entries to about 115, so one failed download shrinks what the planner
    knows. And EvalPlus's results.json was last modified on 2024-12-26, yet it still fills the coding
    score for 111 entries, and nothing flags that as stale."
  - "Licence. The code says BenchLM is MIT. benchlm.ai/data now says CC BY-NC 4.0, and building a product
    on it requires a licence. Using it for our own routing is non-commercial. Shipping the fetcher in the
    public free-llm-core is an open question for the owner."
acceptance: "at least 150 of the 221 BenchLM-rated deployments get a rating on the live host through a
  name matcher that uses OpenRouter's `canonical_slug`/`hugging_face_id` as the mapping backbone, with
  every family-level (not exact) match marked and down-weighted; a failed or shrunken source download
  (< 50% of its previous rows) leaves the previous index in place and says so; EvalPlus is either dropped
  or carries its age into the index; and the BenchLM licence question has a written decision."
generated_by: analysis
proposed_on: 2026-09-23
status: done
outcome: "fixed and proven live on the gateway (LXC 104), per this file's own 'Outcome' section:
  rating_match.py matches via OpenRouter canonical_slug/hugging_face_id, marking family matches and
  down-weighting them 0.85. Live rebuild rated 201 of 210 previously-unrated deployments (177 exact, 24
  family) against the acceptance's threshold of 150. Stale-not-empty proven with --force-fail/
  --force-shrink on all six sources (index held at 812, old copy kept, rc=1). EvalPlus kept with its
  2024-12-26 staleness marked. LMArena added as gap-fill only, never outranking BenchLM. model-plan
  --verify ran clean, config.yaml unchanged. The BenchLM CC BY-NC licence question is explicitly left as
  the owner's decision (carried into this triage's owner-questions list), which does not block closing
  the technical acceptance already met."
---

# Two hundred rated models are lost to name matching

The owner asked for external model ratings for the models whose providers give no quality signal. The
research found that the rig already fetches the most useful source. What it lacks is the ability to
recognise the models in it.

Order of work, from the doc:
1. **Matching.** Use OpenRouter `/api/v1/models` (public) for `canonical_slug` and `hugging_face_id`,
   and normalise the suffixes (dates, `-0731`, `~`, `:free`).
2. **Stale-not-empty per source.**
3. **Add LMArena's `text_style_control` coding / `webdev` / `agent` categories**, only as gap-fill,
   never above BenchLM's agentic score. This needs `pyarrow` on the gateway.
4. **Optionally, OpenRouter `/api/v1/benchmarks`**, which relays Artificial Analysis under CC BY 4.0.
   Its real response is still unverified, because it answers 401 without a key.

Our own measurement always wins over any external score. The best use of an external rating is choosing
which unmeasured models `model-score` measures next.

## Outcome (2026-09-23, installed on the gateway, LXC 104)

Installed by `rig/.two-hundred-rated-models-are-lost-to-name-matching.py --host --venv`. md5 repo == host:
`rating_match.py` 1fd4cd12…, `quality-index-build` 5a22e228…, `model-catalog` 6b33dd40…,
`provider-discover` 2b63a129….

- **Matching.** New shared module `devtools-stacks/litellm/rating_match.py`
  (`/usr/local/lib/free-llm/`), used by `model-catalog` and `provider-discover`. OpenRouter's
  `/api/v1/models` (`id`, `canonical_slug`, `hugging_face_id`, `name`) is cached in
  `/etc/litellm/ratings/aliases.json` next to every name each index key answers to. Every catalogue row now
  carries `matched_as` (`exact`/`family`) and `matched_by`. A family match is multiplied by 0.85 on the row
  itself, with `rating_weight` and `quality_published` next to it.
  The set is frozen before the change: 210 unrated chat deployments in the live catalogue that BenchLM
  covers by a date-stripping match. (The 221 came from the committed catalogue, measured the same way.)
  After a live rebuild, 203 of the 210 are still listed and **201 are rated: 177 exact, 24 family**.
  Two are still unrated. `~anthropic/claude-fable-latest` is refused on purpose, because a moving alias
  with no version number is not matched. `Qwen2.5-Coder-32B-Instruct` has only an EvalPlus pass rate.
  Across the whole catalogue 535 of 1,155 deployments are rated.
- **Stale-not-empty.** Each source is cached in `/etc/litellm/ratings/<source>.json` and the index is built
  from those caches. On the live host, `--force-fail` and `--force-shrink` were run for each of benchlm,
  openrouter, evalplus, lmarena-text, lmarena-webdev and lmarena-agent. In all twelve runs the index stayed
  at 812 → 812 entries and the output said which copy was kept. The original defect was replayed in a
  sandbox: the BenchLM cache wiped and BenchLM down gave 122 entries, which is under half of 812, so the
  whole-index guard kept the old index (rc=1).
- **EvalPlus** is kept, with its age. It is marked `as_of 2024-12-26, stale` on the rows it alone rates and
  `sources: [..., evalplus@2024-12-26]` where it fills a gap. It fills no score today: it shares only 5
  models with the live index, under the 10 needed to fit a scale.
- **LMArena** (text coding / webdev / agent) is used only to fill gaps. It is fitted over 44 / 47 / 17
  shared models and counts at a net weight of 0.80. It filled 62 gaps in BenchLM rows and added 258 models
  BenchLM lacks. pyarrow lives in its own venv, `/opt/free-llm-ratings`. The fingerprint of LiteLLM's uv
  tool environment was the same before and after (7eb826b5…, 131 dists).
- `model-plan --verify` ran read-only with rc=0, and config.yaml was the same file before and after.

Side effects the owner should know about:
- Google `-preview` models now match their release as `family`, so `gemini-3.1-pro-preview` goes from
  67 to 56.9 and `gemini-3-flash-preview` from 65 to 55.2.
- Ten ratings came from the old prefix fallback and were wrong: flash-lite, tts and image variants, and
  `-customtools`/`-contributor` inheriting the base model. They are gone.
- `Command A+` / `Command-R+` now have keys of their own. Before, `+` was stripped, and they shared a key
  with `Command A` / `Command-R`.

Not done, left open: weighting by BenchLM `evidenceStatus` (the value is recorded as `evidence` but not
used), lowering the weight of a stale source (it is only reported), logging a prior/measurement
disagreement larger than 25 points, and OpenRouter `/benchmarks` (needs a key).

## BenchLM licence: the owner's decision, not taken here

BenchLM's data is CC BY-NC 4.0 now: "building a product on it requires a license". Fetching it to route
our own gateway is non-commercial use. The open question is what the public free-llm-core ships.

1. **Keep the BenchLM fetcher in the public core, with attribution.** The code is ours. Each user
   downloads the data themselves and nothing of BenchLM's is redistributed. The attribution line is
   printed and stored in `ratings/state.json`. The risk is that BenchLM might count a published router
   built on their numbers as "building a product on it". Ask BenchLM to be sure.
2. **Move the BenchLM source out of the public core** into the private rig, or make it opt-in and off by
   default. The core then ships only CC BY sources (LMArena, and OpenRouter/Artificial Analysis once
   verified). This is licence-clean, but a fresh core install gets much thinner ratings: BenchLM is 442
   of the 812 index keys and the only source of `agentic` for most of them.
