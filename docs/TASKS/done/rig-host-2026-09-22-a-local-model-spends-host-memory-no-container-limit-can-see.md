---
id: rig-host-2026-09-22-a-local-model-spends-host-memory-no-container-limit-can-see
project: free-llm
source: measurement
severity: major
depends_on:
  - rig-host-2026-09-22-a-vhost-worker-in-nfs-reclaim-deadlocks-the-app-host
evidence:
  - "Ollama in CT 104 offloads to the iGPU (Vega 7, `OLLAMA_VULKAN=1`), whose VRAM carve-out is 512 MB and
    whose GTT is 15746 MB - model weights live in host RAM mapped through the kernel driver. Measured on
    2026-09-22: loading `qwen2.5-coder:7b` took GTT from 12 MB to **5498 MB** while CT 104's own
    `memory.current` did not move (5827 MB either side, of which 4740 MB is page cache and 930 MB anon).
    The weights are charged to **no container**: the 6000 MB limit on CT 104 cannot stop, count or even
    see them."
  - "The host they come out of is already short. serv1 has 31492 MB (2x16 GB DDR4-2933), running guests
    are capped at about 48.5 GB between them, and swap stood at **7666 of 8191 MB** with `swappiness=10`.
    The largest swap holder is **VM 105 at 3466 MB** - the application host whose own NFS export, under
    memory reclaim, deadlocked the hypervisor on 2026-09-22. VM 100 holds 2215 MB, `open-webui` inside
    CT 104 another 692 MB. 26847 direct-reclaim stalls since the 02:35 boot."
  - "So pulling or running anything in the 10 GB class - DeepSeek-Coder-V2-Lite at Q4 is about 10.4 GB,
    gpt-oss-20b about 13 GB, Qwen3-Coder-30B-A3B about 18 GB - lands directly on the first arrow of that
    deadlock, and nothing on the rig would refuse it or notice it until the reclaim guard fired."
acceptance: "a local model cannot be loaded when doing so would leave the host below a stated floor of
  available memory - proven by asking for one that would breach it and seeing the load refused with the
  reason, while a model that fits still loads - and GTT usage is reported beside per-guest memory wherever
  the rig already reports host memory, so the number that was invisible today is on the page."
generated_by: measurement
proposed_on: 2026-09-22
---

# A local model spends host memory no container limit can see

Found while benchmarking local models for the owner. Loading a 7B model moved 5.5 GB of host RAM into the
iGPU's GTT and moved CT 104's accounted memory by nothing. Container limits on this rig bound anon memory
and page cache; they do not bound what the amdgpu driver maps for a GPU buffer.

That would be a curiosity on a roomy host. Here the host is 94% into swap, and the biggest thing in swap
is VM 105 - the guest whose NFS export, under reclaim, took the hypervisor down today. A model load is the
cheapest way on this rig to make that happen again, and it currently needs no permission.

The shape of the fix is small: before a load, read the host's `MemAvailable` (or `mem_info_gtt_used`
against a budget) and refuse below a floor. Ollama cannot do this itself - `OLLAMA_MAX_LOADED_MODELS=1`
bounds the *count* of models, not their size - so it belongs in whatever the rig uses to choose a local
model, and in `ollama-watchdog`, which already exists on that container.

Worth deciding at the same time: `open-webui` in CT 104 holds 692 MB of swap. If nobody uses the web UI
any more, that is memory handed back for nothing.

## Status 2026-09-22 — the floor exists; GTT is not reported yet

- **`ollama-floor` sits in front of Ollama on LXC 110.** Before any request that would load a model,
  it reads host memory from `/sys/devices/system/node/node*/meminfo`, because lxcfs virtualises
  `/proc/meminfo`. A load is refused if it would leave the host with less than `OLLAMA_FLOOR_MB`
  (4096).
- **A refusal, proven against a real model.**
  - Asked for qwen3:14b. The answer was 503 with `X-Ollama-Floor: refused` and the reason:
    "needs about 9870 MB (weights 8846 + overhead 1024); the host has 13847 MB available ... would
    leave 3977 MB - below the floor of 4096 MB".
  - GTT stayed at 12 MB, and nothing was loaded.
  - qwen3:4b (10585 MB would remain) and qwen2.5-coder:7b (8568–9647 MB would remain) loaded.
