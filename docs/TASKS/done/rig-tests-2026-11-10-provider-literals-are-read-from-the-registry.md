---
id: rig-tests-2026-11-10-provider-literals-are-read-from-the-registry
project: free-llm-studio
status: done
resolved_on: 2026-11-10
outcome: "The new test builds the literal set from providers-registry.json (id, allowance, prefix word, aliases, free_marker, spent_words), scans every executable file of core/litellm and modelplan/, and holds the hits found today (92) in REMAINING with a reason; a new hit or a vanished one fails. The core files in it were not edited here. Commit: 2fa04e58e."
priority: P2
severity: minor
source: measurement
estimate_h: 1.5
files: tests/test_provider_literals_from_registry_2026_11_10.py
check: rig/slot-test <slot> tests/test_provider_literals_from_registry_2026_11_10.py
evidence:
  - "tests/test_provider_names_are_not_in_code.py holds a hand list of 19 provider names and a hand list of files; a registry provider outside them was never looked for."
acceptance: "A provider word of the registry added to core gateway code, or a listed hit removed, fails the test."
---

# Provider literals are read from the registry

The new test builds the literal set from providers-registry.json (id, allowance, prefix word, aliases, free_marker, spent_words), scans every executable file of core/litellm and modelplan/, and holds the hits found today (92) in REMAINING with a reason; a new hit or a vanished one fails. The core files in it were not edited here.
