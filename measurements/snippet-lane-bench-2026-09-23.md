# The `snippet` lane: which small-limit routes write code from a bare spec, and whether rooms gain from it (2026-09-23)

Harness: `snippet-lane-bench.py` (this directory). It sends the five `CODE_TASKS` of
`local-model-bench.py` (3 Python with hidden asserts, 1 PHP, 1 JS regex, graded by running the answer)
through the gateway, one bare completion each, with **the exact prompt `write_code` sends**
(`devtools-stacks/snippet-mcp/write_code.py`: its system prompt and its `## Task / ## Language / ##
Output` layout), `max_tokens` 2048, temperature 0.1, `disable_fallbacks: true`, two repetitions. Run from
devtools with conversation-mcp's key; graded on the workstation (python, node) with PHP in
`php:8.3-cli` on the app host, 15:55-16:45 UTC. Raw rows, graded: `snippet-lane-bench-2026-09-23.jsonl`
(the last 10 rows are the size probes). The pilot's per-room rows: `snippet-lane-pilot-2026-09-23.jsonl`.

Every candidate was a row of the `snippet` chain while it was measured, called by its link name, so the
route, the key and the router settings are the ones the lane uses.

## Short version

- **codestral-2508 (mistral) is the head: 10/10, p50 0.9 s, and it takes a 9.5k-token request.** It is
  the same model the planner already put at the head of `fast`, and the mistral account served 15 calls
  today against a documented 2,000.
- **Groq is fast and correct and has a per-minute ceiling below the lane's cap.** gpt-oss-120b 10/10 at
  1.0 s, qwen3.8-27b 10/10 at 0.3 s. Both refused the 9.5k request with Groq's own "Request too large":
  `Limit 8000, Requested 9903` (gpt-oss-120b TPM) and `Limit 7000, Requested 11098` (qwen3.8-27b input
  TPM). Both took the 4.9k request. The policy says `provider_tpm: groq 6000` and
  `provider_request_cap: groq 13000`; neither is what Groq answered (filed).
- **llm7 is the volume behind them.** codestral-latest 8/10 at 1.3 s (both misses are the PHP task: it
  renamed `snake_to_camel` to `snakeToCamel` against "keep every name"), GLM-5.3-Flash 7/10 at a p50 of
  15.7 s and a worst case of 109 s. Both took the 9.5k request.
- **granite4:tiny-h is 4/10 with this prompt**, against 4/5 with the local bench's own prompt. It failed
  py-ipv4 (accepts `01.2.3.4`), the PHP task and the regex (`/^#([a-f0-9]{3}){1}([a-f0-9]{6}){1}$/i`
  matches neither form) on both repetitions. It is the floor because it never rate-limits, not because it
  is good; the 9.5k request was refused by the router's own pre-call check (`max_input_tokens 6144`), not
  truncated.
- **Three candidates could not be measured today.** gemini-3.1-flash-lite: 10 of 10 calls and three size
  probes answered HTTP 503 "This model is currently experiencing high demand". devstral-medium-latest: 10
  of 10 answered Mistral's 429 "Rate limit exceeded" while codestral on the same key answered every call
  in the same minutes. gemma-4-26b: 2/10, the rest 503s and a timeout; its 6,000-token request cap is
  below the lane's anyway. None of the three is in the chain.

## Results

`P` pass, `x` answered and failed the grader, a number is the HTTP status. Latency is per call, answered
calls only.

