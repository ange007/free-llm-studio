---
id: rig-model-2026-09-23-the-floor-reserves-16x-the-kv-cache-a-hybrid-model-uses
project: free-llm
source: measurement
severity: minor
depends_on: []
evidence:
  - "ollama-floor md5 `c832dffe` computes the KV cache as `layers * kv_heads * (k_len + v_len) *
    KV_BYTES * num_ctx` from `/api/show`, counting every block as an attention layer."
  - "Its own `verdict()`, called on CT 110 on 2026-09-23: `granite4:tiny-h at num_ctx 8192 needs 6466 MB
    (KV 1920)`. Ollama's journal for the same load: `msg=\"kv cache\" device=Vulkan0 size=\"119.4 MiB\"`,
    GTT +4293 MB in total. The estimate is about 16x the real KV cache."
  - "For a plain transformer the same formula is right: qwen3:8b, estimate 1152 MB, journal 1.1 GiB."
  - "granite4:tiny-h is the model measurements/local-model-bench-2026-09-23.md recommends for all three
    local roles, so it is the one the floor will be judging."
acceptance: "For granite4:tiny-h at num_ctx 8192 and 16384, the floor's KV figure is within 25% of the
  journal's `kv cache` size for the same load, and qwen3:8b's figure does not change. Proven by the floor's
  log line beside the journal line for each load."
generated_by: measurement
proposed_on: 2026-09-23
---

# The floor reserves 16x the KV cache a hybrid model uses

A hybrid (Mamba + attention) model keeps a KV cache only in its attention blocks. The shape is in the
GGUF metadata `/api/show` returns (per-layer head counts, or the SSM keys for the recurrent blocks). The
error is on the safe side, so it costs admissions, not stability. Measured KV sizes for this model:
87.4 MiB at 4096 and 119.4 MiB at 8192. The floor reserves 1920 MB at 8192 and 3840 MB at 16384.

## Result 2026-09-24

It did more than over-reserve: with the host at 8.4-9.3 GB available, the 1920 MB estimate refused every
load of granite4:tiny-h, the model all three local lanes (code-local, fast-local, agent) run on - the
spend log showed 0 of 4 local answers in six hours. `/api/show` cannot tell the formula which layers carry
a KV cache on a hybrid (granitehybrid: block_count 40, head_count 12, head_count_kv null, ssm.* fields), so
the fix is a measurement rather than a better formula: after every successful load ollama-floor reads the
model's real size back from `/api/ps` and records it per (model, num_ctx) in
/var/lib/ollama-floor/observed.json; the next verdict uses that plus a 256 MB margin, and the formula is
only the first guess for a model never seen. Seeded with the bench's measurement (GTT +4293 MB); the first
real load then recorded 4389 MB itself. Verdict for the same load: 4656 MB (was 6466). Live: tiny-h
resident at num_ctx 8192, code-local / fast-local / agent answered 200 through the gateway in 0.9-4.3 s.
ollama-floor md5 53006bb0 (repo == LXC 110).
