#!/usr/bin/env python3
"""rig-bridge-37: give `capture_outcome` a caller, and give what it captures a reader.

## Part 1 - why there was no caller, measured rather than guessed

`rig/bridge-task-outcome.py` (rig-canvas-28) is a four-hunk patch. Hunks 1-3 are in the live file
and in the committed mirror; hunk 4 - the call site - is in neither, and never was: every revision
of `devtools-stacks/studio-bridge/bridge.py` since `ef488f0` greps to exactly **one** occurrence of
`capture_outcome(cid)`, the `def` line itself. `bridge.py.bak-task-outcome` exists beside the live
file, so the script did run. So of the task's three scenarios it is (a), never installed - and the
mechanism is in the script's own text:

    # hunk 1 inserts, among other things, the line `def capture_outcome(cid):`
    if "OUTCOME_TOOL =" not in src:
        src = src.replace(ANCHOR_REVIEW, TOOL_SRC + ANCHOR_REVIEW, 1)
    ...
    # hunk 4, several hundred lines later
    if "capture_outcome(cid)" not in src:          # <-- already true, because of hunk 1
        src = src.replace(ANCHOR_FIN, NEW_FIN, 1)

Hunk 4's idempotency guard is a substring of the text hunk 1 had just inserted. `def
capture_outcome(cid):` contains `capture_outcome(cid)`, so on the **first** run the guard reads as
"already installed" and the call site is skipped. The script then finds `src != original` (hunks
1-3 changed it), parses clean, installs, and prints success. A silent three-quarters install, with
no failure anywhere to notice. Not drift, and not a dead branch: a self-defeating guard.

This script therefore installs the missing call site - and does not repeat the mistake: every guard
below keys on a marker that only that hunk writes.

## Part 1b - and a caller is only half of it

The task's acceptance is not "the function runs"; it is that a room's claim reaches somewhere a
person watching the Telegram topic can see it. `capture_outcome` as written ends at
`save_goal` -> `tags_mirror` -> the conversation's tags, which on the Telegram side nobody reads:
`/status`, `/active` and the finished notice are built from `execution_status` and the
plan-checkbox/mtime proxies.  So the claim would have been recorded and still invisible.

Following `review-server`'s `record_outcome()` rather than inventing a second mechanism - read the
room's own event stream for the tool call, independent of any goal-record mirror, and put it where
that side's reader already looks - this adds the three readers the bridge side actually has:

* the topic itself, said once, when the claim is first captured (the panel's equivalent is the pill
  appearing on the card);
* `/status`, beside the status it infers - never instead of it, for `rig-panel-34`'s reason: the two
  disagree in exactly the interesting case, a `finished` room that reported `blocked`;
* the `/active` listing, from the `tags` the listing already carries, so it costs no extra call.

The five declarations `review-server`'s `outcome_tool_drift()` compares byte-for-byte -
`OUTCOME_TOOL`, `OUTCOME_TOOL_NAMES`, `OUTCOME_TOOL_SPEC`, `OUTCOME_STATES`, `outcome_tool_call` -
are deliberately **not touched** by any hunk here. Changing one would register one client-tool name
with two schemas and stop every new conversation on both dispatch paths with a 422
(memory/canvas-client-tool-versioning.md). `capture_outcome` is not in that set, so it is free to
change.

## Part 2 - the 256-vs-400 truncation, the same fault `rig-panel-34` fixed on the panel

`tags_mirror` wrote `str(val)[:400]`. Measured against the live canvas on 109, 2026-09-13, through
the bridge's own client shape (`.scratch/bridge37-tagmax-probe.py`):

    len    code   outcome   note len
    100    200    'done'    100
    255    200    'done'    255
    256    200    'done'    256
    257    422    ''        0        <- the whole map refused, not the one value
    400    422    ''        0

So the ceiling is 256 and the failure is total: a 257-character `outcome_note` does not lose the
note, it loses the entire PATCH. On this side that is worse than it was on the panel's, because
`tags_mirror` writes **every** `TAG_FIELDS` key in one map - so one over-long note also stops
`branch`, `merged` and `testgreen` from being mirrored, and the room reads back as one that said
nothing and did nothing. `outcome_note` is fed from `str(args.get("notes") or "")[:600]`, i.e. a
room writing the two sentences the tool asks it for clears 256 easily.

Fixed the way `review-server`'s `tag_fit()` does it and for the same reason: cut to 255 + an
ellipsis so the value fits, because the room's full sentence stays recoverable from its own event
log, and half a note beside a surviving `outcome` enum is worth more than neither. Applied to every
tag value rather than to the note alone - the same ceiling has always applied to all of them,
`branch` and `title` included; 400 was simply never reached by the short ones.

Both parts are one write: they are the same code path, and a separate patch for each could
re-diverge from the other.

Idempotent, `ast.parse` before install, `.bak-outcome-topic` beside the changed file, `os.replace`
after `fsync`. Run it twice and the second run says so and changes nothing.
"""
import ast
import os
import pathlib
import shutil
import sys

