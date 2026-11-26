---
id: rig-release-2026-11-25-repository-root-holds-entry-files-only
project: free-llm-studio
status: done
resolved_on: 2026-11-26
outcome: "tests/test_repo_root_files_2026_11_25.py lists the tracked root files and asserts they are exactly an allow-list of entry files. The empty root oh-provision is deleted. setup.md, LOCAL-MODEL.md, README-core.md and PRESENTATION.md moved to docs/, models.md, models-paid.md, providers.md and model-bench-2026-08-05.txt to docs/models/, with every reference updated (READMEs, SETUP guides, agent-rules, install-local-model.sh, rig-update and ollama-remote.socket comments, rig-manifest.py and both manifests). Left in the root with a reason in the allow-list: log.md and model-audit.md (written by session tools and the model-audit-report host script), shared-map.md (written by shared-map-gen on the host), README-public.draft.md (renamed to README.md by rig/make-public.sh)."
source: review
severity: minor
depends_on: ["rig-release-2026-11-25-docs-name-only-existing-paths"]
evidence:
- "2026-11-25: the repository root has 39 tracked loose files."
- "`oh-provision` at the root is a tracked 0-byte file (blob e69de29); the real script is devtools-stacks/host-scripts/oh-provision. tests/owner-project-names-ratchet.json:179 mentions the name."
- "Root documents with their reference counts outside docs/TASKS: setup.md 16, models.md / models-paid.md / providers.md 7-21 each, LOCAL-MODEL.md 7-8, shared-map.md 19, README-core.md / README-public.draft.md / PRESENTATION.md 4-5 each."
- "Root names pinned by code stay: release.toml (read by rig-release), AGENTS.md, CLAUDE.md, agent-rules.md, setup.sh, bootstrap.sh, install.sh, install.ps1, core.pin, README.md, README.uk.md, LICENSE, SECURITY.md, CONTRIBUTING.md, CODE_OF_CONDUCT.md, CHANGELOG.md. log.md and model-audit.md are already excluded from the public tree by rig/make-public.sh."
acceptance: "A new test tests/test_repo_root_files_2026_11_25.py lists the tracked files at the repository root with `git ls-files` and asserts they are exactly an allow-list of entry files (the pinned names in the evidence plus the SETUP-*.md guides if they stay); it fails before the moves and passes after, and every reference to a moved file (grep over rig/, tests/, devtools-stacks/, docs/ and the READMEs) points at its new path."
files: "oh-provision, setup.md, models.md, models-paid.md, providers.md, LOCAL-MODEL.md, shared-map.md, README-core.md, README-public.draft.md, PRESENTATION.md, tests/test_repo_root_files_2026_11_25.py"
check: "python3 -m pytest tests/test_repo_root_files_2026_11_25.py"
new_files: tests/test_repo_root_files_2026_11_25.py
generated_by: agent
proposed_on: 2026-11-25
priority: P2
estimate_h: 6
---

# The repository root holds only entry files; documents move under docs/

Delete the empty root `oh-provision` (update tests/owner-project-names-ratchet.json if it counts it). Move the listed documents to docs/ (docs/models/ for the model and provider notes), updating every reference found by `git grep -n <name>`. Leave log.md where it is if moving it breaks the rig's writers (it is excluded from the public tree anyway) and say so in the allow-list comment.

Part of the public-release plan (2026-11-25): build from a commit (make-public), stop new private references (ratchet), current docs, a tidy root; then lower the ratchet per directory and close rig-core-2026-09-30-user-facing-text-is-hardcoded-ukrainian, rig-core-2026-10-05-incident-history-leaves-the-code, rig-host-2026-10-25-three-host-only-scripts-name-the-kit-and-live-in-no-repository and free-llm-core-2026-10-26-release-lib-and-tools-release.
