---
id: rig-release-2026-11-25-make-public-builds-from-a-commit
project: free-llm-studio
source: measurement
severity: moderate
status: done
resolved_on: 2026-11-26
outcome: "make-public.sh --ref <commit> builds from git archive (ignored files, docs/TASKS and docs/research cannot travel; public noreply first-commit author, autocrlf off); audit --side core over make-public output: 2809 findings (git archive of origin/future incl. docs/TASKS: 6472; old rsync build: 9829)"
depends_on: []
evidence:
- "rig/make-public.sh copies the working tree with `rsync -a \"${EXCLUDE[@]}\" \"$SRC\"/ \"$OUT\"/`, so git-ignored files that exist locally travel too."
- "2026-11-25, `rig/make-public.sh --out <tmp>` then `python3 rig/publish-audit.py --side core <tmp>/out`: 9829 findings; the same audit over `git archive origin/future` (fdb40d0e) unpacked: 6472. The difference is git-ignored local directories (a whole copied worktree and browser page snapshots with e-mail addresses) that rsync copies and git archive would not."
- "The same 2026-11-25 audit over `git archive origin/future`: 2031 of the 6472 findings are in docs/TASKS/ (room ids, host names, measured stories); make-public.sh's EXCLUDE list does not name docs/TASKS."
- "The first commit make-public makes is in a fresh repository whose author is whatever the local git config says; the public history should carry one public author (a noreply address)."
acceptance: "A new test tests/test_make_public_from_commit_2026_11_25.py builds a throwaway git repository, adds an ignored file and a docs/TASKS file, runs `rig/make-public.sh --ref HEAD --out <tmp>` and asserts the ignored file and docs/TASKS are absent from the output while a tracked file is present; it fails before the change and passes after, and tests/test_publish_audit*.py stay green."
files: "rig/make-public.sh, tests/test_make_public_from_commit_2026_11_25.py"
check: "python3 -m pytest tests/test_make_public_from_commit_2026_11_25.py"
new_files: tests/test_make_public_from_commit_2026_11_25.py
generated_by: agent
proposed_on: 2026-11-25
priority: P1
estimate_h: 3
---

# Make-public builds the public tree from a commit, not from the working tree

`rig/make-public.sh` gains `--ref <commit>` (default `HEAD`) and assembles the public tree from `git archive <ref>` instead of rsync of the working directory, so only committed files can travel. Add `docs/TASKS` (and `docs/research` if the audit shows it private) to the excluded paths. Optionally accept `--author "Name <noreply address>"` for the first commit of the public repository. Keep the existing exclusions and the pre-publication report.

Part of the public-release plan (2026-11-25): build from a commit (make-public), stop new private references (ratchet), current docs, a tidy root; then lower the ratchet per directory and close rig-core-2026-09-30-user-facing-text-is-hardcoded-ukrainian, rig-core-2026-10-05-incident-history-leaves-the-code, rig-host-2026-10-25-three-host-only-scripts-name-the-kit-and-live-in-no-repository and free-llm-core-2026-10-26-release-lib-and-tools-release.

# What changed

- :  (default HEAD), the tree is  (tar excludes replace rsync; same exclusions, plus docs/TASKS and docs/research, which the audit shows private: 353 findings);  for the first commit (default a noreply placeholder, never the local git identity);  in the output repository.
- : throwaway repository; ignored file and docs/TASKS absent, tracked file present; the tree is the given commit, not the working directory; the author is public.
