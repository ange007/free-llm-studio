---
id: free-llm-2026-11-05-a-killed-goal-watch-job-keeps-its-rooms-place
project: free-llm-studio
status: proposed
priority: P3
severity: minor
source: measurement
estimate_h: 2
files: devtools-stacks/host-scripts/goal-watch-run, devtools-stacks/rig-core/rigcore/records.py, tests/test_a_killed_job_frees_its_step_stamps.py
check: rig/slot-test <slot> tests/test_a_killed_job_frees_its_step_stamps.py
evidence:
  - "2026-11-05 CT 109: goal-watch-job@674352be started 18:59:14, restored the paused room's tree and stamped rig_step gate (until 20:51:13) and component (until 20:51:29); the job exited 137 at 19:09:12 with the container unchanged."
  - "From 19:09 to 20:51 rig-autodispatch said 'room(s) ..., 674352be working there (limit 2)' for components/pie-js and refused the fix round cece5493 ('кімната 674352be вже працює над цією задачею'); 144-145 pie-js tasks skipped each pass. It let go at 21:04, when the stamps expired."
  - "places.step_in_flight trusts `until` alone; nothing clears a stamp whose process died (records.stepping clears it only in its own finally)."
acceptance: "tests/test_a_killed_job_frees_its_step_stamps.py: a room job that ends with any exit code (0, 1, 137, killed by a restart) leaves no rig_step stamp written by that job (the stamp names the job that wrote it; goal-watch-run --room clears that job's stamps after the container command returns); a stamp written by another process (a merge from review-server) on the same room stays; fails before the change and passes after it."
---

# A killed goal-watch job keeps its room's place

A room job that is killed leaves its step stamps until their own timeout, so the dispatcher counts a dead measurement as a working room
for up to two hours. The wrapper that started the job knows when it ended: let it clear the stamps that job wrote.
