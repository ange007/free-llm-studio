# -*- coding: utf-8 -*-
"""The backlog for the review panel: what was asked for and done, and what is worth doing next.

Filed as a task in free-llm's own docs because the panel is rig infrastructure, not a project's code. The
"next" list is deliberately ordered by what a review actually spends time on, measured against how this
panel is used: read a card, decide whether it is worth opening, walk the files, leave a line, decide.
"""
import io
import os

PATH = "/opt/data/cloud/mega/Domains/free-llm/docs/TASKS/rig-review-02-panel-ux.md"
os.makedirs(os.path.dirname(PATH), exist_ok=True)

TEXT = """---
id: rig-review-02-panel-ux
project: free-llm
source: owner-report
severity: minor
evidence:
  - "measured 2026-09-07 before any change: 14 records over 5 branches, 13 of the branches deleted, the 14th 0 commits ahead of master, ages 1.4d to 14.5d, one branch carrying 4 records - i.e. nothing live and no sign of it on the page"
  - "the base branch was the literal string master in three places, so a diff in pie-js (default main) returned nothing at all"
  - "review-server was in /usr/local/bin on 109 only and was not in stacks-backup's list"
acceptance: "each item below either implemented with the page served (HTTP 200, the control present in the markup) or refused in this file with a reason"
generated_by: owner-report
---

# The review panel: what it needed, and what it still could use

## Done 2026-09-07

* **state, measured from git**: `live` (commits ahead, or uncommitted work) / `merged` (branch exists, zero
  ahead) / `branch gone` / `no branch`, with filter chips carrying counts and an empty state that says what
  it is hiding. The default filter is `live`.
* **when and where**: relative age on every card, `branch -> base`, project, size (`+added/-removed`, files),
  `+N commits`, `N uncommitted`. The base is asked of the repository (`origin/HEAD`, then main/master/future).
* **one card per piece of work**: review rooms of the same branch fold into the work itself as children -
  fourteen rows became eight cards. A review with no title of its own is named after the branch it reviews
  instead of the reviewer's shared preamble.
* **a summary line**: the reviewer's note if there is one, otherwise the first sentence of the objective; the
  verdict shows in the file pane's subtitle.
* **before/after**: a split view beside the unified diff, pairing a run of removals with the run of additions
  that replaced it. The choice is remembered.
* **a file tree** with single-child folders collapsed into one row, per-file `+/-`, a comment badge and a
  struck-through name for files marked viewed.
* **viewed marks** per file, kept in the review draft so they survive a reload; keyboard `j/k` files,
  `d` view mode, `v` viewed, `Esc` close.
* the panel is in `stacks-backup` now.

## Worth doing next, in the order a review spends its time

1. **A per-card "what changed" preview** - the three files with the largest diff, on the card itself. Deciding
   whether to open something is most of the work, and a file list answers it faster than a title.
2. **Grouping by identical file set across branches.** The owner asked for it; branch grouping covers the
   observed duplication (four records for one branch), but two branches touching exactly the same files is a
   different and real case - a re-drive after a failed run. It needs the file sets of *gone* branches to be
   remembered at the time the review was made, because after the branch is deleted there is nothing to
   compare. So: record the file signature into the goal snapshot when the review is created.
3. **A stale sweep with a reason.** A card that is merged or whose branch is gone should say *when* that
   happened (`merged into master 6 days ago`) rather than only that it did, and old ones should be archived
   out of the list by a rule rather than by a filter.
4. **Comment threads instead of single lines.** Today a comment is one line of text on one side of one line
   of a diff. A reply from the agent has nowhere to land, so the conversation happens in Telegram and the
   panel forgets it.
5. **Whole-file view with the diff inline**, so the lines around a change can be read without leaving the
   panel. This is the most common reason to open code-server instead.
6. **Word-level highlighting inside a changed line.** In a 120-column line with one changed argument, the
   line-level colour says nothing about what moved.
7. **A "next unviewed file" action** and a progress counter (`7 of 23 viewed`), so a long review can be
   resumed rather than restarted.
8. **Ignore whitespace / collapse large hunks** toggles: a reformatted file currently drowns everything else.
9. **A link into code-server** at the same file and line, for the cases where reading is not enough.
10. **A verdict form**, rather than the two buttons `merge` / `keep branch`: the bridge already understands
    a verdict with findings, and typing it in Telegram is a second place to hold the same decision.

## Refused, with the reason

* **Live reload of the page.** A review is read, not watched; a stale card is refreshed by opening it. Adding
  a socket for it would mean a second listener on this host for no measured gain.
* **Rendering the diff on the server.** The page is 50 KB of markup for a diff of any size, and the browser
  is where the interaction lives - moving rendering to Python would make the panel slower to change, not
  faster to read.
"""

io.open(PATH, "w", encoding="utf-8", newline="\n").write(TEXT)
print("wrote %s (%d chars)" % (PATH.rsplit("/", 1)[-1], len(TEXT)))
