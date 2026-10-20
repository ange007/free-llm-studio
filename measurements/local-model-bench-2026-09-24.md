# Local-model candidates on llm-local, second pass (run 2026-09-23 12:13-13:21 UTC)

This extends [local-model-bench-2026-09-23.md](local-model-bench-2026-09-23.md): same host (CT 110), the
same harness (`local-model-bench.py`), prompts, graders, num_ctx 8192 and stop rule. The method and setup
are described there and not repeated. Raw results: `local-model-bench-2026-09-24.jsonl`.

Seven candidates: the four that the first run pulled and did not reach (deepseek-r1:8b, deepseek-coder-v2:16b,
ministral-3:8b, qwen3:14b), and three pulled for this run (phi4:14b, granite4.1:3b, granite4.1:8b).

## Short version

- **Nothing beats `granite4:tiny-h` on the job it does.** Three models tie it on tool calls (5/5):
  ministral-3:8b, granite4.1:3b and granite4.1:8b. None of them is faster. tiny-h reads a 6k prompt at
  157 tok/s. The best of the three, granite4.1:3b, reads at 80 tok/s, and the two 8B models at 33 tok/s.
  tiny-h generates 23.3 tok/s against 16.4 and 7.0-7.1. Its KV cache at 8192 is 119 MiB against 640 MiB to
  1.2 GiB. `granite4:tiny-h` stays on `code-local`, `fast-local` and `agent`.
- **`ministral-3:8b` is the only model measured on this host with 5/5 tools and 5/5 code.** It is a
  candidate for a slower "smart" fallback on short prompts: 3-7 s per tool call and 6-45 s per code answer.
  It is not a candidate for anything that reads a long prompt. At 33.5 tok/s, a 6k prompt takes 3 minutes
  to read.
- **`granite4.1` is a dense model, and it pays for that in KV cache.** At num_ctx 8192, granite4.1:3b
  allocates 640 MiB and granite4.1:8b 1.2 GiB, 5.4x and 10x tiny-h's 119 MiB. granite4.1:3b reads at half
  tiny-h's speed and scores 5/5 tools and 3/5 code. It is smaller on the GPU (3063 MB against 4293), but
  worse on every measure the roles depend on.
- **Three models cannot take a tool call at all.** In `/api/show`, deepseek-r1:8b, deepseek-coder-v2:16b
  and phi4:14b do not list `tools`. Ollama answers any request with a `tools` array with `does not support
  tools`. Every local lane serves agent rooms, so these models have no use here. On the owner's call, they
  were skipped and then deleted from CT 110.
- **phi4:14b does not have phi4-mini's problem. It has a worse one.** phi4-mini had a tool template and
  wrote its calls as text (0/5). phi4:14b's Ollama template has no tool section at all (no `.Tools`), so
  Ollama refuses the request before any model runs. The larger model cannot do better, because the
  template gives it no way to make a call.
- **The floor refused qwen3:14b (and phi4:14b, deepseek-coder-v2:16b) at 8192 for this whole session.**
  The first run's verdict table said "admitted". The same loads need the same memory today. What changed is
  the host: 12.2-13.4 GB available against ~17 GB then. qwen3:14b needs 10,638 MB, which would leave
  1610-2697 MB, below the 4096 floor. It was retried through the floor every 3 minutes, and not measured (see
  "What was not measured").
- **A prompt cut to 4096 crashed the runner twice.** The 10k-fact test crashed the runner on deepseek-r1:8b
  and on ministral-3:8b. The journal logged `signal arrived during cgo execution` and the client got `model
  runner has unexpectedly stopped`. The first run could not explain that signature (one crash, 00:32 UTC on
  2026-09-23). It is now reproduced twice on a truncated prompt. The two granite4.1 models did not crash,
  but they lost the fact and made up an answer ("Lima", "session").

## Results

Same columns as the 09-23 table, with granite4:tiny-h's row from that run for comparison.

| model | params | load s | GTT MB | KV at 8k | prompt tok/s ~1.5k | ~6k | gen tok/s | tools | code | read p50 / p90 |
|---|---|---|---|---|---|---|---|---|---|---|
| **granite4:tiny-h** (09-23) | 6.9B (hybrid MoE) | 13.0 | 4293 | **119 MiB** | **154** | **157** | **23.3** | **5/5** | 4/5 | **248 s / 424 s** |
| granite4.1:3b | 3.4B dense | 6.5 | 3063 | 640 MiB | 116 | 80 | 16.4 | 5/5 | 3/5 | 484 s / 825 s |
| ministral-3:8b | 8.9B dense | 12.7 | 6798 | 1.1 GiB | 46 | 33.5 | 7.1 | 5/5 | **5/5** | 1161 s / 1981 s |
| granite4.1:8b | 8.8B dense | 16.5 | 6468 | 1.2 GiB | 47 | 32.5 | 7.0 | 5/5 | 4/5 | 1197 s / 2042 s |
| qwen3:14b | 14.8B | refused by the floor at 8192 | | (floor: 1280 MB) | | | | not measured | not measured | |

All measurements were undisturbed: no gateway load evicted a bench model during this run. Every loaded model
was fully offloaded (`37/37`, `35/35`, `41/41`). Prompt token counts were 1324-2034 and 5217-6553.

**Time per tool call** (5 calls, the first includes the warm-up): granite4.1:3b 1.9-4.9 s, ministral-3:8b
2.9-7.4 s, granite4.1:8b 4.3-12.0 s. tiny-h took about 4 s in the first run. All three models passed all
five cases with the right tool and argument.

