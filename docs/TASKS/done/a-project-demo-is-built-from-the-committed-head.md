---
id: a-project-demo-is-built-from-the-committed-head
project: free-llm
source: measurement
severity: major
status: done
resolved_on: 2026-10-12
outcome: "demo builds use git archive of the base head as the compose project directory; a failed build is told once per head; rebuild-demo retries a failed head. Not installed yet (sk-run, sk-demo.py to 105)."
evidence:
  - "2026-10-12: sk-follow-demos failed for pie-js for hours (heads 949426c, 5235e23, 541368b, 943cc09): `npm ci` 'Missing: @pie-js/plugin-image@0.0.1 from lock file'. The build's `COPY . .` took in the main tree's stale, git-ignored package-lock.json; the clean-checkout test slots never saw it."
  - "demo_follow_one recorded .sk-follow-failed and skipped the head silently; the owner looked at a stale demo for hours."
---

# What was wrong

A compose demo was built from the project's main tree on the app host, so untracked and ignored files reached the build.

# What changed

- `sk-run` `demo_make_context`: `git archive <head>` extracted to `$STACKS/<stack>/context`. `sk-demo.py render` takes
  `SK_DEMO_CONTEXT` and makes that directory the compose project directory (and the project's compose.demo.yaml is the
  committed one), so `context: .` and every relative path point at the clean copy. Chosen over `docker build` with a
  copied Dockerfile because it edits neither the project's file nor needs a second Dockerfile; later `ps`/`down` read
  the same directory. A committed lock gets `npm ci`; an ignored one is absent and the build's `npm install` path runs.
  Used by `demo_rebuild` (rebuild-demo, follow-demos, `up`) and by `new-app <project>-demo`; a preview of a room's tree
  keeps its working files by design. `.sk-built-head` is the sha that was archived.
- `demo_notify_failed`: one `rig-notify` (source sk-run, kind `demo-build-failed:<stack>:<head12>`) with the last
  build lines; `.sk-notified-head` stops a repeat for the same head, a good build clears it. The build output is kept
  in `.sk-last-build.log`.
- `rebuild-demo <stack>` now retries a failed head and ignores the coalescing window; `follow-demos` keeps both.
  DEMO_FOLLOW_MIN coalescing is unchanged.
- Binds in a project's demo file still resolve against the main tree (read-only), as before.

# Acceptance

tests/test_a_project_demo_follows_its_base_branch.py: context holds only committed files; rebuild renders against the
context; one notice, folded repeats, new head notifies again; rebuild-demo retries. Live (read-only) on 105: pie-js
head fa15b663686e exports 521 files = the 521 tracked, no package-lock.json, node_modules, dist or coverage.
