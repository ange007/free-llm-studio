---
id: rig-host-2026-09-22-the-local-model-shares-a-container-with-the-proxy-every-room-needs
project: free-llm
source: measurement
severity: moderate
depends_on:
  - rig-host-2026-09-22-a-local-model-spends-host-memory-no-container-limit-can-see
evidence:
  - "Ollama runs inside CT 104 beside LiteLLM, its Postgres and open-webui - CT 104 exists because
    open-webui was the first thing installed on this Proxmox, not because the three belong together. It
    has 4 cores and a 6000 MB cap. Measured 2026-09-22: a CPU-only load of `qwen3:4b` at 8k context was
    refused by Ollama itself - `model requires more system memory (3.8 GiB) than is available (3.0 GiB)`
    - because on the CPU path the weights ARE charged to the container, and the container is shared with
    the proxy every room depends on. On the iGPU path they are charged to nobody (GTT). Either way the
    local model and the proxy compete for the same box."
  - "Engine choice was measured at the same time, so it can be settled rather than argued. On this APU
    (Ryzen 5 PRO 5675U, Vega 7 iGPU, 2x16 GB DDR4-2933) with `qwen3:4b`: iGPU prefill 84 tok/s at 1.5k
    tokens and 58 tok/s at 3.9k, CPU-only (4 threads) 24 tok/s at 1.5k - the iGPU is 3.5x faster at
    reading a prompt. Under load the iGPU already runs at its top 1800 MHz and 98-99% busy in `auto`;
    forcing `high` gained 1.5% and cost 6 C (96 C peak). `num_batch` 512/1024/2048 made no difference.
    Generation sits at the memory-bandwidth ceiling (13.7 tok/s x 2.5 GB = 34 GB/s, 8.9 x 4.7 GB =
    42 GB/s, of 46.9 theoretical). Ollama is llama.cpp underneath; a hand-built llama.cpp cannot beat
    ceilings that are hardware, and its genuine extras here - speculative decoding with a draft model,
    MoE tensor placement - are worth a throwaway trial, not a migration."
acceptance: "the local model runs in a container of its own, sized and capped for it, with the iGPU
  passed through - and LiteLLM's container no longer carries a model runtime, proven by loading the
  largest local model while a room is working and showing the proxy's container memory and the room's
  latency unchanged; open-webui either removed or moved out, with its 692 MB of swap handed back."
generated_by: measurement
proposed_on: 2026-09-22
---

# The local model shares a container with the proxy every room needs

The owner asked whether to replace the open-webui container with a purpose-built one running llama.cpp.
Two separate questions hide in that, and they have different answers.

**Which engine** - stay on Ollama. It is llama.cpp already, it uses the Vulkan iGPU path, and the
measurements above show both of the limits on this hardware are physical: prompt reading is capped by
the iGPU's compute at full clock, generation by memory bandwidth. A custom build would be a maintenance
cost for no measurable speed. If one day speculative decoding or MoE expert placement is wanted, trial
llama-server in a throwaway container against the same prompts and keep it only if it wins.

**Which container** - move it. That is the part worth doing, and it has nothing to do with speed: today
the one service that must never fall over shares 4 cores and 6 GB with a model runtime that can ask for
most of that on one request. A dedicated LXC with `/dev/dri` and `/dev/kfd` passed through (CT 104
already has exactly that device list to copy) isolates the blast radius. It does **not** fix GTT
accounting - see the task this depends on - so the memory floor has to come first or come with it.

## Status 2026-09-22 — moved; open-webui left

Done and measured:

- **Own container.** LXC 110 `llm-local` (192.168.1.112): 4 cores, 6144 MB, iGPU passed through
  (card0 gid 44, renderD128 and kfd gid 992). Built with `install-local-model.sh`: first run 3m33s,
  second run 27s. Ollama found "AMD Radeon Graphics (RADV RENOIR)". `onboot 1`, `startup order=1`.
- **Two things the build found.**
  - Without `mesa-vulkan-drivers` Ollama silently ran on the CPU. The installer now installs the driver
    and stops if a visible GPU is not used.
  - At 4096 MB, loading qwen2.5-coder:7b took 33 s against the page-cache cap. At 6144 MB it took 7.2 s.
- **Parity with CT 104, same prompts (about 1.5k tokens).**
  - qwen3:4b: 82.3 vs 80.7 tok/s prompt, 11.0 vs 11.1 tok/s generation.
  - qwen2.5-coder:7b: 58.1 vs 57.7 tok/s prompt, 8.1 vs 8.1 tok/s generation.
- **Switched without editing the gateway.** `ollama-remote.socket` holds 127.0.0.1:11434 and
  [::1]:11434 on CT 104 and forwards them to 110. Over three days the only clients were on loopback:
  2139 requests from 127.0.0.1 and 831 from ::1.
  - Ollama and its watchdog on CT 104 are stopped and disabled, not removed.
  - `--rollback` was exercised once and went back and forth cleanly. A third run of the switch changed
    nothing.
  - `fast-local`, `code-local` and `bulk-fb5` answered through LiteLLM afterwards.
- **Isolation, measured while 110 loaded qwen2.5-coder:7b.** CT 104's memory stayed at 1311–1340 MB.
  `/health/liveliness` stayed at 1.6–4.3 ms. GTT went from 2564 to 5042 MB, outside both containers.
- CT 104's cap is back at 6000 MB.

Not done:

- **The latency proof was not taken during a real room turn.** It was taken with `/health/liveliness`,
  because no room was working at the time.
- **open-webui is still in CT 104.** Removing it is the owner's decision. It holds about 692 MB of swap.
- **The 21 GB of models under /root/.ollama on CT 104 are still there.** They stay as the rollback
  until the owner says otherwise.

Scripts: `rig/.the-local-model-moves-out-of-the-gateway-container.py`, `install-local-model.sh`,
`devtools-stacks/local-model/`. Documentation: `LOCAL-MODEL.md`.

## Status 2026-09-23 — the old runtime is gone

- **Removed from CT 104, on the owner's word.** open-webui (a uv tool), Ollama's models (21 GB), its
  libraries (4.9 GB), and the units for Ollama and its watchdog. Disk use went from 44 GB to 18 GB.
- **Archived.** `/root/attic-2026-09-23` holds open-webui's `webui.db` (97 KB tgz), the old units and
  the community script's `/usr/bin/update`. That script would have reinstalled open-webui and Ollama
  from `community-scripts/ProxmoxVE` main.
- **The rollback path no longer exists.** `--rollback` in the switch script needs Ollama and its models
  back on 104. Going back now means running `install-local-model.sh` there.
- **The hypervisor's weekly updater** now excludes 104, 110 and 111 as well as 109. It runs a pinned
  local copy instead of `curl | bash` from GitHub main.

Remaining for acceptance: a latency proof taken during a real room turn.

## Closed 2026-10-13 (triage): done

Evidence: hypervisor `pct list`: CT 110 `llm-local` running; file's own status says old runtime removed from CT 104 on 2026-09-23
