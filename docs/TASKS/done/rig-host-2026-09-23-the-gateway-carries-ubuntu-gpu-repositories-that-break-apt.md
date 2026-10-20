---
id: rig-host-2026-09-23-the-gateway-carries-ubuntu-gpu-repositories-that-break-apt
project: free-llm
source: measurement
severity: moderate
evidence:
  - "Measured 2026-09-23 by `rig-update status` on the hypervisor, and by hand. On LXC 104 (Debian 13 trixie),
    `apt-get update` exits 100 on every run. /etc/apt/sources.list.d holds amdgpu.list,
    amdgpu-proprietary.list and rocm.list, all for Ubuntu **noble**:
    `E: The repository 'https://repo.radeon.com/amdgpu/6.2.4/ubuntu noble InRelease' is not signed.` and
    the same for `https://repo.radeon.com/rocm/apt/6.2.4 noble`. The key (CA8BB4727A47B4D09B4EE8969386B48A1A693C5C)
    is bound only by a SHA1 self-signature, which sqv rejects since 2026-02-01."
  - "The Debian lists still refresh (trixie-security fetched 2026-09-23 18:53), so security updates do
    arrive. But every `apt-get update` on the gateway reports failure, so a script that checks its exit
    code stops there. rig-update now reads the lists that did arrive and names the broken repositories
    instead of failing."
  - "Ubuntu repositories on a Debian host are a hazard on their own. If the key is ever fixed upstream, a
    `dist-upgrade` may pull Ubuntu builds of libraries into the gateway. The local model moved to LXC 110
    (Vulkan through mesa, not ROCm), so nothing on 104 should need them."
acceptance: "`apt-get update` on 104 exits 0. `dpkg -l | grep -i -E 'rocm|amdgpu|hip'` on 104 lists nothing
  installed from repo.radeon.com, or each package that is still needed is named with its reason. After
  that, `rig-update status` shows no `repo(s) fail apt-get update` note for CT 104."
generated_by: measurement
proposed_on: 2026-09-23
priority: P1
estimate_h: 0.5
triage: "gateway: `apt-get update` still errors `repo.radeon.com ... not signed`; amdgpu.list, amdgpu-proprietary.list, rocm.list present (2026-10-13)"
---

# The gateway carries Ubuntu GPU repositories that break apt

Found by the first `rig-update status`. These repositories are left over from when the local model ran
on the gateway itself. Removing the three list files is probably all it takes. First check that no
installed package still comes from them (`apt-cache policy $(dpkg -l | awk '/^ii/ {print $2}') | grep -B3
radeon`), because removing a repository does not remove what was installed from it.

## Closed 2026-10-13: done

The three repo.radeon.com lists on the gateway were renamed to `*.disabled-20261013` (the local model lives in CT 110 now). `apt-get update` runs with no errors. Revert by renaming them back.
