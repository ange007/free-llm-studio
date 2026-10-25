---
id: rig-sync-2026-10-25-a-symlink-in-a-mega-unit-is-a-standing-sync-issue
project: free-llm-studio
source: operator
severity: minor
status: done
resolved_on: 2026-10-26
outcome: "The generator excludes every symlink of a unit as an exact path rule (projectsource.unit_rules, symlink_rules, scan_symlinks; fixture tests green on CT 109). NOT SHIPPED: the live step is the operator's - deploy projectsource.py and rig-projects to VM 105, then `rig-projects megaignore write vicus --force` (no hand rule is lost: vicus already is its own registry list), then rig-mega-repoint."
depends_on: []
evidence:
  - "VM 105, 2026-10-25 17:25 UTC: `mega-sync` shows the vicus pair `Syncing · Sync Issues (1)`; `mega-sync-issues` says `Detected symlink: 'php-foundation'`. The link is vicus/libs/php-foundation -> ../../libs/php-foundation (the libs layout); libs has its own pair, so no file is missing anywhere."
  - "The panel's /sync page shows vicus as having an issue forever, so a real issue on that unit would look the same as this one."
  - "vicus/.megaignore is still the hand-written one (no generator header): `rig-projects` has not written it yet under the last-written rule."
acceptance: "The generated .megaignore of a MEGA unit excludes every symlink inside the unit (found when the file is written; projectsource.effective gets them as path rules, no per-project list). After `rig-projects` writes vicus' file, `mega-sync-issues` lists no symlink issue and the vicus pair is Synced. A fixture test holds a unit with a symlink."
generated_by: operator
proposed_on: 2026-10-25
priority: P3
estimate_h: 1
---

# A symlink inside a MEGA unit is a sync issue that never clears

MEGA does not sync symlinks and reports each one as a sync issue. The libs layout puts symlinks into the projects, such as
`vicus/libs/php-foundation`, so the vicus pair shows "Sync Issues (1)" for good. The linked files are synced by the libs pair anyway.

The fix belongs in the generator, not in one project's file. When `rig-projects` writes a unit's `.megaignore`, it lists the symlinks it
finds in the unit, skipping the trees that the rules already exclude, and adds each one as an exact path exclusion. Then writing vicus'
file under the last-written rule clears the issue. A new symlink in any project is covered the next time its file is written.
