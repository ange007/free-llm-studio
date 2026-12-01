# Changelog

Release notes of free-llm-studio. `rig/rig-release cut` moves the text under `## Unreleased` into the next version and uses it as the tag's message.

## Unreleased

## 0.1.0 (2026-12-02)

- The first release. `core/` pins core `v0.1.0` (`core.pin`); the cut verifies that core tag's
  signature and its contract level against `core.pin` before signing the release tag.
- `rig-release cut` runs the s4 gate as two slot runs instead of one: `tests/two-version` (the
  cross-version writer -> reader proof) and the new release-only suite `tests/mutation`, which runs
  a producer of the candidate revision mutated in its own line - the contract field gone, the write
  of its artifact gone, or no producer at all - and requires the previous release's reader to report
  that it could not read instead of presenting a value it did not read. Each suite is its own slot
  run (one pytest process per test directory), both reading the one immutable pair of commit SHAs.
  A cut refuses when either suite is missing from the tree or does not run green.

