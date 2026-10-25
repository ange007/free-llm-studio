---
id: rig-skills-2026-09-24-the-skill-renderer-never-refreshes-the-stored-snapshot
project: free-llm-studio
source: measurement
severity: minor
status: proposed
evidence:
  - "devtools LXC 109, 2026-09-24: `/usr/local/lib/oh-skills-snapshot-patch.py` is `-rw-r--r--` (2844 B,
    Sep 6), while the repository tracks `devtools-stacks/host-scripts/oh-skills-snapshot-patch.py` as
    100755."
  - "`oh-workspace-skill` ends with `[ -x /usr/local/lib/oh-skills-snapshot-patch.py ] && python3 ...`
    (repo copy line 89). With the file not executable the test is false, the snapshot step is skipped,
    and the script exits 1 - measured: after rendering the validate_code change it printed
    `[->] /root/.openhands-canvas/skills/01-workspace.md (23905 -> 24460 B)` and returned 1 with an empty
    stderr."
  - "The snapshot is what a conversation started in the Canvas browser reads (the script's own docstring).
    Running `python3 /usr/local/lib/oh-skills-snapshot-patch.py` by hand afterwards answered
    `[->] skills snapshot updated: 29 files`, and `GET /api/settings` then carried validate_code."
acceptance: "`oh-workspace-skill` run on 109 exits 0 and its output includes the snapshot line
  (`skills snapshot updated` or `no skills snapshot`), whatever the mode of the installed patch file."
proposed_on: 2026-09-24
generated_by: measurement
priority: P2
estimate_h: 0.5
triage: "/usr/local/lib/oh-skills-snapshot-patch.py still -rw-r--r--; oh-workspace-skill:89 tests [ -x ]; script exits 1 (2026-10-13)"
---

# The skill renderer never refreshes the stored skills snapshot

The mode test decides whether the step runs, and the installed file lost its executable bit, so every
render since then has left GUI conversations on the previous text of `01-workspace.md` and reported
failure for a render that succeeded. The script is run with `python3` anyway: test `-f`, not `-x` (or
restore the mode in whatever installs it, and keep `-f` so a lost bit cannot silence it again), and make
the last line's status not be the script's status when the step is legitimately absent.
