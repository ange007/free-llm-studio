---
id: rig-tests-2026-10-27-twenty-files-write-a-store-by-hand-and-the-ratchet-is-red
project: free-llm-studio
status: done
resolved_on: 2026-10-27
outcome: "13 of the 20 files now write through filestore, lock files and flocks carry the kernel-interface mark; what cannot move (rig-apphost-gc journal, rig-projects create-only, packsandbox stream, canvas_ui_tool in the container, two core files) is in the baseline with a reason under why; the ratchet passes on CT 109 (branch test-bugs-1027)"
source: measurement
severity: minor
depends_on: []
evidence:
  - "2026-10-27 test-suite health run: `tests/test_persisted_writes_ratchet.py::test_persisted_writes_only_go_down` fails on the installed commit. 20 files make direct persistence calls that the baseline (tests/persisted-writes-ratchet.json) does not hold: app-host-scripts/{mirror-sync 3, nodedeps.py 3, packrun.py 4, packsandbox.py 5, projjobs.py 4, projlib.py 3, rig-apphost-gc 2, rig-projects 1, rigpacks.py 2}, canvas-workspace/rig-tools/canvas_ui_tool.py 3, host-scripts/{canvas-workspace-guard 3, rig-mega-mount-guard 3, rig-nfs-stall-proof 2, rig-update 7 (baseline 6), shared-map-gen 4 (baseline 1)}, rigcore/common/{packtemplate.py, projectsource.py, roomgc.py} 1 each, core/litellm/{caller_classes.py 2, identity-shadow 2}."
acceptance: "For each file the new direct writes go through `rigcore.common.filestore` (atomic_write / write_json / update_json / append_jsonl), or a count that is a kernel control file or a lock carries the `# kernel-interface:` mark the test already knows; the test passes with the baseline file unchanged except where a count FELL (lowered in the same commit). The core files (caller_classes.py, identity-shadow) are fixed in the core repo and re-pinned. The ratchet is never raised to make it green."
generated_by: operator
priority: P3
estimate_h: 4
proposed_on: 2026-10-27
---

# Twenty files write a store by hand and the ratchet is red

The ratchet exists so a torn file never reads as `{}` and is saved over the real data. Since the baseline was recorded, the app-host and project scripts were added with their
own tmp-and-replace and plain `open(..., "w")`. The test fails correctly; this task is the work it asks for.
