---
id: free-llm-core-2026-10-22-a-model-one-word-short-of-its-rating-key-is-not-merged
project: free-llm-studio
source: measurement
severity: low
priority: P3
estimate_h: 2
depends_on: []
evidence:
  - "LXC 104, 2026-10-22, after the matcher commits of the branch feat/rating-match-audit: these free or included ids are probably a rated model and stay unrated because the matcher never crosses a word the other side lacks: cloudflare `@cf/nvidia/nemotron-3-120b-a12b` (AA/BenchLM `nemotron-3-super-120b-a12b`: the same family, the same 120b-a12b, `super` dropped); opencode-zen `jev-1.13` / `jev-1.13-free` (BenchLM `Jev 1.13.0`: no score of its own, decision-system benchmarks only); opencode-zen `muse-wonder-1.0` (BenchLM `Muse Wonder`, no score); mistral `magistral-medium-latest`, `magistral-small-latest` (BenchLM `Magistral Medium`/`Small`, 45.0 and 44.0, no version in the key: the moving alias of a line whose only key has none is read as no answer, which is what stopped `gemini-pro-latest` meeting the 2023 Gemini Pro)."
  - "Not a matcher gap: BenchLM lists `apodex-1.1-mini`, `gpt-5.3-codex-spark`, `laya`, `jev-1.13.0`, 684 rows in all with no score of their own (displayScore 0, a handful of raw benchmarks); 13 of them now get one from their raw benchmarks, the rest have fewer than two fitted categories or only decision-system / speech benchmarks."
acceptance: "Decide per case, with the owner: (a) a size tail that is equal on both sides (`120b-a12b`, a mixture's total and active count) may let ONE word differ when the vendor directory and the other words agree and no other key has the size - or a hand-typed index row (`source: manual`) names it; (b) a moving alias of a line with exactly one key and a release date inside the last year is read as that key (family); (c) nothing for the BenchLM rows with no score. Each decision gets a case in tests/rating-match.py with the pair it must not merge with."
generated_by: the agent that audited why served models have no rating
proposed_on: 2026-10-22
---

# Models one word away from a rated key

The matcher refuses to add or drop a word that tells models apart (`gemini-3.5-flash-lite` does not inherit `gemini-3.5-flash`), and that is why these stay unrated. They are listed here, with
the evidence for each, so a person decides rather than the code guessing. None is a served lane model today.
