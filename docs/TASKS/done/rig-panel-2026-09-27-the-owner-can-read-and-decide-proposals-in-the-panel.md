---
id: rig-panel-2026-09-27-the-owner-can-read-and-decide-proposals-in-the-panel
project: free-llm
source: owner
severity: important
evidence:
  - "Owner request, 2026-09-27: be able to read what the overseer and the agents proposed, and change or
    fix it."
  - "159 drafts sit in the rig's docs/TASKS/proposed/ (origin/main, 2026-09-27). By generated_by:
    measurement 91, owner-request 12, rig-overseer 7, claude-opus-5.5 7, owner-report 6, owner 5,
    analysis 4, overseer-opus-pass 3, other 24. 139 of them were proposed in September."
  - "rig-overseer's own header: 'Nothing on this rig reads proposed/'. The overseer names its drafts only
    in a Telegram digest, and Telegram is optional here. The panel is the primary surface, and it shows
    none of them. A draft becomes work only when someone runs `git mv` by hand."
  - "No convention existed for a rejected or duplicate draft. `done/` holds `status: done` (12),
    `resolved` (1) or a free-text `outcome:`. The rig-proposals skill (.claude/skills/rig-proposals) now
    defines `status: done|rejected|superseded` + `outcome:` + `superseded_by:`."
acceptance: "a 'пропозиції' page in the panel lists the drafts (severity, author, age, problem sentence;
  filters by area, author and severity; duplicates flagged by a shared evidence id or similar title),
  opens one rendered from markdown, lets the owner edit its text, and offers promote / close as done /
  reject / supersede - each writing the same git move and frontmatter the rig-proposals skill describes,
  committed on the rig repo - proven by promoting one real draft the owner picks and seeing
  rig-autodispatch list it as ready; the overseer's digest links to the page instead of listing filenames."
generated_by: owner
proposed_on: 2026-09-27
priority: P2
estimate_h: 5
triage: "no proposals route or page (PAGE_PATHS review-server:7602); only rig-ops MCP (2026-10-13)"
---

# The owner can read and decide proposals in the panel

The operator side is covered by the `rig-proposals` skill and the rig-ops MCP tools
(`proposals`, `proposal`, `proposal_edit`, `proposal_decide`). The owner's side is missing. This page
must use the same state model and the same group-by-area tree helper as the review and tasks lists
(rig-panel-2026-09-27-the-review-list-says-where-a-task-stands-and-how-tasks-relate), so a proposal
that is promoted simply moves to the tasks tree.

The panel runs on devtools, and the rig repo is on the MEGA tree. The write path is the one the bridge
already uses for task files: git on the project root, in a commit of its own, refusing a dirty tree
except for CR-only dirt.

Added 2026-10-19: the overseer's own drafts are not in `docs/TASKS/proposed/` of the checkout - they are commits on the branch
`overseer-drafts` (rig-overseer-2026-10-18-overseer-drafts-land-untracked-and-nothing-triages-them). The page lists that branch's
`proposed/` next to the line's, and its promote action merges or cherry-picks the commit. The digest should link to the page instead of
naming the commit when this lands.