| link | route | py-ipv4 | py-fix | py-merge | php-camel | js-regex | pass | p50 s | max s |
|---|---|---|---|---|---|---|---|---|---|
| snippet (head) | mistral/codestral-2508 | P P | P P | P P | P P | P P | **10/10** | 0.92 | 3.3 |
| fb1 (bench order) | gemini/gemini-3.1-flash-lite | 503 503 | 503 503 | 503 503 | 503 503 | 503 503 | 0/10 | - | - |
| fb2 | groq/openai/gpt-oss-120b | P P | P P | P P | P P | P P | **10/10** | 1.02 | 11.2 |
| fb3 | llm7 codestral-latest | P P | P P | P P | x x | P P | 8/10 | 1.34 | 2.2 |
| fb4 | mistral/devstral-medium-latest | 429 429 | 429 429 | 429 429 | 429 429 | 429 429 | 0/10 | - | - |
| fb5 | groq/qwen/qwen3.8-27b | P P | P P | P P | P P | P P | **10/10** | 0.33 | 1.0 |
| fb6 | llm7 GLM-5.3-Flash | P x(empty) | P P | P P | x x | P P | 7/10 | 15.7 | 109 |
| fb7 | gemini/gemma-4-26b-a4b-it | 503 503 | 503 503 | 408 503 | x x | P P | 2/10 | 43.7 | 44.0 |
| fb8 | ollama_chat/granite4:tiny-h | x x | P P | P P | x x | x x | 4/10 | 5.0 | 19.2 |

Prompt size of these tasks: 172-261 tokens by the gateway's counter; answers up to 395 tokens (898 for
GLM, 2045 for gemma's failed PHP answer).

**At the lane's cap.** One py-fix request padded with read-only context, counted by the gateway at
9,570 tokens (the probe asked for 5,800; the padding estimate was wrong and is fixed in the harness), and
a second at 4,855:

| route | 9,570 | 4,855 |
|---|---|---|
| codestral-2508 | 200, 0.9 s | - |
| llm7 codestral-latest | 200, 1.3 s | - |
| llm7 GLM-5.3-Flash | 200, 26 s | - |
| groq gpt-oss-120b | 429 TPM `Limit 8000, Requested 9903`, after 31 s of retries | 200, 0.9 s |
| groq qwen3.8-27b | 429 ITPM `Limit 7000, Requested 11098`, after 73 s of retries | 200, 0.9 s |
| gemini-3.1-flash-lite | 503 | 503 |
| granite4:tiny-h | 400 from the router's pre-call check, 0.02 s | - |

The 31-73 s are LiteLLM retrying a 429 inside one link. The lane's rows carry `num_retries: 0` for that
reason: the chain is the retry.

## The chain that was installed

`rig/.snippet-lane-config.py`, on LXC 104: `snippet` = codestral-2508 (weight 20) + gpt-oss-120b standby
(weight 1), then `snippet-fb1` gpt-oss-120b, `fb2` llm7 codestral-latest, `fb3` groq qwen3.8-27b, `fb4`
llm7 GLM-5.3-Flash, `fb5` granite4:tiny-h. No provider appears twice in a row. The tool's cap is 6,000
prompt tokens by the gateway's counter plus 2,048 of output, which every link except the two Groq ones
takes at any rate, and the Groq ones take once a minute each.

## What was not measured

- Google's real daily allowances. `model_capacity` says 1,000 a day for the two flash-lite models and 20
  for the others. Nothing here checked that against Google, and the one flash-lite measured answered 503
  all afternoon.
- Quality beyond five small tasks. Ten calls per route separate "works" from "does not" and no more; the
  order among the 10/10 routes is by latency and per-minute ceiling, not by quality.

## The pilot: does handing the code to the lane take load off the room's own lane? (16:08-19:52 UTC)

Four real small jobs in `components/pie-js`, each run as a room from scratch in its own canvas worktree
(throwaway branch; every room, tree and branch was deleted afterwards): **rdp** (Ramer-Douglas-Peucker
next to `simplifyPath` in `packages/core/src/path.ts`, which says it has none), **color** (hex parse and
format helpers), **exif** (a test file for `readExifOrientation`, which has none) and **filename** (a
regex-heavy file-name sanitiser for exports). One room at a time, all on lane `code` (switched before the
first message, so every step carries a spend-log header naming the room), 120 iterations, a 45-minute cap.
Pass is a hidden acceptance test run in the room's tree afterwards, never shown to the room (for exif: the
room's own test file must pass on the untouched code and fail on at least 3 of 4 mutants of `exif.ts`).

