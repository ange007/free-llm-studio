---
id: rig-panel-2026-09-29-small-polish-favicon-and-mixed-language-labels
project: free-llm-studio
source: measurement
severity: minor
evidence:
  - "Live, 2026-09-29: `GET https://192.168.1.232:8100/favicon.ico` returns 404 and logs a console
    error, reproduced on every page load measured during this audit (/, /tasks, /dash, /providers,
    /settings) - noted previously as 'pre-existing and unrelated' in
    docs/TASKS/proposed/rig-panel-2026-09-27-one-review-item-per-task.md's own proof section, still
    unfixed as of this pass."
  - "Agent-authored content (task titles like 'kontrl-tariff-34-benefits-not-editable', owner-report
    quotes, closed-task root-cause summaries e.g. 'Merged into `future` as 15d7be5, fast-forward, by
    the operator's agent... Root cause: `packages/core/tsconfig.json` had no `exclude`...') renders in
    English with no visual or semantic marker, inline among Ukrainian labels and headings throughout
    `/`, `/tasks` and closed-task summaries (screenshots 08, 09, 10 in
    docs/TASKS/evidence/rig-panel-2026-09-29-ux-audit/)."
acceptance: "favicon.ico resolves with a 200 and no console error on any panel page; agent-authored
  English content blocks (task titles/summaries/quoted reports) are wrapped with `lang=\"en\"` (or an
  equivalent marker) distinct from the surrounding `lang=\"uk\"` chrome - proven by rig/panel-smoke
  (its existing per-page console-error check already fails on the favicon 404 today) plus a tier-3
  check for `lang` attribute coverage on task-summary text nodes."
generated_by: measurement
proposed_on: 2026-09-29
priority: P2
estimate_h: 1
triage: "no `rel=icon` or favicon handler anywhere in review-server or pages (2026-10-13)"
---

# Small polish: favicon and mixed-language content labelling

Two low-effort, unrelated-to-each-other fixes bundled per the "group tiny fixes" convention, since
neither is worth its own task file:

1. `favicon.ico` 404s on every page load. It has been noted as a pre-existing, harmless console error
   in at least one prior task's own proof section, but it still fires today and is the one console
   error `rig/panel-smoke`'s zero-console-errors check has to special-case around.
2. Task titles, owner-report quotes and closed-task root-cause summaries are written in English
   (reasonably - they are often literal quotes or code-adjacent technical prose) but carry no `lang`
   marker distinguishing them from the Ukrainian interface text they sit next to. This does not block
   understanding for the panel's one bilingual operator, but it is inconsistent with the rest of the
   panel's careful `lang="uk"` framing and would matter for a screen reader or a translation tool.

## What changes

- Add a real favicon (even a minimal one) served from `/static/` or inline as a data URI, so the 404
  stops firing.
- Wrap agent-authored English text blocks in `lang="en"` where they render inside `lang="uk"` pages.

## Out of scope

Translating agent-authored content into Ukrainian, or changing what content is quoted verbatim - both
are deliberate (quotes should stay quotes); this task only asks for correct language markup.
