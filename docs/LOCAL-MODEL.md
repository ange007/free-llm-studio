# A local model, on its own machine

The gateway can end every fallback chain on a model that runs on your own hardware: nothing to rate-limit
it, nothing to bill it, available when every provider is refusing. This page is how to run one next to
the gateway without letting it take the gateway down, and what to expect from small hardware.

Short version:

```bash
# on a clean Debian 12/13 machine or container, as root, from a checkout of this repository
bash install-local-model.sh --unattended --models qwen3:4b,qwen2.5-coder:7b
```

It installs Ollama (pinned), a small guard in front of it, and a watchdog. Then it pulls the models you
named, proves one answers, and says where clients should connect.

## Why its own machine

A model runtime can ask for most of a machine's memory on one request. The gateway is the one service
every client depends on. Put the two in one box and the model's worst moment becomes the gateway's
outage.

That is not hypothetical. It is the arrangement this page replaces, where Ollama ran in the gateway's
container. There is also a second reason, less obvious, that holds even on a separate machine:

**On an integrated GPU, the model's memory is invisible to container limits.** An AMD APU's GPU memory is
GTT: host RAM mapped by the amdgpu driver. Measured on a Ryzen 5 PRO 5675U, loading `qwen2.5-coder:7b`
took GTT from 12 MB to 5498 MB. The container's own `memory.current` did not move at all. No cgroup
limit sees that allocation, so none can stop it. On the CPU path the weights *are* charged to the
container, and Ollama refuses on its own when they do not fit. On the GPU path nothing refuses anything.

`OLLAMA_MAX_LOADED_MODELS=1` bounds how many models are resident, not how big one is.

## What gets installed

| piece | where | what it does |
|---|---|---|
| Ollama, pinned to 0.21.2 | `127.0.0.1:11435` | the runtime - loopback only |
| `ollama-floor` | `:11434` | every request that would load a model is checked first: if the load would leave the **host** with less than `OLLAMA_FLOOR_MB` (default 4096), it is answered `503` with the reason and an `X-Ollama-Floor: refused` header, which LiteLLM treats as a failed deployment and falls back from. Everything else, streaming included, passes straight through. |
| `ollama-watchdog` + timer | every 10 min | restarts Ollama when it wedges. A wedge was observed: `active`, model loaded, nothing answered for 140 s, and a restart cleared it. A refusal by the floor is logged, not restarted. |
| `mesa-vulkan-drivers` | only with a GPU | Ollama ships a Vulkan loader but no driver. Without RADV there is no ICD, discovery finds nothing, and Ollama **silently runs on the CPU**. The installer stops if a GPU is visible and not picked up. |

The guard reads host memory from `/sys/devices/system/node/node*/meminfo`. Inside an LXC,
`/proc/meminfo` is virtualised by lxcfs and reports the container's cap. The node files report the
machine.

A refusal looks like this, taken from a real one:

```
loading qwen3:14b needs about 9870 MB (weights 8846 + overhead 1024); the host has 13847 MB available
(including 0 MB of the model it would evict), which would leave 3977 MB - below the floor of 4096 MB
```

Tune it in `/etc/default/ollama-floor`. A re-run of the installer keeps what you set there.

## One way to make the container: Proxmox

Any Debian machine works. This is only how it was done here. The parts that matter are the three GPU
device nodes and the group IDs *inside* the container:

```bash
pct create <id> local:vztmpl/debian-13-standard_13.1-2_amd64.tar.zst --hostname llm-local \
  --unprivileged 1 --features nesting=1,keyctl=1 --cores 4 --memory 6144 --swap 512 \
  --rootfs local-lvm:40 --net0 name=eth0,bridge=vmbr0,ip=dhcp --onboot 1
pct start <id>
pct exec <id> -- getent group render video        # read the gids; they differ between templates
pct set <id> -dev0 /dev/dri/card0,gid=<video> -dev1 /dev/dri/renderD128,gid=<render> -dev2 /dev/kfd,gid=<render>
pct reboot <id>
```

**Memory: 6144, not 4096.** This is measured, not a margin. Loading a 4.7 GB model reads the file
through the page cache, and the page cache is charged to the container. At a 4096 MB cap the load took
**33 s** and the container sat at 4062 MB. At 6144 MB the same load took **7.2 s**. The weights
themselves go to GTT and are not charged either way.

Give the container a stable address: a DHCP reservation, or a static IP. The gateway will be pointed at
it.

## Pointing an existing gateway at it: forward, don't re-point

If the gateway already expects Ollama on its own `localhost:11434`, move the address instead of editing
the gateway. This is the case when Ollama used to run beside it, and it is written into generated
configs and tools.

`devtools-stacks/local-model/ollama-remote.socket` takes `127.0.0.1:11434` and `[::1]:11434`.
`ollama-remote.service` forwards them to the model host with `systemd-socket-proxyd`, which ships with
systemd. The target goes in `/etc/default/ollama-remote`:

```bash
echo OLLAMA_REMOTE=<model-host>:11434 > /etc/default/ollama-remote
install -m 644 devtools-stacks/local-model/ollama-remote.{socket,service} /etc/systemd/system/
systemctl daemon-reload
systemctl disable --now ollama-watchdog.timer; systemctl disable --now ollama   # stopped, not removed
systemctl enable --now ollama-remote.socket
```

Going back is the same in reverse. Nothing is uninstalled, so it takes seconds:

```bash
systemctl disable --now ollama-remote.socket; systemctl stop ollama-remote.service
systemctl enable --now ollama ollama-watchdog.timer
```

The socket unit `Conflicts=ollama.service`, so the two can never both hold the port.

## Telling the gateway where Ollama is: one variable

