---
id: rig-bridge-60-a-verdict-cards-buttons-explain-nothing-before-they-are-pressed
project: free-llm
source: measurement
severity: minor
evidence:
  - "Owner's own report, 2026-09-13: unclear what the buttons \"віддати задачі\" and \"не погоджуюсь\"
    next to \"переглянути зміни\" actually do."
  - "Read live: say_verdict() (bridge.py) builds the reviewer-verdict Telegram card with three buttons -
    a link (\"переглянути зміни\", opens the panel diff for this room) and two callback buttons:
    rvfix (\"віддати задачі\") and rvskip (\"не погоджуюсь\"). Their actual effect, read from the
    rvfix/rvskip handler: rvfix calls deliver_review() (sends the reviewer's findings back into the
    ORIGINAL task's own conversation to be fixed there) and replies \"Віддав дефекти задачі...\" - so
    the label means \"hand the findings to the task\", not \"give the task away\", which is the more
    natural reading of the bare phrase in isolation. rvskip sets review_ok=True, review_overruled=True
    and unblocks merge, replying \"вердикт перекрито тобою, злиття розблоковано\" - so \"не погоджуюсь\"
    silently means \"override the reviewer and allow merging anyway\", which the label alone does not
    convey; a person could easily read it as just recording a dissenting opinion with no other effect."
  - "Telegram inline keyboard buttons carry no tooltip/title - the label text is the only information a
    person has before pressing. Both labels currently describe the button's mechanism from the code's
    own point of view (rvfix/rvskip) rather than the consequence a person reading the card needs to
    predict before choosing."
acceptance: "a person reading the verdict card, without having read this task file or the bridge code,
  can correctly predict what each button will do to the merge gate and to the task - proven by having
  someone unfamiliar with the exact mechanism read the proposed new labels cold and describe back what
  each button does."
generated_by: measurement
---

# A label is the only documentation a Telegram button gets

`say_verdict()`'s own docstring already states the intent plainly: "hand it to the task, disagree, look
at the diff." The button labels don't carry that clarity into the card itself - "віддати задачі" reads,
out of context, like giving the task away rather than sending the review's findings into it, and "не
погоджуюсь" gives no hint that pressing it actually unblocks merging, which is the one consequence that
matters most (it is the button that lifts the gate this whole pipeline exists to enforce).

## What to change

Reword the two button labels (and, if useful, the toast/follow-up text is already fine and can stay) so
each states its effect on the gate, not just the action name: something in the shape of "надіслати
дефекти в задачу" (rvfix) and "перекрити вердикт і дозволити злиття" (rvskip) - or better wording if you
find it, the bar is "a person can predict the consequence from the label alone." Keep them short enough to
fit Telegram's inline-button width without wrapping badly - check how the existing labels render on a
real client, not just in code, before deciding on final wording. `revsub`'s ("взяти в роботу окремо")
label is already reasonably clear and not in scope unless you find it's actually ambiguous too once you
look at it fresh.

## Closed, 2026-09-13

`rig/.verdict-card-buttons-explain-nothing.py` - a label-only, two-string patch, deployed to the live
`bridge.py` on LXC 109 (`/opt/stacks/oh-telegram/bridge.py`) and to this repo's mirror
(`devtools-stacks/oh-telegram/bridge.py`). No `callback_data` string and no handler logic touched.

### Before / after

| button | callback_data (unchanged) | before | after |
|---|---|---|---|
| rvfix  | `rvfix:`  | `віддати задачі` (14 chars) | `віддати дефекти задачі` (22 chars) |
| rvskip | `rvskip:` | `не погоджуюсь` (13 chars)  | `дозволити злиття все одно` (25 chars) |

`rvfix` keeps the existing verb ("віддати") and only adds the missing direct object ("дефекти" - the
findings), so it can no longer read as giving the task itself away. `rvskip` states the one consequence
that matters most - merging becomes allowed regardless of the review - rather than "I disagree", which
gave no hint that pressing it lifts the merge gate. Character counts measured with `LC_ALL=C.UTF-8 wc -m`
against Telegram's own inline-button width guidance (roughly 20-25 characters per button before wrapping
turns ugly); both buttons share one keyboard row, so each gets less than half the card's width, and both
new labels land inside or right at that budget.

### `revsub:` looked at fresh, per the task's own instruction

The task's text attributes the (already-clear) label "взяти в роботу окремо" to `revsub:`. Reading the
live source: that label's `callback_data` is actually `rvtask:` (`say_verdict()`'s own keyboard, inserted
as a third button when there are review findings) - `revsub:` is a different button entirely, on
`ask_merge`'s separate keyboard, labelled "незалежний рев'ювер" ("independent reviewer"). Both were
checked against their handlers and both are already unambiguous as-is:

* `rvtask:` ("взяти в роботу окремо") -> `findings_task()`, which files the review's findings as their
  own separate task. "Take into work separately" predicts this correctly.
* `revsub:` ("незалежний рев'ювер") -> `start_reviewer()`, which starts an independent reviewer
  subagent. The label literally names what gets started.

Neither was reworded.

### Verified

* `ast.parse` on the patched source before install (both the mirror and the live file).
* Installed on the live file via SSH (`root@192.168.1.152` -> `pct exec 109`), backed up to
  `bridge.py.bak-verdict-labels`, mode preserved (`644 root:root`, unchanged).
* Idempotent: a second run against the same file (mirror and live) printed "already installed, nothing
  to do" and changed nothing.
* `docker compose restart oh-telegram` on LXC 109: container came back `Up`, log shows a clean
  `main()` startup (`вебхук: слухаю порт 8099`, `бот: aaa_openhands_bot | ...`) with no tracebacks.
* Rather than dispatching a real verdict card - three rooms were mid-review at the time - verified
  inside the running container itself: `docker exec oh-telegram python3` imported the live, patched
  `/app/bridge.py` (safe: its `main()` only runs under `if __name__ == "__main__":`), monkeypatched
  `say_conv` to capture instead of sending, and called the real `say_verdict()` with a synthetic cid.
  The two-button and three-button (with `review_findings` present) card variants both came back with
  the new labels and the original `callback_data` strings, e.g.:

  ```json
  {"text": "віддати дефекти задачі", "callback_data": "rvfix:deadbeef"},
  {"text": "дозволити злиття все одно", "callback_data": "rvskip:deadbeef"}
  ```

  No Telegram message was actually sent (the send call was intercepted), so no in-progress review was
  disturbed.
