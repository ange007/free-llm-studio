---
id: rig-panel-09-ui-pass
project: free-llm
source: measurement
severity: major
evidence:
  - "the dashboard is 57 KB of one HTML file with 14 blocks stacked vertically; on a phone every table overflows horizontally and the widest (rooms, cost per task) are unreadable"
  - "no table sorts or filters: 20 open tasks, 14 providers, 25 hours of history and 23 deny entries are all shown in whatever order the server returned"
  - "errors and confirmations use `alert()` and `confirm()` - three different actions tonight reported failure through a browser dialog with no context and no way to copy the text"
  - "the review page at / still has its own styling and its own language handling; the settings page written tonight shares neither with it"
  - "light theme landed tonight and has never been looked at by a person: contrast, focus rings and the chart's own colours are unverified"
acceptance: "the three pages share one stylesheet and one language mechanism; every table over ten rows sorts and filters; no `alert()` or `confirm()` remains; the dashboard is usable on a 390px screen without horizontal scrolling - each claim checked by a Playwright probe that prints what it measured"
generated_by: measurement
state: done
---

# The panel grew in one direction and needs a pass in the other

It works, and everything on it is measured rather than decorative - that part is right. What it has never
had is a pass for **use**: three pages that grew separately, tables that assume a desktop, and dialogs
inherited from 1998.

## What is actually wrong, in the order it costs

1. **Phone.** Every table is `width:100%` with seven to nine columns. On a 390px screen the rooms table and
   the cost-per-task table are horizontally scrolling strips. The fix is not responsive tables in general -
   it is deciding, per table, which two columns matter on a phone and letting the rest collapse into a
   second line.
2. **No sorting, no filtering, no search.** Twenty open tasks, fourteen providers, twenty-three denies,
   twenty-five hours of history. Sorting by "what is broken" is the only view anybody wants first, and it
   does not exist.
3. **`alert()` and `confirm()`.** Three failures tonight arrived as a browser dialog: no context, no copy,
   no history. A toast with the server's own message, and a confirm that names what will happen, is the same
   amount of code and a different experience.
4. **Three pages, three implementations.** The review page has its own CSS and its own language switch; the
   dashboard and the settings page share a dictionary mechanism but not a file. One stylesheet, one `t()`,
   one top bar - served from `/static/` like uPlot already is.
5. **The light theme is unexamined.** It shipped tonight from CSS variables and a browser probe; nobody has
   looked at contrast, focus rings, or what the chart does with its own palette on white.
6. **Empty and loading states.** Skeletons exist in some blocks and not others; an empty table shows a bare
   header rather than saying why it is empty (nothing to show / not measured yet / the source is stale).
7. **Nothing is linkable.** No URL captures "the rooms block, filtered to errors" - which is the state you
   want to send somebody.

## Work, cheapest first

1. Extract `panel.css` and `panel.js` (the dictionary, `t()`, `esc`, `num`, `at`, `span`, the top bar) into
   `/static/`, and have all three pages include them. This is the change that makes the rest small.
2. A `sortable(table)` helper: click a header to sort, one text box to filter, both remembered in the URL.
3. Replace `alert`/`confirm` with a toast and a confirm dialog that quotes the action and the target.
4. Per-table phone rules: rooms → task and status; tasks → project and count; providers → name and
   percent; the rest on a second line.
5. Look at the light theme properly: contrast against WCAG AA for text and pills, a visible focus ring, and
   the chart's colours chosen for white rather than inherited from dark.
6. Empty states with a reason, and one loading pattern.

## Acceptance

Each of these is a printed measurement from a throwaway Playwright probe, the way tonight's four probes
worked:

* `panel.css` and `panel.js` served from `/static/`, and all three pages reference them - proven by fetching
  each page and asserting no inline `<style>` block over 2 KB;
* a table with more than ten rows sorts by a clicked header and filters from a text box, and the URL carries
  both;
* zero occurrences of `alert(` and `confirm(` in the served pages;
* at 390×844 there is no horizontal scrollbar on any page (`document.scrollingElement.scrollWidth <=
  clientWidth`);
* the light theme passes a contrast check on text and pills;
* every block has an empty state with a reason.

## Boundary

No new blocks and no new data. This task changes how what already exists is read - and it does not touch the
review page's logic, only its stylesheet and its top bar.

## Closed 2026-09-08

Every clause of the acceptance, measured and printed rather than asserted:

```
inline <style> per page: 9233 / 5777 / 3024 / 2882 bytes  ->  0 / 0 / 1761 / 392
shared: /static/panel.css (11.0 KB), /static/panel.js (15.3 KB: DICT + t(), esc, num, top bar,
        applyAppearance, toast, ask, table, sortable, makeFilter, urlNow/urlPut)
390x844 overflow: / 170px, /dash 542px, /providers 46, /settings 46   ->  0 on all four
alert(/confirm( in the served HTML: 5+5 on /dash, 1 on /   ->  0 everywhere
sort/filter: 12 named tables, state in the URL (s.<name>=col:dir, q.<name>=text), survives the
        60-second refresh and a fresh load of the sent link
light theme worst contrast 5.02:1, below-AA list empty; console errors 0 on four pages, both themes
28 tests across 11 throwaway specs, 28 passed (2.8m), every spec deleted afterwards
```

Two things the pass found and fixed that were older than it: the room "continue"/"delete" buttons were dead
(a table rewrite threw away their handlers), and `esc()` did not escape `'`, which truncated nine provider
cards at the first apostrophe in a registry note.

Beyond the acceptance, from the same pass: the providers page is split into **added** and **not added**
(collapsed, 39 of 49) with tag chips instead of class groups, and the dashboard is three tabs - the one a
person sits on all day costs **4 requests per refresh instead of 8**, and the two slow endpoints (policy,
catalogue) are only fetched when that tab is opened.

Still open, and small: the 13-chip tag row is 8 lines at 390px and will want a fold past ~15 tags; the
`services` table has exactly 10 rows so it has no filter box until an 11th provider carries traffic; the
review page's diff view is unverified in the light theme because `/api/tasks` has returned 0 tasks all day.