LIVE = "/opt/stacks/studio-bridge/bridge.py"
SLUG = "outcome-topic"

target = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else LIVE)
src = original = target.read_text(encoding="utf-8")

# ---------------------------------------------------------------- 1. a tag value the canvas accepts

ANCHOR_TAGFIT = "TAG_FIELDS = (\n"
NEW_TAGFIT = '''# The canvas refuses a tag value longer than this, and it refuses the **whole** PATCH when one is:
# measured on 109, 2026-09-13, through this file's own client shape -
#   256 -> 200, the value stored whole
#   257 -> 422 {"detail":[{"type":"value_error","loc":["body","tags"], ...}]}, and the map not written
# `tags_mirror` below sends every TAG_FIELDS key in one map, so a single over-long value does not
# lose itself - it loses `branch`, `merged`, `testgreen` and `outcome` with it, and the room then
# reads back as one that never reported and never worked. This was `str(val)[:400]` until
# rig-bridge-37: four hundred, against a ceiling of two hundred and fifty-six. The short fields
# (`branch`, `merged`) never reached it, which is why it sat here unnoticed; `outcome_note` carries
# up to 600 characters of a room's own sentences and reaches it easily.
TAG_VALUE_MAX = 256


def tag_fit(value):
    """A tag value the canvas will accept, marked when it had to be cut.

    Cut rather than dropped, the same trade `review-server`'s `tag_fit()` makes: the untruncated text
    is still in the room's own event log, and a shortened note beside a surviving enum is worth more
    than a 422 that throws the whole tag map away.
    """
    raw = str(value)
    return raw if len(raw) <= TAG_VALUE_MAX else raw[:TAG_VALUE_MAX - 1] + "…"


TAG_FIELDS = (
'''

if "TAG_VALUE_MAX" not in src:
    if ANCHOR_TAGFIT not in src:
        sys.exit("anchor missing: TAG_FIELDS opening")
    src = src.replace(ANCHOR_TAGFIT, NEW_TAGFIT, 1)

ANCHOR_TRIM = "        want[key] = str(val)[:400]"
NEW_TRIM = "        want[key] = tag_fit(val)"

if ANCHOR_TRIM in src:
    src = src.replace(ANCHOR_TRIM, NEW_TRIM, 1)
elif NEW_TRIM not in src:
    sys.exit("anchor missing: the tags_mirror value trim")

# ---------------------------------------------------------------- 2. capture_outcome, with a voice

# Replaced whole rather than patched in place: the announcement has to happen exactly where the row
# is found to have changed, which is inside the loop. The five declarations `outcome_tool_drift()`
# compares with review-server's copy sit above this and are not touched.

HEAD = "def capture_outcome(cid):"
TAIL = '\nREVIEW_TOOL = "submit_review_v1"'

