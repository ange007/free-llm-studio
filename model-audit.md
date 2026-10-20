<!-- згенеровано model-audit-report, 2026-09-14 09:00 -->

# Model audit

## nim — 82 models
  appeared:    nvidia/nemotron-parse-2.0, z-ai/glm-5.3-flash
  disappeared: minimaxai/minimax-m3

## openrouter — 445 models
  appeared:    deepseek/deepseek-v4-flash-vision-exp:batch, deepseek/deepseek-v4.1-flash, inception/mercury-2.5, inclusionai/ling-3.0-flash-vl, inclusionai/ling-3.0-flash-vl:free, inference-net/schematron-v2-small, inference-net/schematron-v2-turbo, mistralai/codestral-2508:batch, mistralai/ministral-8b-2512:batch, mistralai/mistral-large-2512:batch, mistralai/mistral-medium-3.1:batch, mistralai/mistral-small-2603:batch, nex-agi/nex-n2.5-mini:free, nex-agi/nex-n2.5-pro:free, sakana/fugu-max, sakana/fugu-ultra-v2, z-ai/glm-5.2:batch, z-ai/glm-5.3:batch, ~openai/gpt-astra-latest, ~openai/gpt-luna-latest, ~openai/gpt-sol-latest, ~openai/gpt-terra-latest
  disappeared: inception/mercury-2.5-preview, minimax/minimax-m2.7:free, minimax/minimax-m3:free, nex-agi/nex-n2-mini, nex-agi/nex-n2-pro, nousresearch/hermes-4-70b, ~openai/gpt-latest

## openrouter-free — 22 models
  appeared:    inclusionai/ling-3.0-flash-vl:free, nex-agi/nex-n2.5-mini:free, nex-agi/nex-n2.5-pro:free
  disappeared: minimax/minimax-m2.7:free, minimax/minimax-m3:free

## google — 40 models
  appeared:    —
  disappeared: —

## mistral — 46 models
  appeared:    —
  disappeared: —

## groq — 14 models
  the first snapshot, nothing to compare with

## Our config against reality
  ⚠️ the provider no longer has:
     mistral-large -> mistral/mistral-large-2512 (mistral)
     minimax -> nvidia_nim/minimaxai/minimax-m3 (nim)
     deep-review -> nvidia_nim/deepseek-ai/deepseek-v4-pro (nim)
     devstral -> mistral/devstral-medium-latest (mistral)

## What to do next
  - run new free models through `oh-model-bench <names>` before adding them;
  - remove what disappeared from the config, or it eats time at every fallback;
  - check a new model's limits in the provider's console: a TPM below ~25k makes it
    unusable for an agent step (our request is ~22k tokens).
