---
id: rig-core-2026-10-25-the-node-and-php-result-parsers-join-the-registry
project: free-llm
source: operator
severity: minor
priority: P3
estimate_h: 6
depends_on: []
evidence:
  - "Toolchain packs design 2026-10-25, section 8 and step s2: the registry `rigcore/actions/parsers/` was to take the old vitest, jest, phpunit (+ Pest), pytest and playwright readers 'extracted unchanged', with a corpus test (every saved log in /var/lib/rig/sk-raw through the old chain and the registry: same state, counts and failing ids) before the old chain is deleted (s9)."
  - "As built in s2 the registry holds the new parsers only (flutter-test, dart-analyze, dart-format, go-test, go-vet, build), and `rigcore.actions.result` dispatches to them on the `---SUITE ... parser=` header. The old chain in result.py is ONE blended reader (`_TESTS_COUNT`, `shape`, `load_error`, `load_site` serve every runner at once), so splitting it per runner changes behaviour exactly where the corpus test would have to prove it does not - and no node or php run prints a header until those runners move onto packs (s6/s7)."
acceptance: "(1) With node22 on `builtin:node` (s6) and php83 on `builtin:php` (s7) printing the header, the five runners are parser modules of the registry. (2) A corpus test replays every log in /var/lib/rig/sk-raw on CT 109 through the old chain and the registry: state, counts and failing ids identical (an operator run, its numbers in the task's closing note). (3) Then the old chain of result.py is deleted (s9) and test_actions_result.py still passes unchanged."
generated_by: operator
proposed_on: 2026-10-25
---

# The node and php result parsers join the registry

Step s2 of the toolchain packs built the registry for what the new packs print and left today's chain as the reader of every run without a
header. This is the rest of section 8: the old runners as registry modules, proved equal on the saved logs, then the chain removed.