- **A** - the `default` profile: no tool.
- **B** - `default` plus the snippet MCP server (`snippet_write_code`) and the skill's text in the
  profile's system suffix. The brief is word for word A's; the room decides.
- **C** - as B, plus one sentence at the end of the brief telling it to write the new code with
  `snippet_write_code`, save it, run the tests and fix what fails.

Agent steps are the room's own calls of 2,000 prompt tokens or more (the canvas title call, ~550 tokens,
is left out; A and the first two B rooms had one, the rest were created without autotitle).

| task | arm | agent steps | prompt tokens | worker calls (served by) | worker prompt tokens | wall s | hidden test |
|---|---|---|---|---|---|---|---|
| rdp | A | 14 | 445,124 | 0 | 0 | 165 | pass |
| color | A | 21 | 748,707 | 0 | 0 | 150 | pass |
| exif | A | 21 | 834,671 | 0 | 0 | 586 | FAIL (own test file fails 5 of 11 on the untouched code) |
| filename | A | 43 | 1,767,441 | 0 | 0 | 1216 | pass |
| rdp | B | 20 | 858,387 | 0 | 0 | 165 | pass |
| color | B | 43 | 1,846,041 | 0 | 0 | 1036 | pass |
| exif | B | 26 | 1,078,398 | 0 | 0 | 946 | pass (mutants 4/4) |
| filename | B | 102 | 4,357,244 | 0 | 0 | 2701 (cap) | pass |
| rdp | C | 27 | 1,089,368 | 1 (codestral-2508) | 1,982 | 226 | pass |
| color | C | 27 | 1,141,115 | 2 (codestral-2508) | 2,292 | 1442 | FAIL (`#0f08` alpha, `#12345678` round-trip) |
| exif | C | 77 | 3,379,063 | 2 (codestral-2508) | 821 | 2701 (cap) | pass (mutants 4/4) |
| filename | C | 27 | 1,081,706 | 1 (codestral-2508) | 1,364 | 1232 | pass |

| arm | agent steps | prompt tokens | worker calls | wall s | hidden tests |
|---|---|---|---|---|---|
| A (no tool) | 99 | 3,795,943 | 0 | 2,117 | 3/4 |
| B (tool offered) | 191 | 8,140,070 | 0 | 4,848 | 4/4 |
| C (tool directed) | 158 | 6,691,252 | 6 | 5,601 | 3/4 |

Main-lane steps were served by nim (nemotron-3-super, glm-5.3) and openrouter-free (nemotron-3-super
free) in every arm: A 86/13, B 139/52, C 117/41. The six worker calls all went to mistral's
codestral-2508, 6,459 prompt and 5,233 completion tokens in total - 0.1% of arm C's main-lane prompt
tokens.

What this says:

- **Offered, the tool is not used.** Four rooms out of four with `snippet_write_code` in their tool list
  and the skill's text in their system prompt never called it (arm B). The shipped design depends on the
  main model choosing to delegate, and on this lane it does not.
- **Used, it takes nothing off the main lane.** The worker call replaces the model's own writing of the
  code, which is output tokens in one step. Every step is 20-80k prompt tokens of history and tool schema;
  the room still reads the files, pastes the returned code into `file_editor` (writing it out a second
  time), runs the tests and fixes them. Arm C took 158 steps against A's 99. Nothing here suggests fewer.
- **The noise is larger than any effect this could have.** B is A's mechanics exactly (no call was made),
  and it took 1.9x A's steps and 2.1x its tokens: a slow glm-5.3 fallback (up to 469 s a call, filed
  separately), condensations, and concurrent rooms on the same nim account. Four tasks a side cannot
  resolve a difference under about 2x, so "no reduction" is the finding, not "a 20% reduction was ruled
  out".
- **Offering it costs every step.** The first agent step was 19,366-19,485 prompt tokens in A and
  19,701-19,876 in B and C: about +350 tokens on every step of a room that mounts the server, used or not.
- **Pass rate did not move.** 3/4, 4/4, 3/4. The one C failure is in the code the room committed; whether
  the worker's version or the room's later edit carried the bug was not established before the tree was
  deleted.
