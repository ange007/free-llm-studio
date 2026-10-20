---
id: rig-apphost-2026-10-12-proj-test-does-not-limit-parallel-e2e-runs
project: free-llm
source: measurement
severity: important
depends_on: []
evidence:
  - "VM 105 reset itself on 2026-10-11 during two parallel pie-js e2e runs (docs/TASKS/proposed/rig-host-2026-10-11-vm-105-reset-itself-and-left-no-trace.md). serv1 is memory over-committed (memory: serv1-memory-overcommit)."
  - "The only limit is a sentence in each agent's brief: run e2e only when `pgrep -fc \"proj-test pie-js e2e\"` prints 0 or 1. That check counts the caller's own shell, whose command line contains the same text: agents reported 3 while one run was active, and the operator's own wait loop hung 45 min on it (2026-10-12)."
acceptance: "proj-test takes an e2e seat before an e2e suite and gives it back after (flock on one of N seat files, N = setting E2E_SEATS, default 2), waiting with a one-line 'waiting for an e2e seat (n busy)' message; a crashed run frees its seat (flock released by the kernel); unit/typecheck/build take no seat; tests for: N runs proceed, the N+1th waits, a killed holder frees the seat; briefs then drop the pgrep rule."
generated_by: operator
---

# proj-test does not limit parallel e2e runs
