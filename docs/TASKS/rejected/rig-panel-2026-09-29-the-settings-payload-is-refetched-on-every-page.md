---
id: rig-panel-2026-09-29-the-settings-payload-is-refetched-on-every-page
project: free-llm
source: measurement
severity: minor
evidence:
  - "Live, 2026-09-29, measured via `performance.getEntriesByType('resource')` on both / and /tasks in
    the same browser session: `/api/dash/settings` transferred 151,533 bytes on the review page's load,
    then transferred again (same size, fresh request) on navigating to /tasks - a full top-level page
    navigation refetches it rather than reusing what the previous page already had."
  - "The same call is made from /, /dash and /providers as well (each page includes `panel.js`, which
    reads `settings_answer()` for the topbar's per-browser controls and the appearance/language
    defaults) - so a session that visits four pages transfers this same ~150KB four times."
acceptance: "navigating between two top-level panel pages in the same browser session (e.g. / then
  /tasks) issues at most one `/api/dash/settings` request total, with the second page reusing a cached
  copy (sessionStorage, an in-memory module cache, or equivalent) unless the settings schema has
  actually changed - proven by a test asserting exactly one `/api/dash/settings` network request across
  two sequential page loads in one session."
generated_by: measurement
proposed_on: 2026-09-29
---

# The settings payload is refetched in full on every page

`/api/dash/settings` is a large (151KB) payload - the settings schema plus every field's current value
and its inline help text - and every one of the panel's five pages fetches it fresh on load, even though
its content does not change between two page loads seconds apart in the same session. A short session
that visits `/`, `/tasks`, `/dash` and `/providers` transfers this same ~150KB four separate times for
no reason tied to anything the user did.

## What changes

Cache the settings response for the lifetime of the browser session (or a short TTL) and reuse it across
page navigations within `panel.js`, refetching only when something on the current page actually needs a
fresh read (e.g. right after the settings page itself saves a change).

## Out of scope

Trimming what `/api/dash/settings` contains, or changing the settings page's own inline-help design
(explicitly called out as a strength elsewhere in this audit) - this task is about not re-sending the
same bytes on every navigation, not about shrinking them.

## Closed 2026-10-13 (triage): obsolete

Reason: live /api/dash/settings is 62 KB (not 151 KB); only settings.html and projects.html fetch it