NEW_CAPTURE = '''# What a person sees in the topic for each state. The mark carries the distinction the task was
# written to make: `done` and `blocked` are both `finished` to `execution_status`, and both used to
# arrive in the topic looking identical.
OUTCOME_MARKS = {"done": "✅", "partial": "🟡", "blocked": "⛔", "wrong-task": "❓"}


def say_outcome(chat_id, thread, state, quote, notes):
    """Put a room's claim in the topic a person is actually watching.

    Said once per claim - the caller gates on the goal row, which survives a restart - and said as a
    claim, not as a verdict: `rig-panel-34`'s principle worth not breaking is that the room reports,
    the rig records, and a person decides. Nothing here closes a task or moves a file.
    """
    if not chat_id:
        return
    text = "%s Кімната підбила підсумок: **%s**" % (OUTCOME_MARKS.get(state, "ℹ️"), state)
    if notes:
        text += NL + str(notes)[:700]
    if quote:
        text += NL + NL + "підстава: %s" % str(quote)[:700]
    text += (NL + NL + "Це заявка кімнати, а не рішення: задачу закриває людина після перевірки.")
    try:
        say2(chat_id, thread, text)
    except Exception as e:                                       # noqa: BLE001
        log("підсумок:", "у топік не сказався: %s" % str(e)[:110])


def capture_outcome(cid, chat_id=None, thread=None):
    """Read a room's own outcome call, record it, and say it once where it can be seen.

    Written into the goal row, which is what `save_goal` mirrors into the conversation's `tags` - so
    the outcome arrives beside `branch`, `merged` and `testgreen` rather than in a store of its own.
    Same shape as `review-server`'s `record_outcome()`: the room's **own event stream** is the
    source, not any goal-record mirror, so a room whose row was lost still reports correctly.

    `chat_id`/`thread` are optional so that a caller with no binding in hand (a sweep, a test) still
    records; with them, the claim also reaches the topic. Returns the (state, quote, notes) that was
    found, or None.

    rig-bridge-37: this function had no caller at all from the day it was written until the day this
    docstring was. See the module docstring of `rig/bridge-outcome-reaches-the-topic.py` for the
    guard collision that dropped it.
    """
    try:
        evs = oh_get("/conversations/%s/events/search" % events_target(cid), limit=40,
                     sort_order="TIMESTAMP_DESC") or {}
        items = evs.get("items") if isinstance(evs, dict) else evs
        for ev in (items or []):
            got = outcome_tool_call(ev)
            if not got:
                continue
            state, quote, notes = got
            row = recall_goal(cid) or {}
            # The said-marker lives in the row rather than in memory so that a restart does not
            # repeat the notice, and is not in TAG_FIELDS so it never reaches the conversation tags.
            said = row.get("outcome_said") or ""
            fresh = "%s|%s" % (state, str(notes)[:80])
            if row.get("outcome") == state and row.get("outcome_note") == notes and said == fresh:
                return got               # already recorded and already told; do not rewrite tags every poll
            row["outcome"] = state
            row["outcome_note"] = notes
            if quote:
                row["outcome_quote"] = quote
            tell = said != fresh
            row["outcome_said"] = fresh
            save_goal(cid, row)          # -> tags_mirror -> conversation tags
            log("підсумок:", "%s сказала: %s" % (str(cid)[:8], state))
            if tell:
                say_outcome(chat_id, thread, state, quote, notes)
            return got
    except Exception as e:                                       # noqa: BLE001
        log("підсумок:", "не прочитався: %s" % str(e)[:110])
    return None

'''

if "def say_outcome(" not in src:
    if HEAD not in src or TAIL not in src:
        sys.exit("anchor missing: capture_outcome / REVIEW_TOOL boundary")
    start = src.index(HEAD)
    end = src.index(TAIL, start)
    src = src[:start] + NEW_CAPTURE + src[end:]

# ---------------------------------------------------------------- 3. the caller that was never installed

ANCHOR_FIN = '''                if status == "finished":
                    # A finished turn does not mean a finished task: while the plan has a `- [ ]`, the goal returns.
                    redrive = False'''
NEW_FIN = '''                if status == "finished":
                    # rig-bridge-37: the call site `rig/bridge-task-outcome.py` section 4 meant to
                    # install and never did - its guard was a substring of what its own section 1
                    # had just inserted, so it skipped itself silently on the first run and the
                    # function sat here with zero callers. Before deciding anything about the turn:
                    # if the room said what it achieved, that is the one account of the work written
                    # by the room itself, and it is worth having whether or not the plan still has
                    # open items. `chat_id`/`thread` are passed so the claim reaches the topic and
                    # not only the tags, which nothing on this side reads.
                    try:
                        capture_outcome(cid, chat_id, thread)
                    except Exception as e:                        # noqa: BLE001
                        log("підсумок:", str(e)[:120])
                    # A finished turn does not mean a finished task: while the plan has a `- [ ]`, the goal returns.
                    redrive = False'''

