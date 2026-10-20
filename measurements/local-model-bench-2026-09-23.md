# Local-model candidates on llm-local, measured 2026-09-23

Which small models are worth keeping on CT 110 (`llm-local`) as the last link of the gateway's chains, and
what one of them can actually do there. Twelve models were measured the same way; four were pulled and not
measured, because the run met its stop rule before it reached them (see "What was not measured").

Raw results: `local-model-bench-2026-09-23.jsonl` (one JSON record per model and phase). Harness:
`local-model-bench.py`; hypervisor sampler: `local-model-bench-sampler.sh`.

## Short version

- **Keep `granite4:tiny-h` and move all three local roles to it.** 5/5 tool calls, 4/5 code, the fastest
  prompt reading measured (154-157 tok/s, and it does not fall between 1.5k and 6k tokens), 23 tok/s
  generation, a KV cache of 119 MiB at num_ctx 8192. Every other model is slower, worse at tools, or both.
- **The two models now serving `code-local` and `fast-local` fail at the job the rooms need.**
  `qwen2.5-coder:7b` scored 5/5 at code and **0/5 at tool calls**: it writes the right call as JSON text,
  which Ollama does not turn into `tool_calls`. With `think: false`, as the gateway sends it, `qwen3:4b`
  still reasoned into the answer. It hit the 1024-token cap on all 5 code tasks (0/5) and took 21-40 s per
  tool call. `qwen3:4b-instruct-2507` is the same size and the same speed: 2-6 s per tool call, 5/5 tools, 3/5 code.
- **A local model cannot serve a room's request.** Real room prompts are p50 38,887 and p90 66,360 tokens.
  Even at the best measured prompt speed, only reading them takes 248 s and 424 s. That is before the first
  output token and against 120-300 s gateway timeouts, and 8192 context cannot hold them anyway: the prompt
  is cut without notice (next point). A local model can answer short requests only.
- **A prompt longer than num_ctx is cut from the front, without an error, and the model then answers
  anyway.** All 11 models tested lost a fact placed at the start of a 10k-token prompt. Several invented an
  answer ("Neptune", "Oslo", "You have been hacked."). On three models (gemma3:4b, qwen3:4b-instruct-2507,
  and qwen3:4b on one of two tries) the truncated request **never returned**: the runner sat idle with the
  model loaded until it was restarted. One more (qwen3:1.7b) crashed its runner.
- **The watchdog kills long requests.** Its 90 s probe waits behind any request longer than 90 s
  (`OLLAMA_NUM_PARALLEL=1`), and then it restarts Ollama. That happened three times during this run
  (23:37, 23:48, 00:09 UTC), each time killing the request in flight.

## Setup

