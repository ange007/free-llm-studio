---
id: rig-host-2026-09-23-the-hypervisor-guard-lives-in-an-installer-string-not-in-the-pull
project: free-llm
source: measurement
severity: minor
evidence:
  - "2026-09-23: /usr/local/bin/rig-vhost-nfs-guard on serv1 (md5 d4bb73b1...) was patched in place by
    rig/.gtt-beside-guest-memory-hypervisor.py and is now tracked as
    devtools-stacks/host-scripts/rig-vhost-nfs-guard. Its original text is still embedded as a string in
    rig/.a-vhost-worker-in-nfs-reclaim-deadlocks-the-app-host.py; re-running that installer writes the
    pre-patch guard back and the GTT/per-guest line disappears from every reclaim alert."
  - "rig-hv-pull's MANIFEST carries exactly one file (litellm-usage-push). rig-host-memory,
    rig-vhost-nfs-guard, rig-mega-mount-guard and rig-pvestatd-probe all run on serv1 and none of them
    reaches it from the mirror: each fix there is a hand-run patch script over Windows-side ssh."
acceptance: "serv1's guard and rig-host-memory are installed from their tracked files - either by
  rig-hv-pull's MANIFEST or by the installer reading the tracked file instead of an embedded string -
  proven by changing one of them in the repo and seeing serv1 pick up that md5 without a hand-run
  patch, while a re-run of the old installer no longer reverts the guard."
generated_by: measurement
proposed_on: 2026-09-23
priority: P2
estimate_h: 2
triage: "rig-hv-pull MANIFEST has no guard or rig-host-memory entry (2026-10-13)"
---

# The hypervisor guard lives in an installer string, not in the pull

The file that watches for the deadlock that took serv1 down exists in three places. One is the live
copy. One is the tracked copy. The third is a Python string inside an installer, and that string is
the only one a re-run would use. serv1's updater carries none of the three.
