---
id: free-llm-core-2026-10-26-release-lib-and-tools-release
project: free-llm-core
source: operator
severity: minor
priority: P2
estimate_h: 4
depends_on: [free-llm-core-2026-10-26-contract-md-carries-the-level-table]
evidence:
  - "docs/design/2026-10-25-self-update-from-release-tags.md section 1: the shared release code (semver, describe, verify, the version-file schema) lives in `core/lib/release.py`, and the core cuts its own tags with `tools/release`."
  - "The studio side is written and tested against a copy of that interface: `rig/releaselib.py` (API = 1, stdlib only, no rig path) and `rig/releasecut.py`, tests `tests/test_release_lib_2026_10_26.py` and `tests/test_release_cut_2026_10_26.py`. `rig/releasecut.load_lib` prefers `core/lib/release.py` when the pin carries it and its `API == 1`."
  - "The core has no tag, no `release.toml`, no CHANGELOG section for a release, and `core/tools/` does not exist (core 5f9363c9)."
acceptance: "`lib/release.py` is rig/releaselib.py of the studio at the commit that files this task, byte for byte except the docstring's first paragraph, with the same public names (`API`, `ReleaseError`, `parse_semver`, `tag_of`, `bump`, `next_version`, `latest`, `load_manifest`, `post_entries`, `with_version`, `describe_text`, `describe`, `tag_commits`, `moved_tags`, `withdrawn_tags`, `published_tags`, `verify_tag`, `validate_record`, `run_git`, `WITHDRAWN`, `PUBLISHED`), and a core test that is the studio's `tests/test_release_lib_2026_10_26.py` with its fixtures. `tools/release` is the core's `cut --candidate|withdraw|publish|describe` (the same verbs as the studio's `rig/rig-release`; the core has no rig-ship, so check 3 (the plan) is replaced by `install/` dry-run refusals the core names itself, and check 4 (contract) is replaced by `release.toml contract` equal to the `## 0. The contract level` number of `docs/contract.md`), with a `CHANGELOG.md` holding `## Unreleased`. The studio then pins the core with `rig/core-pin`; `load_lib` takes the core's file and `tests/test_release_lib_2026_10_26.py` and `tests/test_release_cut_2026_10_26.py` pass unchanged. No tag is cut by this task."
generated_by: operator
proposed_on: 2026-10-26
---

# The core carries the release library and its own release tool

The studio's self-update design puts the shared release code in the core, so the core's own `free-llm update` (a later task) and the studio read one
implementation. The studio wrote it first, as `rig/releaselib.py`, so that s2/s3 could be proven; this task moves it into the core and gives the core
its own `cut`. Section 1 of the design lists the refusals; section 4 the verification (`git verify-tag` against an allowed-signers file, SSH signatures).