**Code failures** (from the raw answers): granite4.1:3b's `snake_to_camel` capitalised the first word, and
its hex regex had no anchors. granite4.1:8b's regex had only the end anchor (`/#(?:[0-9a-f]{3}){1,2}$/i`,
which matched `x#fff`). ministral-3:8b passed all five.

**KV cache, dense against hybrid** (Ollama's allocation at num_ctx 8192, from the journal): tiny-h 119 MiB,
granite4.1:3b 640 MiB, ministral-3:8b 1.1 GiB, granite4.1:8b 1.2 GiB. For the dense models the floor's
estimate matched the allocation: 640 against 640, 1280 against 1.2 GiB, 1088 against 1.1 GiB. The 16x
overestimate filed on 09-23 affects only the hybrid model.

### Models without a tool capability: skipped

| model | `/api/show` capabilities | what happened |
|---|---|---|
| deepseek-r1:8b | `completion`, `thinking` | measured before the pre-filter existed (1); 0/5 tools: `does not support tools`, in 0.1 s |
| deepseek-coder-v2:16b | `completion`, `insert` | refused by the floor at 8192 (needs 11,164 MB: weights 8492 + KV 2160 + 512; would leave 1913) and not tried at 4096, because it has no tools |
| phi4:14b | `completion` | refused by the floor at 8192 (needs 10,745 MB: weights 8633 + KV 1600 + 512; would leave 2615). The template has no tool section |

(1) deepseek-r1:8b's other numbers, for the record: 8.0 s load, 5429 MB GTT, KV 1.1 GiB, 50.9 / 33.8 tok/s
at ~1.5k / ~6k, 7.3 tok/s generation. Code was 4/5 with think off (the regex had no anchors). With think on
it was 1/5: 4 of 5 tasks hit the 3072-token budget, at about 515 s each, and returned nothing. Its speed
matches qwen3:8b's from the first run (33 / 7.4), as its identical floor shape predicted. The harness now
reads `/api/show` first. A model without `tools` gets one `no-tools` row and is not loaded
(`--include-no-tools` overrides).

### The fact at the start of a 10k-token prompt, no num_ctx sent

Same as before: Ollama used 4096 and logged `truncating input prompt limit=4096 prompt=8804..10767 keep=4
new=4096`.

| outcome | models |
|---|---|
| answered, fact lost | granite4.1:3b ("Lima"), granite4.1:8b ("session") |
| runner crashed after 121-128 s (`signal arrived during cgo execution`, then `model runner has unexpectedly stopped`) | deepseek-r1:8b, ministral-3:8b |

## Host and safety during the run

- Sampler on serv1 every 10 s, and checked before every request. PSI memory `full avg10` peaked at 0.19.
  The memory stop rule never came close.
- **Heat was the tight margin.** k10temp sat at 95 C, the rule's threshold, for most of the deepseek-r1
  think-on phase (59 of 60 samples in one 10-minute window). amdgpu reached 96 C in 3 isolated samples.
  Nothing stayed *above* 95 for a minute, so the run was not stopped. The first run peaked at 94 C. The CPU
  was probably at its thermal limit and clocking down. deepseek-r1:8b's speeds still match qwen3:8b's from
  the first run, so no loss of speed was visible.
- `ollama-watchdog.timer` was paused by the harness and was `active` again after the run and after every
  retry. The floor (md5 `c832dffe`, `OLLAMA_FLOOR_MB=4096`) and the drop-in directory (`10-free-llm.conf`,
  `20-gpu.conf`) were read only. The gateway was not touched.
- Disk on CT 110: 36 GB free (53% used) at the start. It was 20 GB free (74%) after pulling phi4:14b,
  granite4.1:3b and granite4.1:8b, and 42 GB free (45%) after `ollama rm deepseek-r1:8b
  deepseek-coder-v2:16b phi4:14b`. Nothing else was deleted. Models left: granite4:tiny-h, granite4.1:3b,
  granite4.1:8b, ministral-3:8b, qwen3:14b, qwen3:4b.
- The PHP grader ran on a static PHP 8.5.8 CLI (static-php-cli), because the box running the harness had
  no PHP. The first run used PHP 8.5.

## What was not measured

- **qwen3:14b.** The floor refused it at num_ctx 8192 on all 16 attempts: once in the run at 13:09 UTC, then 15 retries every 3 minutes from 13:28 to 14:08
  UTC. The host had 12.2-13.4 GB available, and it needs 10,638 MB plus the 4096 floor. Its tool, code and
  speed results are unknown. The first run's "admitted at 8k and 16k" held only for that run's headroom.
  Measuring it needs about 2 GB more free host memory, not a change to the floor.
- **deepseek-coder-v2:16b at 4096.** Not tried. It has no tool capability, so on the owner's call it was
  skipped instead.
- **phi4:14b's code and speed.** Not loaded (refused by the floor, then skipped for no tools). Whether it
  would write a call as text, as phi4-mini did, was not tested. Through Ollama's API it cannot make a call
  either way.
- Flash attention with a q8_0 KV cache, and prompt speed past ~6.5k tokens: still not measured, as in the
  first run.

## Recommendation

No change to the roles recommended on 09-23: `granite4:tiny-h` for `code-local`, `fast-local` and
`agent`.

If a second, slower local model is wanted for short prompts that need better code, use `ministral-3:8b`:
5/5 tools, 5/5 code, 3-7 s per tool call, 6.8 GB GTT. It costs about 2.5 GB more GTT than tiny-h, and with
`OLLAMA_MAX_LOADED_MODELS=1` it would evict tiny-h on each switch (12.7 s load). granite4.1:3b and :8b
add nothing that tiny-h or ministral-3:8b does not already do better. They can be deleted (7.4 GB).
