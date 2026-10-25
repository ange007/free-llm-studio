---
id: rig-repo-2026-10-14-stale-skill-copies-get-edited-instead-of-the-template
project: free-llm-studio
source: operator-audit
severity: minor
depends_on: []
evidence:
  - "The live workspace skill /root/.openhands-canvas/skills/01-workspace.md is rendered from /usr/local/share/oh-skills/01-workspace.md.tmpl, whose source is devtools-stacks/oh-skills/01-workspace.md.tmpl (rig/prefix-trim-install.sh step 3)."
  - "On 2026-10-14 an agent edited devtools-stacks/openhands-canvas/skills/01-workspace.md and devtools-stacks/openhands/skills/01-workspace.md (consumers-s1, commit c028a3dc (archive: «Library rooms: tier-1 tool/app invariant, acceptance corpus, one…»)). Neither file is deployed anywhere, so the edit had no effect. The template never had the examples the agent was fixing."
  - "Several other skills and sub-agent definitions exist twice: devtools-stacks/openhands-canvas/* and devtools-stacks/openhands/*."
acceptance: "(1) Every deployed rig text (skills, sub-agent definitions, templates) has exactly one source file in the repo. Remove the copies that nothing deploys, or make them generated with a marker line. (2) A tier-1 test fails when a file under the skills or sub-agent directories is not referenced by any deploy script, or is a byte copy of another. (3) docs/OPERATOR.md names the source of each deployed text."
generated_by: operator-audit
---

Agents edit the copy they find first. When two copies exist and only one is deployed, edits to the other one are
silently lost.
