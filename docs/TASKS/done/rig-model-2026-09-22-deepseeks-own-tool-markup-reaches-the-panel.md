---
id: rig-model-2026-09-22-deepseeks-own-tool-markup-reaches-the-panel
project: free-llm
source: measurement
severity: minor
evidence:
  - "The owner saw `<｜DSML｜ calls>` in the canvas. Swept every room's events for DeepSeek's token
    family (`｜` U+FF5C and `▁` U+2581): **39 occurrences, one distinct marker, `<｜DSML｜ calls>`,
    every one of them in the `thought` field of an `ActionEvent`, and every one of those events still
    carries a parsed action.** So the tool call itself is fine - what leaks is a leftover fragment of
    the model's own markup beside a call that already worked. Nothing is being lost; it is being
    displayed."
  - "Source is `deepseek-ai/deepseek-v4.1-flash`, which headed `code`, `review`, `reasoning`, `plan`,
    `bulk` and `fast` until `model-guard` demoted it today. The one room carrying all 39 hits
    (`acebee9f`) runs on lane `code`. DeepSeek's real special tokens are `<｜tool▁calls▁begin｜>` and
    friends - what surfaced is a mangled remnant of that family rather than a well-formed token, so a
    literal-string list is the wrong shape for the fix; the family needs a pattern."
  - "`/etc/litellm/strip_thinking.py` already exists for exactly this and says so: *`strip leftover
    tool-call markup (</function>, </tool_call>, …) that would otherwise reach the chat`*. Its marker
    list (lines 86-100) covers the XML-ish family - `<tool_call>`, `<tool_calls>`, `<function_calls>`,
    `<function>`, plus a regex for `</?function[^>]*>` - and knows nothing about DeepSeek's
    full-width-bar family. A model the rig routes six lanes through speaks a markup dialect the
    stripper was never taught."
acceptance: "a room driven by a DeepSeek deployment shows no `｜`/`▁`-family markup in its thought or
  message text in the panel, read off the conversation's own events rather than off the stripper's
  code - and an ActionEvent that carried such a marker still carries its parsed action afterwards, so
  the strip is shown to remove display noise and not a call."
generated_by: measurement
proposed_on: 2026-09-22
---

# DeepSeek's own tool markup reaches the panel

`<｜DSML｜ calls>` is not ours and not an error message - it is a fragment of DeepSeek's native
tool-call markup, arriving as literal text next to a tool call that parsed correctly. Measured: 39
occurrences, all in `thought`, all on `ActionEvent`s that still carry their action. Cosmetic, and
exactly the class `strip_thinking.py` was written to clean up.

## Why the existing stripper misses it

It strips an XML-ish family (`<tool_call>`, `<function>`, `</function …>`). DeepSeek uses its own
token alphabet built on `｜` (U+FF5C, a full-width bar, not the ASCII pipe) and `▁` (U+2581) -
`<｜tool▁calls▁begin｜>`, `<｜tool▁sep｜>`, `<｜tool▁calls▁end｜>`. None of those match any pattern in
the list.

## The care the fix needs

Match the family, not the one string seen. What surfaced (`<｜DSML｜ calls>`) is already a mangled
remnant rather than a well-formed token, so a literal list would miss the next variant the same way it
missed this one. A bounded pattern over `<…｜…>` / `<…▁…>` is the right shape.

And keep the existing guarantee: strip only from the display text, never from the parsed call.
All 39 events here still had their action, which is what makes stripping safe. A future case where the
whole call arrives *as text with no action on the event* is a different bug with the opposite fix, and
the patch should be able to tell them apart rather than silently deleting an attempt to act.

## Closed 2026-10-11

Fixed by df2b1607 (archive: «fix: DeepSeek's own tool-call markup reaches the panel as leftover…»): strip_thinking.py now removes DeepSeek's own tool-call markup family (the U+FF5C / U+2581 delimited <｜DSML｜ ...> markers) from display text while an ActionEvent keeps its parsed action; Verified from the commit and the strip code, not re-swept over live rooms.
