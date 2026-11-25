---
id: rig-release-2026-11-25-docs-name-only-existing-paths
project: free-llm-studio
source: review
severity: minor
depends_on: []
evidence:
- "docs/OPERATOR.md names about 20 backticked repository paths that do not exist (2026-11-25 audit), e.g. lines 564-565 `tests/identity-corpus.py` and `tests/rating-match.py`, 711 `rig/json.py`, 969 `docs/TASKS/plans/`, 992 and 1284 `tests/test_core_parity.py`."
- "SETUP-NEW-RIG.md:215 names `devtools-stacks/litellm/litellm-local-fixes`, which does not exist."
- "README.md:66 and README.uk.md:50 link to `keys.md`, a git-ignored file: the link is dead for anyone but the owner."
- "docs/TASKS/BACKLOG.md says 207 tasks and 3 P0; on 2026-11-25 docs/TASKS/proposed held 208 files, 12 of them P0."
acceptance: "A new test tests/test_docs_paths_exist_2026_11_25.py extracts every backticked path that starts with a top-level directory of the repository (rig/, tests/, docs/, devtools-stacks/, core/) from docs/OPERATOR.md and SETUP-NEW-RIG.md and asserts each exists (with a short, commented allow-list for files created at runtime); it fails before the doc fixes and passes after."
files: "docs/OPERATOR.md, SETUP-NEW-RIG.md, README.md, README.uk.md, docs/TASKS/BACKLOG.md, tests/test_docs_paths_exist_2026_11_25.py"
check: "python3 -m pytest -q tests/test_docs_paths_exist_2026_11_25.py"
generated_by: agent
proposed_on: 2026-11-25
priority: P2
estimate_h: 4
---

# Every repository path the operator docs name exists, checked by a test

Write the test first, then fix each dead path in the docs to the file's current location or remove the stale sentence. Replace the keys.md links in both READMEs with a sentence saying where an operator keeps their keys (no link). Refresh the counts in docs/TASKS/BACKLOG.md or make it say it is generated and where from.

Part of the public-release plan (2026-11-25): build from a commit (make-public), stop new private references (ratchet), current docs, a tidy root; then lower the ratchet per directory and close rig-core-2026-09-30-user-facing-text-is-hardcoded-ukrainian, rig-core-2026-10-05-incident-history-leaves-the-code, rig-host-2026-10-25-three-host-only-scripts-name-the-kit-and-live-in-no-repository and free-llm-core-2026-10-26-release-lib-and-tools-release.