if "capture_outcome(cid, chat_id, thread)" not in src:
    if ANCHOR_FIN not in src:
        sys.exit("anchor missing: finished-turn branch")
    src = src.replace(ANCHOR_FIN, NEW_FIN, 1)

# ---------------------------------------------------------------- 4. /status shows the claim

ANCHOR_STATUS = '''        lines.append("статус: %s | пісочниця: %s" % (
            d.get("agent_status") or d.get("execution_status") or "?",
            d.get("sandbox_status") or "?"))'''
NEW_STATUS = '''        lines.append("статус: %s | пісочниця: %s" % (
            d.get("agent_status") or d.get("execution_status") or "?",
            d.get("sandbox_status") or "?"))
        # rig-bridge-37: beside the status above, never instead of it. The line above is what the
        # canvas infers; this one is what the room itself claimed through `submit_task_outcome_v1`,
        # and the two disagree in exactly the case worth seeing - a `finished` room that reported
        # `blocked`. Absent when no room ever called the tool, which is the distinction this exists
        # to make visible: silence now reads as silence rather than as success.
        claim = recall_goal(cid) or {}
        if claim.get("outcome"):
            lines.append("підсумок кімнати: **%s**%s" % (
                claim["outcome"],
                (" — " + str(claim.get("outcome_note"))[:200]) if claim.get("outcome_note") else ""))
            if claim.get("outcome_quote"):
                lines.append("підстава: %s" % str(claim["outcome_quote"])[:200])'''

if "підсумок кімнати:" not in src:
    if ANCHOR_STATUS not in src:
        sys.exit("anchor missing: the /status status line")
    src = src.replace(ANCHOR_STATUS, NEW_STATUS, 1)

# ---------------------------------------------------------------- 5. /active shows it too

# Free: the listing already carries `tags`, so this costs no request. `tags` is where `tags_mirror`
# puts the row, so this reads the same claim by the other road - and works for a room whose goal
# file is gone.

ANCHOR_ACTIVE = '''            for c in all_conversations(12):
                rows.append("/active %s   %-9s %s" % (
                    (c.get("id") or "")[:8], c.get("execution_status") or "?",
                    clean_title(c)[:38]))'''
NEW_ACTIVE = '''            for c in all_conversations(12):
                # rig-bridge-37: what the room said about itself, from the tags the listing already
                # carries. `execution_status` cannot tell "did the work" from "produced a closing
                # sentence"; this can, when the room bothered to say.
                claimed = str((c.get("tags") or {}).get("outcome") or "")
                rows.append("/active %s   %-9s %s%s" % (
                    (c.get("id") or "")[:8], c.get("execution_status") or "?",
                    clean_title(c)[:38],
                    ("   %s каже: %s" % (OUTCOME_MARKS.get(claimed, ""), claimed)) if claimed else ""))'''

if "claimed = str((c.get(" not in src:
    if ANCHOR_ACTIVE not in src:
        sys.exit("anchor missing: the /active listing rows")
    src = src.replace(ANCHOR_ACTIVE, NEW_ACTIVE, 1)

# ---------------------------------------------------------------- install

if src == original:
    print("bridge-outcome-reaches-the-topic: already installed, nothing to do")
    sys.exit(0)

ast.parse(src)

backup = target.with_name(target.name + ".bak-" + SLUG)
if not backup.exists():
    shutil.copy2(target, backup)

tmp = target.with_name(target.name + ".tmp-" + SLUG)
with open(tmp, "w", encoding="utf-8") as fh:
    fh.write(src)
    fh.flush()
    os.fsync(fh.fileno())
shutil.copystat(target, tmp)
os.replace(tmp, target)

print("bridge-outcome-reaches-the-topic: installed into %s (backup %s)" % (target, backup.name))
