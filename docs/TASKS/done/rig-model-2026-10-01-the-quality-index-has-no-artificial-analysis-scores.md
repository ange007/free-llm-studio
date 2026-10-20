---
id: rig-model-2026-10-01-the-quality-index-has-no-artificial-analysis-scores
project: free-llm
source: owner
severity: important
evidence:
  - "Owner, 2026-10-01: nemotron-3-super and nemotron-3-ultra are different models, and both are rated on
    artificialanalysis.ai/leaderboards/models and openrouter.ai/rankings."
  - "/etc/litellm/quality-index.json (BenchLM + LMArena) has no row for nemotron-3-super-120b-a12b,
    nemotron-3-ultra-550b-a55b, deepseek-v4-pro or deepseek-v4-flash. The planner led `strong` with the unrated
    nemotron-3-super:free."
  - "Artificial Analysis Intelligence Index, read 2026-10-01: GLM-5.3 45, Kimi K3 44, DeepSeek V4 Pro 36, DeepSeek V4
    Flash 35, Qwen3.8 27B 34, Kimi K2.7 Code 26, Nemotron 3 Ultra 23, Gemini 3.5 Flash-Lite 22, Nemotron 3 Super 13,
    gpt-oss-120B 12, gpt-oss-20B 10. The two models that served most failed rooms (gpt-oss-20b 23, nemotron-3-super 19
    of 55) are near the bottom."
  - "docs/research (6356879 (archive: «docs: which external model ratings are worth feeding the planner»), 2026-09-23) already recommended OpenRouter's GET /api/v1/benchmarks?source=artificial-analysis
    (agentic|coding|intelligence; any OpenRouter key, 30/min, 500/day) as the id-mapping spine, and AA's own API as
    optional. Neither was built."
acceptance: "(1) quality-index-build reads AA agentic, coding and intelligence indexes through the OpenRouter benchmarks
  endpoint (or AA's API if the relay lacks a model), mapped by OpenRouter model id, with source and date per row; (2)
  matching never crosses variant or size (super != ultra != nano, flash != flash-lite, 20b != 120b); unmatched models
  stay unrated and are listed; (3) AA and BenchLM scales are normalised before they are combined, with the rule
  documented; (4) after a rebuild, nemotron-3-super, nemotron-3-ultra and deepseek-v4-* have rows; (5) the weekly
  rebuild keeps them fresh; licence/attribution noted as for BenchLM; (6) tests for the mapping and the no-cross-
  variant rule."
generated_by: owner
proposed_on: 2026-10-01
---

# The quality index has no Artificial Analysis scores

The planner ranks room lanes by an index that cannot see the models it uses most, so habit wins over quality.

## Outcome (2026-10-01, built and proven on a copy; NOT yet installed on the gateway)

Code: `devtools-stacks/litellm/quality-index-build` (the source, the scale rule and the matching rule are in its
docstring), `rating_match.py` (META gains `aa`), tests `tests/test_quality_index_artificial_analysis.py`
(13 tests; full tier 1 green on LXC 109 slot `aa-index`). Install:
`rig/.the-quality-index-has-no-artificial-analysis-scores.py`.

Real endpoint shape, measured on 104 with one call per task_type (HTTP 200 each): `{"data": [100 rows], "meta":
{"as_of", "version", "source", "source_url", "citation", "model_count", "task_type"}}`; a row is
`{source, model_permaslug, display_name, intelligence_index, coding_index, agentic_index, pricing}`, and the
indexes the task_type is not about are null. The three top-100s overlap (131 distinct models), so rows are
merged by permaslug.

Acceptance: (1) read through OpenRouter, mapped by permaslug, source and date per row (`aa`, `sources`,
`updated`); AA's own API is not used (no key, and the relay had every model needed). (2) matching never crosses
variant or size (`same_variant` on top of the exact matcher; tests for super/ultra/nano, flash/flash-lite,
20b/120b); AA models that cannot be placed go to state.json `aa_unplaced` (0 on 2026-10-01) and `--unrated`
lists the catalogue ids still unrated. (3) the scale rule is in the docstring: a line fitted per category over
shared models, a straight line to the origin below the shared range, the mean with a published BenchLM figure,
AA alone where BenchLM is missing or imputed. (4) on a copy build, `nemotron-3-super` (53.5, AA-only),
`nemotron-3-ultra` (55.5) and `deepseek-v4-pro/-flash` (67.1 / 62.5) have rows. (5) `every` is 6.5 days, so the
existing `model-refresh` keeps it fresh; the attribution is written to state.json. (6) tests as above.

Still to do by hand: run the install script on 104, then `quality-index-build --refetch --unrated`.
