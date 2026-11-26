---
id: rig-release-2026-11-25-private-references-ratchet
project: free-llm-studio
source: measurement
severity: moderate
status: done
resolved_on: 2026-11-26
outcome: "tests/test_private_refs_ratchet_2026_11_25.py counts rig/publish-audit.py private-reference hits per tracked file and kind over rig/, devtools-stacks/ and tests/ against tests/private-refs-ratchet-2026-11-25.json (3381 hits in 891 files: rig 1154, devtools-stacks 643, tests 1584); fails on a rise or a clean file starting to match"
depends_on: []
evidence:
- "2026-11-25, `python3 rig/publish-audit.py --side core` over `git archive origin/future` (fdb40d0e): 6472 findings block publication; by top directory tests 1592, rig 1178, devtools-stacks 636, docs outside TASKS 778, the root 137."
- "The kinds (rig/publish-audit.py's pattern table): room uuids, container ids, LAN addresses, hypervisor paths, `pct` calls, mDNS names, operator e-mails."
- "tests/test_no_private_addresses_in_working_code.py scans only devtools-stacks, the gateway and core systemd, only for non-comment LAN address literals, and skips .json, .md, .yaml and rig.conf and the rig/, docs/ and tests/ directories, so nothing stops new references arriving there."
acceptance: "A new test tests/test_private_refs_ratchet_2026_11_25.py runs rig/publish-audit.py's private-reference patterns over the tracked files of rig/, devtools-stacks/ and tests/ and compares per-file counts with a committed baseline tests/private-refs-ratchet-2026-11-25.json, failing when any count rises or a clean file starts to match; it passes on the current tree with the baseline written, and fails on a fixture file that adds one LAN address."
files: "tests/test_private_refs_ratchet_2026_11_25.py, tests/private-refs-ratchet-2026-11-25.json"
check: "python3 -m pytest tests/test_private_refs_ratchet_2026_11_25.py"
new_files: tests/test_private_refs_ratchet_2026_11_25.py, tests/private-refs-ratchet-2026-11-25.json
generated_by: agent
proposed_on: 2026-11-25
priority: P1
estimate_h: 4
---

# A ratchet counts private references in rig/, devtools-stacks/ and tests/, so they can only fall

Model it on the core repository's tests/private-refs.sh (a ratchet: counts may fall, never rise; an `--update` path rewrites the baseline). Reuse publish-audit.py's pattern table instead of a second copy. This task only adds the ratchet; lowering the counts is follow-up work per directory, each its own task (the rig itself: host names come from rigconf, not literals; tests: fixtures use documentation addresses such as 192.0.2.x and placeholder ids).

Part of the public-release plan (2026-11-25): build from a commit (make-public), stop new private references (ratchet), current docs, a tidy root; then lower the ratchet per directory and close rig-core-2026-09-30-user-facing-text-is-hardcoded-ukrainian, rig-core-2026-10-05-incident-history-leaves-the-code, rig-host-2026-10-25-three-host-only-scripts-name-the-kit-and-live-in-no-repository and free-llm-core-2026-10-26-release-lib-and-tools-release.

# What changed

-  imports  and  from rig/publish-audit.py (no second pattern table); baseline  written from the tree. Rewrite after lowering counts: baseline written: {'rig': 1154, 'devtools-stacks': 643, 'tests': 1584} files: 891.
- A fixture repository with one added LAN address fails the comparison; a documentation address (192.0.2.x) does not.
- Lowering the counts per directory is follow-up work.