The address the routing uses is `OLLAMA_BASE_URL` in `/etc/litellm/.env` - the variable the panel's
"set endpoint" for Ollama writes. `model-plan` puts it on every `ollama/` and `ollama_chat/` deployment
(hand-written ones included), `model-catalog` reads the model list from it, and `model-bootstrap` probes
and writes it. Without the variable they fall back to the registry's `api_base` (`127.0.0.1:11434`).
`OLLAMA_API_BASE` is still accepted as an alias. After changing it, `model-plan --apply --write` rebuilds
the config; the `ollama: N deployment(s) carry <address>` line in its output says what it used.

Keep the forwarder above even so: `model-probe`, `model-score` and `model-setup` still ask
`localhost:11434` directly.

## What to expect from small hardware

Measured on a Ryzen 5 PRO 5675U (6 cores, Zen 3, AVX2) with a Vega 7 iGPU and 2×16 GB DDR4-2933, with
Ollama 0.21.2 over Vulkan, all models Q4_K_M. The prompt was about 1.5k tokens:

| model | prompt reading | generation |
|---|---|---|
| `qwen3:4b`, iGPU | 82 tok/s | 11.0 tok/s |
| `qwen3:4b`, CPU only (4 threads) | 24 tok/s | 8.4 tok/s |
| `qwen2.5-coder:7b`, iGPU | 58 tok/s | 8.1 tok/s |

Twelve models were compared on 2026-09-23 at num_ctx 8192: speed, tool calls through `/api/chat`, and
code graded by running it. The full table, method and raw results are in
[measurements/local-model-bench-2026-09-23.md](../measurements/local-model-bench-2026-09-23.md). The rows
that decide a role:

| model | prompt tok/s at ~6k | generation | tool calls | code | GTT at 8k |
|---|---|---|---|---|---|
| `granite4:tiny-h` | 157 | 23.3 tok/s | 5/5 | 4/5 | 4293 MB |
| `qwen3:4b-instruct-2507` | 46 | 13.5 tok/s | 5/5 | 3/5 | 3134 MB |
| `qwen3:4b`, `think: false` | 46 | 13.5 tok/s | 5/5, at 21-40 s per call | 0/5 (hit the 1024-token cap) | 3134 MB |
| `qwen2.5-coder:7b` | 43 | 8.2 tok/s | 0/5: the call is written as text | 5/5 | 5485 MB |
| `qwen3:8b` | 33 | 7.4 tok/s | 5/5 | 4/5 | 5429 MB |

For `granite4:tiny-h` at 8192, Ollama allocated a KV cache of 119 MiB; for `qwen3:8b` it allocated 1.1 GiB. Its prompt speed did not fall between 1.5k and 6k tokens.
The others lost 8-45% of it.

A second pass later the same day
([measurements/local-model-bench-2026-09-24.md](../measurements/local-model-bench-2026-09-24.md)), with the same
harness, added:

| model | prompt tok/s at ~6k | generation | tool calls | code | GTT at 8k | KV at 8k |
|---|---|---|---|---|---|---|
| `granite4.1:3b` (dense) | 80 | 16.4 tok/s | 5/5 | 3/5 | 3063 MB | 640 MiB |
| `ministral-3:8b` | 33.5 | 7.1 tok/s | 5/5 | 5/5 | 6798 MB | 1.1 GiB |
| `granite4.1:8b` (dense) | 32.5 | 7.0 tok/s | 5/5 | 4/5 | 6468 MB | 1.2 GiB |

None of them is faster than `granite4:tiny-h`, and its KV cache (119 MiB) stays the smallest measured.
`ministral-3:8b` is the only model here with 5/5 code as well as 5/5 tools, at a fifth of tiny-h's prompt
speed. `deepseek-r1:8b`, `deepseek-coder-v2:16b` and `phi4:14b` do not list `tools` in `/api/show`, so
Ollama refuses a tool request to them. phi4:14b's template has no tool section at all. With 12.2-13.4 GB
free on the host, the floor refused every 14B-class model at num_ctx 8192. A model of that size loads only
when about 15 GB is free.

**A request longer than the context is cut, not refused.** With no num_ctx, Ollama uses 4096 here (it logs
`default_num_ctx=4096`). It drops the start of a longer prompt and answers with HTTP 200. All 11 models
tested lost a fact placed at the start of a 10k-token prompt, and several invented one. On three of them the
cut request never returned: the runner sat idle, with the model loaded, until Ollama was restarted.

**A room's request does not fit.** Gateway requests over three days had a p50 of 38,887 prompt tokens and
a p90 of 66,360. Only a third were under 8192. At the fastest prompt speed measured, only reading a p50
request would take about 4 minutes.

**The watchdog restarts Ollama under a long request.** `OLLAMA_NUM_PARALLEL=1` makes its probe wait
behind whatever is running. After 90 s it counts as a wedge, and the restart kills the request in flight.
That happened three times during one benchmark run.

What limits each number:

- **Prompt reading** is bound by the iGPU's compute. Under load it already runs at its top clock (1800 MHz,
  98-99% busy). Forcing `power_dpm_force_performance_level=high` gained 1.5% and cost 6 °C, with a 96 °C
  peak. Leave it on `auto`. Batch sizes of 512, 1024 and 2048 made no difference.
- **Generation** is bound by memory bandwidth: 34-42 GB/s of the 46.9 theoretical. Faster DIMMs would
  move it by their clock ratio at most. More DIMMs would not.
- **llama.cpp instead of Ollama** would not change either bound, because Ollama *is* llama.cpp. What
  llama.cpp adds is speculative decoding with a draft model and MoE tensor placement. Both are worth a
  throwaway trial, not a migration.

At these speeds a local model is a floor: a correct short answer when nothing else answers. It is not a
worker for long agent turns. Keep it at the end of the chains.
