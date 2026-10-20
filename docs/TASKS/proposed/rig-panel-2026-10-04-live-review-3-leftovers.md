---
severity: minor
priority: P2
estimate_h: 3
triage: "leftovers listed in task; not re-checked item by item. Unverified (2026-10-13)"
---

# What live review 3 found and the fix round did not touch

`docs/research/panel-redesign-2026-10-04/live-review-3.md` listed 12 must-fix items and a set of nice-to-haves. The fix round
(`rig/.panel-live-review-3-2026-10-04.py`) did must-fix 1-9 in the operator's order, plus the small ones: the project automation behind
a fold (P3), the empty projects in one fold (P5), a hint for the gave-up buttons and the «Злиття і правки після рев'ю» heading (I4, I5), the
tautology on the umbrella card (T6) and the junk about lines (P4). These are left, each with its evidence in the review.

## Left

- **T4, the attempts list contradicts itself.** `taskpage.task_page` takes the task row's own room as `current`, which can be an older
  attempt than the newest in the list, so «поточна» sits on the second row while the why block calls the top one «Попередня спроба».
  Say which attempt the review and the diff belong to, or make `current` the newest unless a room is live.
- **Z4, the stuck rooms in the headline are reviewer rooms** the owner cannot act on, one still titled «рев'ю: --- Рев'ю подивилось…»;
  the fold says «застрягли 4» where the headline says 2. The title is cut from the reviewer's first line in `review-server`.
- **Z5, Z6, Z7, Z8, T10, jargon and grammar:** «lane», «canvas», «ворота», «гігієна», «validate», «база: база:»; «1 живих», «36 s тому»,
  «2 знахідок», «ще 4 файлів»; the negative OpenRouter balance has no colour; three plan rows at «00:00».
- **I3, «Кіл автофіксу: 1» beside «кіл: 3»** count two different things with one word.
- **I6, a verdict card never shows its items**; **I7, T7, a closed question** is filed under «тут нічого не треба» and not mentioned on its
  task page; the ask task page still says «рев'ю ✓» beside «прогін · не виміряно».
- **T5, the about line cut mid-word** (pie-js-04) comes from `task_file_facts` in `review-server`, which cuts at a fixed length.
- **T9, one button style** for the same decision on the inbox and on the task page.
- **P7, desk project names break mid-word**; the pills «потребує мене» + «тобі» repeat each other.
- **The theme and EN controls appear twice on a phone**; no «назад до Потребує мене» cue on a task page opened from the inbox.

## Acceptance

Each is measured on a live render at desk 1440 and phone 390 and 360, light and dark, as the review measured it.

## Status 2026-10-04, panel batch 5 (the small ones are done)

Done: **T4** (the page is about the newest attempt unless one is live: `taskpage.default_room`, so «поточна», the review and «Попередня спроба» agree);
**Z4** (a reviewer room is named by the task it reviews, never by the message its first line was; the headline counts every stuck room the fold counts);
**Z8, T10** grammar (`{n|one|few|many}` in `t()`: «1 жива», «2 знахідки», «ще 4 файли», «36 с»); **I3** («Кіл автофіксу» is «їх уже N раз віддавали кімнаті»,
no longer next to «кіл: 3» of the review); **T5** (the about line is cut at a word by the pages, no longer mid-word at 220 characters in `review-server`);
**P7** (project names break at their slash; «потребує мене» + «тобі» not twice); the theme and EN controls once on a phone; the «← Потребує мене» cue
on a task page opened from a list.

Left: **Z5, Z6, Z7** (jargon on Зараз, the negative OpenRouter balance, the three «00:00» plan rows), **I6** (a verdict card shows no items), **I7, T7**
(a closed question, the ask task page's «рев'ю ✓» beside «прогін · не виміряно»), **T9** (one button style for one decision), **T10**'s unexplained words
(«ворота», «гігієна», «validate», «База: база:»). They need wording the owner chooses or a design call, not a fix.