- CT 110 on serv1: Ryzen 5 PRO 5675U, Vega 7 iGPU through Vulkan (RADV RENOIR), GTT 15.7 GB, host 32 GB
  with swap nearly full, 4 cores and 6144 MB for the container. Ollama 0.21.2, `OLLAMA_MAX_LOADED_MODELS=1`,
  `OLLAMA_NUM_PARALLEL=1`, ollama-floor md5 `c832dffe` (the version that computes the KV cache from the
  model's shape), `OLLAMA_FLOOR_MB=4096`. The drop-in directory held only `10-free-llm.conf` and
  `20-gpu.conf` before and after.
- All models Q4_K_M from the Ollama registry. Every model was fully offloaded to Vulkan: the journal said
  `offloaded N/N layers to GPU` for all twelve.
- The gateway kept using the host during the run, and its loads evicted the bench model 6 times. Each of
  those measurements was repeated once; the raw file marks with `disturbed` the ones disturbed twice.
  phi4-mini's `disturbed` flags are an artefact: the harness compared `phi4-mini` with Ollama's
  `phi4-mini:latest`, took every request as evicted, and ran each one twice. The comparison is fixed.

## Method

Same fixed prompts for every model, temperature 0, seed 1, num_ctx 8192 (what the gateway's local lanes
send) unless stated.

1. **Load**: through the floor's port, so its verdict is part of the result; wall time of the load; GTT
   before and after (`/sys/class/drm/card0/device/mem_info_gtt_used`); from the journal, layers offloaded,
   `model weights`, `kv cache`, `compute graph`.
2. **Speed**: a record-log filler prompt of ~1.5k and ~6k tokens (the exact count per tokenizer is in the raw
   file: 1310-2034 and 5154-6554). A random nonce at the start of each prompt defeats the prompt cache. Prompt
   tok/s is `prompt_eval_count / prompt_eval_duration`. Generation is 256 tokens after a short prompt.
3. **Tool calls**: `/api/chat` with three tools (`read_file`, `run_tests`, `search_code`) and 5 prompts,
   the last one a follow-up to a tool result. A pass means a parsed `tool_calls` entry with the right tool
   and the expected argument. A call written as text in `content` is a fail, because a client gets no call.
4. **Code**: 5 tasks, graded by running the answer: Python `is_valid_ipv4` (12 hidden asserts), a bug fix
   of `moving_average` (4 asserts), `merge_intervals` (5 asserts), a PHP `snake_to_camel` in one return
   statement (4 checks, PHP 8.5 CLI), and a JS regex literal for CSS hex colours (10 strings, node). The
   graders were checked first against a known-correct and a known-wrong answer for each task.
5. **Context**: a ~10k-token prompt with `The secret deployment codeword is PELICAN-4471.` at its start,
   sent **without** num_ctx, then the question at the end. Recorded: the context Ollama used, the journal's
   `truncating input prompt` line, and whether the answer contains the codeword. A request not answered in
   420 s is recorded as `hung` and Ollama is restarted.
6. **Thinking models** (qwen3): tools and code with think off and again with think on (budget 3072 tokens
   for code). The gateway strips thinking from the answer, but the time is still spent.

The stop rule was checked before every request, from serv1: memory PSI `full avg10` above 5 for more than
30 s while the bench model is resident, or a sensor above 95 C for more than a minute. For the run,
`ollama-watchdog.timer` was paused and restored afterwards; it was `active` when checked at the end.

## Results

GTT is the increase at num_ctx 8192 (weights + KV + compute graph). "Read p50/p90" is how long only
reading the gateway's real p50 (38,887) and p90 (66,360) room prompts would take at the model's ~6k prompt
speed. Measured rates fall with length, so real times would be longer still.

| model | params | load s | GTT MB | KV at 8k | prompt tok/s ~1.5k | ~6k | gen tok/s | tools | code | read p50 / p90 |
|---|---|---|---|---|---|---|---|---|---|---|
| **granite4:tiny-h** | 6.9B (hybrid MoE) | 13.0 | 4293 | 119 MiB | 154 | **157** | **23.3** | **5/5** | 4/5 | **248 s / 424 s** |
| qwen3:1.7b | 2.0B | 2.9 | 1603 | 896 MiB | **220** | 120 | **27.0** | 5/5 (on 5/5) | 2/5 (on 2/5) | 324 s / 553 s |
| gemma3:4b | 4.3B | 6.6 | 3155 | 334 MiB | 118 | 109 | 13.4 | no tools in its template | 2/5 | 357 s / 610 s |
| qwen2.5-coder:3b | 3.1B | 5.9 | 2551 | 576 MiB | n/a (1) | 90 | 18.0 | 0/5 (5 as text) | 4/5 | 434 s / 741 s |
| granite4:micro | 3.4B | 7.2 | 3063 | 640 MiB | 112 | 82 | 16.2 | 5/5 | 2/5 | 477 s / 813 s |
| llama3.2:3b | 3.2B | 6.4 | 3454 | 896 MiB | 129 | 78 | 17.1 | 3/5 | 2/5 | 497 s / 849 s |
| ministral-3:3b | 3.8B | 6.7 | 3900 | 832 MiB | 99 | 59 | 14.9 | 5/5 | 4/5 | 660 s / 1127 s |
| qwen3:4b-instruct-2507 | 4.0B | 5.5 | 3134 | 1.1 GiB | 84 | 46 | 13.5 | 5/5 | 3/5 | 851 s / 1452 s |
| qwen3:4b (now `fast-local`) | 4.0B | 5.3 | 3134 | 1.1 GiB | 84 | 46 | 13.5 | 5/5 (on 5/5) | **0/5** (on 2/5) | 853 s / 1455 s |
| qwen2.5-coder:7b (now `code-local`) | 7.6B | 15.0 | 5485 | 448 MiB | 58 | 43 | 8.2 | **0/5** (5 as text) | **5/5** | 900 s / 1536 s |
| qwen3:8b (now `agent`) | 8.2B | 8.9 | 5429 | 1.1 GiB | 51 | 33 | 7.4 | 5/5 (on 5/5) | 4/5 (on 3/5) | 1171 s / 1999 s |
| phi4-mini | 3.8B | 8.5 | 4449 | 1.0 GiB | 105 (2) | n/a (1) | 13.9 | 0/5 (3 as text) | 3/5 | - |

(1) Invalid: an eviction retry resent the identical prompt, it came from the prompt cache, and it "read" at
20,899 and 30,260 tok/s. The harness now changes the nonce on a retry; these two were not re-measured.
(2) Disturbed twice.

"(on n/5)" is think on. For the qwen3 models think on did not help. qwen3:1.7b and qwen3:4b hit the
3072-token budget on 2 and 3 of the 5 code tasks and returned nothing. qwen3:8b scored 3/5 with think on
against 4/5 with it off. Tool calls with think on cost 3-10x the time: qwen3:8b took 4-11 s per call with
think off and 17-67 s with it on.

**Why the tool failures fail.** qwen2.5-coder:3b and :7b answered all five with the right call, but as
text: `{"name": "read_file", "arguments": {"path": "src/app/config.py"}}`. phi4-mini did the same on 3 and
described the action in prose on 2. llama3.2:3b called `read_file` for a search, with path
`/parse_invoice`, and after a tool result it made up the file's contents instead of calling a tool.
gemma3:4b is refused by Ollama: `does not support tools`.

**Code failures are the models' own.** Examples from the raw answers: a "fixed" `moving_average` with the
same off-by-one, a PHP function without the `function` keyword, `/^[0-9a-fA-z]{3,6}/i`.

### The fact at the start of a 10k-token prompt, no num_ctx sent

Ollama used 4096 for every model; the journal logs `vram-based default context ... default_num_ctx=4096`.
It cut every prompt to 4096 from the front (`truncating input prompt limit=4096 prompt=10274 keep=4
new=4096`) and returned HTTP 200.

| outcome | models |
|---|---|
| answered, fact lost | qwen3:1.7b ("SIGNATURE"), qwen2.5-coder:3b, llama3.2:3b, phi4-mini ("Oslo"), ministral-3:3b ("Neptune"), granite4:micro, granite4:tiny-h ("Team"), qwen3:4b, qwen2.5-coder:7b ("You have been hacked.") |
| no answer in 420 s, runner idle, Ollama restarted | gemma3:4b, qwen3:4b-instruct-2507, qwen3:4b (first of two tries) |
| runner crashed (`model runner has unexpectedly stopped`) | qwen3:1.7b (first of two tries) |
| not tested (run stopped) | qwen3:8b |

No model recalled the fact. The same kind of hang, after a 5m50s request, occurred with ministral-3:3b
earlier in the run. It left the model in `Stopping...` for 8 minutes until the watchdog restarted Ollama.

### Real room requests (gateway, read-only)

From `LiteLLM_SpendLogs`, successful calls, 2026-09-19 21:10 to 2026-09-22 21:07 UTC, 3700 calls:

| | p50 | p75 | p90 | p99 | max | share ≤ 4k | ≤ 8k | ≤ 16k | ≤ 32k |
|---|---|---|---|---|---|---|---|---|---|
| prompt tokens | 38,887 | 58,363 | 66,360 | 77,044 | 94,600 | 31.2% | 33.1% | 35.1% | 41.8% |

By alias: `review` p50 47,683 (1316 calls), `plan` 59,554 (699), `code` 49,683 (264), `bulk` 15,139 (140).
The requests the local models actually served in those three days were all small, with p90 at most 242
tokens: `agent` 69 calls and `fast-local` 6, plus the fb slots.

Two things in the gateway's config at the time it was read, for whoever owns it. The three
`ollama/qwen3:4b` fallback slots (`bulk-fb5`, `fast-fb5`, `plan-paid-fb2`) sent no num_ctx, so they ran at
4096 while declaring `max_input_tokens: 262144`. They also used the `ollama/` (generate) route, not
`ollama_chat/`. The lanes were being changed to one shared num_ctx 8192 while this ran; that change was
not re-read here.

### Floor verdicts at num_ctx 8192 and 16384

Computed by calling the floor's own `verdict()` on CT 110 with host available at 14,466 MB. Host
memory moved between 2.4 and 14.5 GB during the run, so these verdicts hold only for that moment:

| model | 8192 | 16384 |
|---|---|---|
| deepseek-coder-v2:16b | admitted: needs 11,164 MB (KV 2160), 5,867 would remain | **refused**: needs 13,324 MB (weights 8492 + KV 4320 + 512), 3,707 would remain |
| qwen3:14b | admitted: 10,638 MB, 6,377 would remain | admitted: 11,918 MB, 5,097 would remain |
| ministral-3:8b | admitted: 7,343 MB | admitted: 8,431 MB |
| deepseek-r1:8b | admitted: 6,647 MB | admitted: 7,799 MB |
| granite4:tiny-h | admitted: 6,466 MB (**KV 1920**) | admitted: 8,386 MB (KV 3840) |

**The floor overestimates a hybrid model's KV cache by about 16x.** For granite4:tiny-h at 8192 it
reserves 1920 MB, and Ollama allocated 119.4 MiB. Most of that model's layers are Mamba layers with no KV
cache, and the floor's formula counts every layer as attention. For qwen3:8b the same formula gives 1152 MB
against a measured 1.1 GiB, which is right.

## Host and safety during the run

- 469 samples from serv1. Highest readings: k10temp 94 C (never above 95), amdgpu 88 C. Memory PSI `full
  avg10` was above 5 in 20 samples, with a maximum of 23.2; host swap was at 0-2.4 GB free.
- The first attempt was halted at 21:28 UTC on 2026-09-22 when PSI full reached 11.42. That spike was a
  gateway load of `qwen3:4b` at num_ctx 32768 (2.3 GiB weights + 4.5 GiB KV) with host swap full, not the
  bench. The stop rule was then narrowed to "while a bench model is resident".
- **The run stopped at 03:15 UTC on 2026-09-23**: PSI full above 5 for more than 30 s, 5.70 at the trigger,
  with qwen3:8b (5.4 GB GTT) resident and host MemAvailable at 5.6 GB. The bench model was unloaded and the
  watchdog timer restored.
- One Ollama crash not caused by the bench: at 00:32:34 UTC, while loading `qwen2.5-coder:7b` for a
  gateway request, Ollama exited with `signal arrived during cgo execution` and systemd restarted it. It is
  the only such line in three days of journal. The cause was not established.

## What was not measured

- **deepseek-r1:8b, ministral-3:8b, deepseek-coder-v2:16b, qwen3:14b**: pulled, not run. The stop rule
  fired during qwen3:8b. Their floor verdicts are above. The owner asked specifically about DeepSeek in
  place of qwen3, and there is no measured answer yet. deepseek-r1:8b's floor figures match qwen3:8b's
  exactly (6647 / 7799 MB, KV 1152 / 2304), consistent with it being the same Qwen3-8B shape. Its speed is
  therefore probably close to qwen3:8b's, but that is an inference, not a measurement.
- **qwen3:8b's context test**, and valid prompt speeds for qwen2.5-coder:3b (~1.5k) and phi4-mini (~6k).
- **Flash attention with a q8_0 KV cache** (asked for the top two models at 8k and 16k): not run. It
  would have followed the model runs.
- **Prompt speed past ~6.5k tokens**: not measured. The read-time column extrapolates from ~6k.
- `granite3.3:8b`: skipped for disk; granite4 supersedes it.
- `qwen3-coder`: exists only at 30b (18.6 GB), too big for this host. `granite4:small-h`: 19.5 GB, too big.

## Recommendation

Roles, for whoever changes the gateway (this run did not):

| role | now | recommended | why, measured |
|---|---|---|---|
| `fast-local` and the fb slots | qwen3:4b | **granite4:tiny-h**; `qwen3:4b-instruct-2507` if a smaller one is wanted | qwen3:4b with think off: 0/5 code, 21-40 s per tool call. tiny-h: 5/5, 4/5, 4 s per call, 3.4x the prompt speed at 6k |
| `code-local` | qwen2.5-coder:7b | **granite4:tiny-h** | coder-7b: 0/5 tool calls (text), 43 tok/s. tiny-h: 5/5 tools, 4/5 code, 157 tok/s |
| `agent` | qwen3:8b | **granite4:tiny-h**, qwen3:8b as the second | same 5/5 tools; tiny-h reads 4.7x faster (157 vs 33 tok/s) and generates 3x faster (23.3 vs 7.4) |

The watchdog's probe model (`qwen3:4b` now) would move with `fast-local`.

Disk on CT 110 (Ollama's sizes, 61 GB in the models directory, 8.6 GB free of 79 GB):

| keep | GB | delete | GB | undecided: pulled, not measured | GB |
|---|---|---|---|---|---|
| granite4:tiny-h | 4.2 | gemma3:4b (no tools) | 3.3 | deepseek-r1:8b | 5.2 |
| qwen3:4b-instruct-2507 | 2.5 | phi4-mini (0/5 tools) | 2.5 | ministral-3:8b | 6.0 |
| qwen3:8b | 5.2 | qwen2.5-coder:3b (0/5 tools) | 1.9 | deepseek-coder-v2:16b | 8.9 |
| qwen2.5-coder:7b, until `code-local` moves | 4.7 | llama3.2:3b (3/5, 2/5) | 2.0 | qwen3:14b | 9.3 |
| qwen3:4b, until `fast-local` and the fb slots move | 2.5 | granite4:micro (tiny-h is better on every measure) | 2.1 | | |
| | | ministral-3:3b (same scores as tiny-h, a third of its speed at 6k) | 3.0 | | |
| | | qwen3:1.7b (2/5 code) | 1.4 | | |

Deleting the second column frees 16.2 GB. Nothing was deleted by this run.
