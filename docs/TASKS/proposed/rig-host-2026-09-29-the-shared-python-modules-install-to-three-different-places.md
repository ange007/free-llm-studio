---
id: rig-host-2026-09-29-the-shared-python-modules-install-to-three-different-places
project: free-llm-studio
source: measurement
severity: moderate
depends_on: []
evidence:
- '109 read-only 2026-09-29: infra_fault.py, rig_origin.py, room_keys.py are in /usr/local/lib/free-llm/; rigconf.py
  is in /usr/local/lib/python3.13/dist-packages/; oh-skills-snapshot-patch.py, oh-suffix-patch.py, oh-workspace-scan.py
  are in /usr/local/lib/.'
- devtools-stacks/host-scripts/oh-provision step 2 installs every host-scripts/*.py to /usr/local/lib/<name> (`*.py)
  dest=/usr/local/lib/$base`), but every importer looks in /usr/local/lib/free-llm (review-server:3059, rig-autodispatch:94,
  room-outcome-audit:123, canvas-lane-follow:51, model-outcomes:95) - on a freshly provisioned host infra_fault/rig_origin/room_keys
  are not found and each importer silently degrades (canvas-lane-follow and rig-autodispatch set infra_fault = None
  and record INFRA_FAULT_WHY).
- 'review-server:2890 already notes the rigconf split: ''oh-provision step 2 puts rigconf.py in /usr/local/lib and
  bootstrap.sh step 1 puts it in /usr/local/bin''.'
acceptance: oh-provision installs the shared host modules (infra_fault.py, rig_origin.py, room_keys.py, rigconf.py)
  to /usr/local/lib/free-llm/ and nothing else to /usr/local/lib/, rigconf is importable from there by every current
  importer, and a dry run of oh-provision on a scratch root prints those destinations while `python3 -c 'import
  sys; sys.path.insert(0, "/usr/local/lib/free-llm"); import infra_fault, rig_origin, room_keys, rigconf'` succeeds
  on 109.
generated_by: measurement
proposed_on: 2026-09-29
priority: P2
estimate_h: 2
triage: "devtools: modules in `/usr/local/lib/free-llm/` with rigconf elsewhere: unverified (2026-10-13)"
---

# The shared python modules install to three different places

Found while designing the rig-core package install path (docs/research/2026-09-29-rig-core-module-design.md
section 3.4). It is independent of the split and can be fixed on its own. The rig-core installer then
extends `/usr/local/lib/free-llm/` rather than adding a fourth location.
