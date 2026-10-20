---
id: rig-model-2026-09-23-the-ollama-watchdog-reloads-the-model-it-probes
project: free-llm
source: measurement
severity: medium
depends_on: []
evidence:
  - "Since rig/.the-local-model-has-one-window.py every gateway row for Ollama asks num_ctx 8192
    (`fast-local`, `bulk-fb*`, `fast-fb*`, `plan-paid-fb*` for qwen3:4b; `agent`, `code-local`)."
  - "`ollama-watchdog` on LXC 110 (timer every 10 min, md5 655dee627ea71d09704a7d77239ae83b, same as
    devtools-stacks/litellm/ollama-watchdog) probes `/api/chat` with `qwen3:4b` and
    `\"think\":false` but no `options.num_ctx` - so Ollama's default 4096."
  - "2026-09-22 21:50:29 UTC: `Starting ollama-watchdog.service`, then in the same second
    `ollama-floor: load allowed: qwen3:4b at num_ctx 4096`, then `KvSize:4096` and a new `model weights`
    line - evicting the num_ctx 8192 instance the gateway rows had loaded 30 s earlier. Ollama reloads a
    model whenever num_ctx changes, so each probe costs the next gateway call a reload (2.3-3.8 s here,
    140-165 s under memory pressure as measured on 2026-09-22)."
acceptance: "The watchdog probe carries `\"options\":{\"num_ctx\":8192}` (or reads the value from the same
  place the gateway rows do). Proven by one watchdog run while qwen3:4b is resident at 8192: no new
  `model weights` line in the Ollama journal and `ollama-floor` logs no `load allowed` for it."
generated_by: measurement
proposed_on: 2026-09-23
---

# The Ollama watchdog reloads the model it probes

Not fixed with the rest because LXC 110 was running a benchmark and its files were off limits. The fix
is one field in the probe's JSON body; the repo copy and the installed copy are identical today.

## Result 2026-09-24

The probe now names the lanes' own model and context: /etc/default/ollama-watchdog on LXC 110 sets
OLLAMA_WATCHDOG_MODEL=granite4:tiny-h and OLLAMA_WATCHDOG_CTX=8192, and the script sends num_ctx
(default 8192). Before, the probe loaded qwen3:4b at Ollama's default 4096 every ten minutes and evicted
the lanes' model. A floor refusal is still logged as "not a wedge" (seen once during the install, while
another load was in flight). ollama-watchdog md5 0c5ed280 (repo == LXC 110).
