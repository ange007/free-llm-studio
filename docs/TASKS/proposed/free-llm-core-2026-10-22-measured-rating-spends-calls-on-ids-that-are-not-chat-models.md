---
id: free-llm-core-2026-10-22-measured-rating-spends-calls-on-ids-that-are-not-chat-models
project: free-llm-studio
source: measurement
severity: low
priority: P3
estimate_h: 3
depends_on: []
evidence:
  - "LXC 104, 2026-10-22: measured-rating.json holds 34 records, 4 `done` and passed (modelscope Nex-N2.5-Pro 11/12 review items, opencode-go longcat-2.5-preview-free 10/12, beam-free 11/12, space-bunny 11/12; every one 7/7 checks, tools yes) and 30 `inconclusive` with no tool verdict: google gemini-3-pro-image(-preview), gemini-3.1-flash-image, gemini-embedding-*, gemini-3.8-flash-tts; mistral voxtral-*-transcribe-*, voxtral-mini-tts-*, mistral-embed*; nim nemotron-3.5-embed-*; groq allam-2-7b; modelscope Qwen-Image-Edit, ERNIE-4.5-VL."
  - "An `inconclusive` record is measured again after INCONCLUSIVE_HOURS (3). The journal of 2026-10-21/22 shows every hour 2-3 of them tried again (`voxtral-mini-transcribe-3: inconclusive tools=None calls=3`), the unknown-modality cap UNKNOWN_PER_RUN is 2 a run: 3 calls x 2 a run is up to 140 calls a day spent to learn again that an embedding model does not call a tool. spend 2026-10-21: google 45 calls, mistral 96."
  - "The share cap is a tenth of the provider's daily allowance and a measurement needs 22 calls: cohere (100 a day) has 10, llm7 20, openrouter 5, orcarouter 5 - the journal says `its day's share of the allowance (10% of 100) is spent: 10 calls left, 22 needed` every run. Those providers' models can never be measured, whatever the share is spent on."
  - "Of the 222 unrated ids of the free and included accounts left after the matcher work of 2026-10-22, 88 are not chat models by their names (embed, rerank, tts, transcribe, ocr, image, moderation, guard) and about 130 are chat-capable and in no rating source."
acceptance: "(1) An id the catalogue row's data does not call a chat model but whose NAME says it is not (a registry word list, `model_words.not_chat`: embed, rerank, tts, transcribe, ocr, moderation, guard, image) is dropped at the listing step like `NOT_CHAT_TYPES` rows, with no call spent. (2) An id that ends `inconclusive` at the tool gate twice in a row is remembered as not chat for 30 days (a record field, not a name), and `--list` says so. (3) The share cap is per provider and can say a different tenth where the allowance is small: `measured_rating_share` accepts a map {provider: share}; a provider whose capped share can never reach one measurement (22 calls) is named once in the journal as `cannot be measured at this share`, not every run. (4) A test for each in tests/test_measured_rating.py; `--dry-run` on 104 lists no embedding, tts or image id."
generated_by: the agent that audited why served models have no rating
proposed_on: 2026-10-22
---

# measured_rating keeps paying for ids that are not chat models

`measured_rating` is on (shadow off, hourly timer, policy `measured_rating_shadow: false`). It is the rig's answer for a model no source rates: a tool gate, 7 checks and 12 review items, a pass makes
the model a late audition link of `lead`, `review` and `plan`. It works: four free models passed on 2026-10-18/19. But 30 of its 34 records are ids that are not chat models, and each of them is paid for
again every three hours; and the providers with a small stated allowance (cohere, llm7, openrouter, orcarouter) never get a measurement at all because a tenth of their day is under 22 calls.

What it costs and what is left (the same audit, 2026-10-22, 104):

- One measurement is 3 calls at the tool gate plus 22 (12 review, 7 checks, 3 spare) = 25 calls. The ~130 chat-capable unrated ids of the free and included accounts are about 3300 calls: NIM (32 ids)
  800 calls of its 57,600 a day, modelscope (14) 350 of 2,000, google (13), opencode-zen (14, included/free), github_copilot (12, scarce - the purse), cohere (12, 100 a day: out of reach), mistral (17,
  paused until 2026-11-01: HTTP 402). At MAX_MODELS_PER_RUN 3 an hour that is 43 hours of runs for the lot if nothing blocks.
- A pass is an audition, not a number: the planner still shows these models unrated and never heads a lane with one. `free-llm-core-2026-10-22-a-measured-pass-is-no-rating` is the follow-up.
