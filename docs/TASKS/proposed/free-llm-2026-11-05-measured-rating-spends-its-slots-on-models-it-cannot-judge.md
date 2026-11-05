---
id: free-llm-2026-11-05-measured-rating-spends-its-slots-on-models-it-cannot-judge
project: free-llm-studio
status: proposed
priority: P2
severity: moderate
source: measurement
estimate_h: 4
files: core/litellm/measured_rating.py, tests/test_measured_rating_slots_2026_11_05.py
check: rig/slot-test <slot> tests/test_measured_rating_slots_2026_11_05.py
evidence:
  - "2026-11-05 LXC 104: measured-rating is live (providers.yaml measured_rating_shadow: false since 2026-10-18; passes become audition links). Store: 41 models, 8 with a verdict (n=19 over 22 calls), 33 inconclusive after 3 calls (tool gate not answered)."
  - "MAX_MODELS_PER_RUN = 3 goes to the newest listed ids, mostly embedding/TTS/image models of unknown modality (183 of 602 listed); the 19:00 run measured 3, all inconclusive."
  - "qualifies() refuses any model with a public rating, so no measured model can be compared with a public rating; mistral-code-latest (321 calls, 9 rooms, merged 0.12) has free: None in the catalogue and is never measured; ollama_cloud's 10 % of a 100-call day (10) is below one measurement (22)."
  - "The one passer with room data (opencode beam-free) has 1 room, merged_rate 0.01."
acceptance: "tests/test_measured_rating_slots_2026_11_05.py: unknown-modality ids (embedding, tts, transcribe, image) are dropped before the tool gate; models already serving a lane are measured first; a provider whose daily share is below one measurement is said so and skipped without spending calls; a calibration list of >= 10 publicly rated models is measured with the same test and the pass rate vs public rating is written to the store; fails before the change and passes after it."
---

# Measured rating spends its slots on models it cannot judge

The own-rating job is live, but its three slots an hour go to models that are not chat models, it can never be checked against public ratings,
and it never measures the unrated models the lanes already use. Fix the order and add a calibration set, so its passes mean something.
