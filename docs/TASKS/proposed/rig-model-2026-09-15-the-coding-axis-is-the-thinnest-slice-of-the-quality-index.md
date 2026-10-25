---
id: rig-model-2026-09-15-the-coding-axis-is-the-thinnest-slice-of-the-quality-index
project: free-llm-studio
source: measurement
severity: minor
evidence:
  - "Measured live on the gateway, `/etc/litellm/quality-index.json`, 2026-09-15: 545 entries, sourced
    `benchlm` (430), `evalplus` (111), `manual` (4), refreshed 0.6 days before measurement. Per-axis
    coverage: `overall` 434, `knowledge` 325, `reasoning` 275, **`coding` 259** - the axis this rig's own
    `code`/`review` tiers weight most is the one the index covers least, at just under half the file."
  - "158 of the 545 entries carry at least one axis marked `imputed` in the entry itself - `model-catalog`'s
    own comment names the risk this shape creates: 'gemini-3.5-flash-lite is not gemini-3.5-flash, and
    inheriting its score picks it for the wrong tier' - an imputed score is a sibling's score standing in,
    which is the exact failure mode the code already guards against for name matching but cannot guard
    against for the imputed value itself."
  - "Against the live catalogue: 1144 models total, 293 carry any quality score at all (26%). The 116
    unmeasured-for-tool-calling models overlap this gap - a model can be quality-scored and tool-unmeasured,
    or tool-measured and quality-blind, and the planner's own ranking (`weighted_score`) has to fall back
    silently whichever way it lands."
  - "Filed alongside, not instead of, `rig-model-2026-09-15-public-benchmark-catalogues-for-the-unmeasured-
    pool` (proposed/) - that task found OpenRouter's own API answers tool-calling directly for 43 of our 51
    OpenRouter-basket models (independently re-verified live against `https://openrouter.ai/api/v1/models`,
    2026-09-15: 446 models returned, 377 declare `tools` support). Quality is a separate question from that
    task's own focus and the coding-axis gap is specific enough to name on its own."
acceptance: "the coding axis's coverage is raised measurably above its current 259-of-545 (259-of-1144-
  catalogue, functionally), by adding a coding-specific source (the research task's own finding that only
  Artificial Analysis and BFCL carry anything code-relevant is the starting point, not necessarily the
  answer) or by tightening what counts as a valid impute for that axis specifically; and the 158
  imputed-axis entries are visible to whoever reads the index as imputed, not silently equal in confidence
  to a measured one - a consumer already distinguishing tried-and-failed from never-tried (see the sibling
  task on `tools_ok`) should be able to do the same for measured-vs-imputed quality."
generated_by: measurement
proposed_on: 2026-09-15
priority: P2
estimate_h: 4
triage: "quality-index.json 258/544 entries have `coding`; only coverage half remains (imputed marker exists) (2026-10-13)"
---

# The axis the code lanes care about most is the one measured least

`quality-index.json` is in good shape overall - 545 entries, refreshed daily, three real sources rather
than one. But it is not evenly built: `overall` and `knowledge` are well covered, `reasoning` less so, and
`coding` - the axis `code` and `review`, the two tiers doing the rig's actual work, weight hardest - sits
at 259 of 545, under half.

That thinness is not visible from the tiers' own numbers today: a tier asks for a `coding` score, gets
one whether it was measured or imputed from a sibling model's number, and has no way to tell which
happened without reading the raw index by hand, which is how this gap was found in the first place -
by reading it, not by a report naming it.
