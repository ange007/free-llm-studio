---
id: rig-bridge-2026-09-26-a-project-without-a-test-suite-can-never-merge
project: free-llm
source: owner
severity: important
evidence:
  - "2026-09-26: the owner asked to merge everything mergeable. Two rooms were refused even though the
    reviewer said ok and each diff is one `.gitattributes` line (`* text=auto eol=lf`) plus a task note:
    726380ef imgcrop-01 and b93d37ef jqmd-01. Both refusals read 'зеленого прогону не зафіксовано -
    невідоме це не зелене'."
  - "vue-image-crop: its package.json has no `test` script (only build:lib, build, prepublishOnly).
    component_gate_run recorded 'npm test вийшов з кодом 1 і не надрукував підсумку тестів - набір не
    запустився'. Every future code change in that project will stay unmeasured."
  - "jQuery.myData: its package.json has no scripts at all. The gate never reached the suite:
    'sk-run відмовив: .../jQuery.myData/node_modules is the rig's link to jQuery.myData's node_modules'.
    That is a refusal by sk-run, and it is a bug of its own."
  - "diff_is_docs_only (bridge.py, DOCS_ONLY_EXT = .md .markdown .txt .rst .adoc) is the only way through
    for a project that has no suite. A one-line `.gitattributes` does not qualify."
acceptance: "for a library project with no `test` script, the gate runs what the project does have: its
  `build` script if present, otherwise the validate tool's syntax check over the changed files. It
  records that result as green or red with test_scope naming it (for example 'build only'), and the card
  says which one was run. For jqmd-01 the sk-run refusal on the node_modules link is fixed or explained.
  Both 726380ef and b93d37ef then merge from the panel, and a project that has a suite is unchanged."
generated_by: owner
proposed_on: 2026-09-26
---

# A project without a test suite can never merge

"Unknown is not green" is the right rule. But for a project that has no suite, "unknown" is permanent,
so every code change there waits for a person who has no measurement to look at either. The project
does have checks it can run: a build, or a syntax check of the changed files. Running those is weaker
than a suite and must be labelled so, but it is a measurement.

## Closed 2026-10-11

Fixed by 49ce0017 (archive: «fix: a library project with no test script can now turn the merge…»): rigcore/gate/tests.py (line ~410) runs the project's build script when it has no test script, else the validate tool's syntax check over the changed files, records test_scope accordingly and exempts a suite-less project from the 'partial scope refuses' rule.
