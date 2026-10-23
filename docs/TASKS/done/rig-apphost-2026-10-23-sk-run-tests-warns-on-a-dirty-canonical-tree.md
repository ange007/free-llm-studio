---
id: rig-apphost-2026-10-23-sk-run-tests-warns-on-a-dirty-canonical-tree
project: free-llm
source: review
severity: major
status: done
resolved_on: 2026-10-23
outcome: "sk-run tests|phpunit|unit|e2e print the commit and the uncommitted paths of the tree they run, and 'tested a dirty tree' before ---EXIT: (tree_report_head/foot in sk-run-tools.sh, called from run()); shown against the real vicus tree read-only: its 6 uncommitted paths listed; proj-test delegation passes the output through. The --commit/--branch clean-worktree alternative was not built (the warning meets the acceptance); 5 tests"
depends_on: []
evidence:
  - "The vicus review of 2026-10-23: `sk-run tests vicus` ran the canonical tree including another session's uncommitted edits (routes/api.php, app/Http/Kernel.php, a new middleware, a test, tmp-roles.php); 5 failures came from those edits, not from the commit under test, and nothing said so."
acceptance: "sk-run (and proj-test where it delegates) prints the uncommitted paths of the tree it tests and marks the result 'tested a dirty tree', or runs a named commit in a clean worktree when given --branch/--commit; a test on a scratch repo with one dirty file shows the warning and the clean run."
generated_by: review
proposed_on: 2026-10-23
priority: P2
estimate_h: 3
---

# sk-run says when it tests a tree with uncommitted edits

A result must name what it tested: a commit, or a commit plus someone's work in progress.
