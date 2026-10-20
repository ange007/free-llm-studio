---
id: rig-model-2026-10-12-provider-audit-reads-a-name-model-plan-no-longer-has
project: free-llm
source: measurement
severity: important
depends_on: []
evidence:
  - "docs/research/2026-10-12-model-plan-split-design.md: provider-audit scrapes the model-plan source for KEY_ENV, which no longer exists, so it silently returns {} - the audit reports nothing and looks clean."
acceptance: "provider-audit imports what it needs instead of scraping source text, and fails loudly (non-zero, one line) when the name it needs is missing; a test covers both."
generated_by: operator
priority: P1
estimate_h: 1
triage: "Done by 75b1e949 (archive: «provider-audit: read the planner's key names from provider_map, stop…»), 462e859f (archive: «provider-audit: drop the planner-vs-registry key comparison, keep the…») (2026-10-13): see Triage close 2026-10-18 below (2026-10-18)"
status: done
---

# provider-audit reads a name model-plan no longer has

A silent empty result reads as "no problems". Found while designing the model-plan split.

## Triage close (2026-10-18)

Closed against the installed line on 2026-10-18 after checking every acceptance item against the code and its test.

Delivered by 75b1e949 (archive: «provider-audit: read the planner's key names from provider_map, stop…»), 462e859f (archive: «provider-audit: drop the planner-vs-registry key comparison, keep the…») (2026-10-13).

devtools-stacks/litellm/provider-audit reads the planner's key names from provider_map, the source scraping and planner-vs-registry comparison are gone, and main() stops with one line and a non-zero exit when the registry is unreadable or lists no providers (provider-audit:167-174). Test: tests/test_provider_audit_stops_when_it_reads_nothing.py.