- **`ollama-watchdog` treats a floor refusal as "not a wedge"** and does not restart Ollama.

Still open, which is why this stays in proposed:

- **The second half of the acceptance is not done.** GTT usage is not yet shown beside per-guest
  memory in `rig-health` or in the hypervisor's memory reports.

## Status 2026-09-23: GTT is on the page, beside every guest

**Where the rig reported host memory before this (grep, 2026-09-23).**

- **`rig-health` on the gateway printed no memory figure of any kind.**
- **serv1 had no memory collector.** The only memory it read anywhere was `rig-vhost-nfs-guard`'s
  reclaim signal: `allocstall` plus PSI `full avg10`. There was no per-guest figure and no GTT.
- **`ollama-floor` on LXC 110 puts host "available" in its refusal reason.** That is not a per-guest
  report, so it was left alone. It also already differs from its repo copy (host md5
  `9c426465...`, repo `908d91f6...`), which is another agent's work.

**What exists now.**

- **`rig-host-memory` on serv1** (`devtools-stacks/host-scripts/rig-host-memory`) reports three
  things: the host, from `/proc/meminfo`; iGPU GTT and VRAM, from
  `/sys/class/drm/card0/device/mem_info_*`; and each guest, from
  `/sys/fs/cgroup/{qemu.slice/<id>.scope,lxc/<id>}` `memory.current` and `memory.swap.current`.
  - Guest names come from QEMU's `-name` and from `/var/lib/lxc/<id>/config`.
  - It reads procfs, sysfs, cgroupfs and local files only. It never touches `/etc/pve` or an NFS path.
  - `rig-host-memory.timer` pushes the JSON into CT 104 every 10 min, to
    `/var/lib/rig-host-memory/latest.json`.
- **`rig-vhost-nfs-guard`** now adds `rig-host-memory --line` as the last line of every decision.
  Every alert it sends — reclaim pressure above all — therefore names GTT beside each guest's memory.
- **`rig-health`** prints two lines:
  - `host memory (serv1, <age> ago): ... iGPU GTT <used>/<total> MB, charged to no guest; iGPU GTT now
    <n> MB (read here)`
  - `per guest: VM 105 docker ... +swap, CT 110 ...`
  - A snapshot that is missing, or older than an hour, is listed under "needs attention".

**Proven.**

- **`rig-health` on CT 104 (exit 0):** `host memory (serv1, 2 min ago): 12934 of 31492 MB available,
  swap 7848/8191 MB used; iGPU GTT 1616/15746 MB, charged to no guest; iGPU GTT now 5700 MB (read
  here)`, then `per guest: VM 105 docker 6416 MB +3099 swap, CT 110 llm-local 6094 MB +9 swap, VM 100
  hass 3970 MB +2620 swap, ...`.
  - GTT moved from 1616 to 5700 MB between the snapshot and the live read. That is why both numbers
    are printed.
- **The guard's alert text.**
  - Driven with a fake PSI file (`RIG_PSI`, `full avg10=50`) under `--no-act`, it exited 4
    (`RECLAIM_PRESSURE`).
  - Its lines were the topology line, then "the cycle's first arrow is firing ...", then `host memory:
    13006 of 31492 MB available, swap 7693/8191 MB used, iGPU GTT 1616/15746 MB (charged to no guest);
    VM 105 docker 6421 MB +3099 swap; CT 110 ...`.
  - Nothing was sent.
  - The guard's own `--self-test` passes (26 checks, 0 failed), and its 30 s timer keeps finishing
    successfully.

**Installed by** `rig/.gtt-beside-guest-memory-hypervisor.py` (serv1) and
`rig/.gtt-beside-guest-memory-gateway.py` (CT 104).

**Not done: the hypervisor-side copies are not updated automatically.**

- `rig-host-memory` and the patched guard are not in `rig-hv-pull`'s MANIFEST, so serv1 does not pull
  them from the mirror.
- The installer that first wrote the guard (`rig/.a-vhost-worker-in-nfs-reclaim-deadlocks-the-app-host.py`)
  embeds the pre-patch text. Re-running it would drop the memory line.
- The patched guard is now tracked as `devtools-stacks/host-scripts/rig-vhost-nfs-guard`.
