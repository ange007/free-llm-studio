"""Give a worker room a way to say what it finished, as data the pipeline reads.

`rig-canvas-28` measured the gap: five rooms, five outcomes ranging from "asked a question into a void"
to "430 tests green", and **one status string** (`finished`) between them. A room asked for this tool by
name — conversation `fcca452d…`, event-00823: *"мені потрібен доступ до інструменту, який може змінити
статус задачі"* — and was right that it did not exist.

## Which lever, and why

`rig-canvas-28` named two. The cheaper one is the native `hook_config` finish-gate, already shipped in
the installed canvas image (`openhands/automation/presets/finish_tool_hook.py`) and reachable with **no**
client-tool schema risk, through a file the bridge already mounts and re-reads per conversation
(`canvas_hooks()` → `HOOKS_PATH` → `body["hook_config"]`, bridge.py:1660). It was investigated and it is
genuinely nearly free.

It is **not** what was built here, and the reason is in the task file's own analysis: `finish`'s only
parameter is `message: str`, so the finish-gate buys *a guaranteed terminal action* and leaves the outcome
as prose. The acceptance asks for something narrower and harder — that the outcome be visible outside the
room "without anyone reading its prose", and that `767b2f21`'s empty `FinishAction` not look like
`a4f69e5c`'s 430-passing run. A gate that forces both of them to call `finish` makes them look *more*
alike, not less. So the finish-gate is the wrong tool for this particular gap, however cheap.

The client tool is what closes it, and the surface is smaller than it looks, because the two mechanisms it
needs already exist and are already proven:

* `submit_review_v1` is the same shape, end to end, for reviewers — an enum the pipeline reads, a summary
  for humans, and a documented refusal to accept the prose equivalent (bridge.py:9118, *"сказав висновок
  словами, без блоку - не зараховую"*). Worker rooms simply never got the equivalent.
* `TAG_FIELDS` / `tags_mirror` / `save_goal` already mirror a task's essentials into the conversation's
  own `tags`, which is exactly where `rig-canvas-28` says an outcome belongs — readable by
  `room-outcome-audit`, by the panel, and by a person, with no new storage.

So this adds a spec, a reader, two tag fields and one call site. The outcome lands in `tags` by the road
that `branch`, `merged` and `testgreen` already travel.

## The versioning constraint, applied from day one

From `memory/canvas-client-tool-versioning.md`: the canvas registers client tools **globally by name**,
so changing a registered tool's schema without renaming it makes `POST /conversations` answer
`422 Client tool '…' is already registered with a different parameters schema` — and the damage is that
**no new conversation can be created at all**, which once left two tasks green and unreviewed for a day
while the symptom read as a review problem.

Adding a brand-new name is safe; the trap is the *second* version. So this ships `OUTCOME_TOOL_NAMES` as
a tuple from the start, the way `ASK_TOOL_NAMES` already does, and the reader matches against the tuple —
so the day a `_v2` is needed, conversations created before it keep being read correctly instead of going
silent.

Idempotent, `ast.parse` before install, `.bak-task-outcome` beside the live file, `os.replace` after
`fsync`.
"""
import ast
import os
import pathlib
import shutil
import sys

LIVE = "/opt/stacks/studio-bridge/bridge.py"
SLUG = "task-outcome"

target = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else LIVE)
src = target.read_text(encoding="utf-8")
original = src

# ---------------------------------------------------------------- 1. the tool and its reader

ANCHOR_REVIEW = 'REVIEW_TOOL = "submit_review_v1"'

TOOL_SRC = '''# What a worker room concluded, as data rather than as prose. `submit_review_v1` below is the same idea
# for reviewers and has worked since it was written; a worker room had no equivalent, so "done" was
# reconstructed afterwards from a status string, a `- [ ]` grep and a file's mtime - three mechanisms the
# bridge's own comments already distrust.
OUTCOME_TOOL = "submit_task_outcome_v1"

# A tuple from day one. The canvas registers client tools globally **by name**, so a schema change needs a
# new name (`..._v2`) - and on the day that happens, conversations created before it must still be read,
# not silently dropped. `ASK_TOOL_NAMES` exists for exactly this reason; this one starts out right.
OUTCOME_TOOL_NAMES = (OUTCOME_TOOL,)

OUTCOME_TOOL_SPEC = {
    "name": OUTCOME_TOOL,
    "description": (
        "Record what you actually achieved on this task, and call it exactly once, at the end - "
        "including when you did not finish. Saying it in prose does not count: these fields are read by "
        "the pipeline, so they must not depend on the language you write in. Write `acceptance_quote` "
        "and `notes` in the language of the conversation; keep `state` to the listed values."),
    "parameters": {
        "type": "object",
        "properties": {
            "state": {
                "type": "string",
                "enum": ["done", "partial", "blocked", "wrong-task"],
                "description": (
                    "done - the task's `acceptance:` line is met and you can show the run that meets it; "
                    "partial - real work landed but acceptance is not met; "
                    "blocked - something outside the task stopped you (a permission, a missing tool, a "
                    "broken environment); "
                    "wrong-task - the task file is missing, or describes something other than what you "
                    "were sent to do."),
            },
            "acceptance_quote": {
                "type": "string",
                "description": (
                    "The run, command or measurement that meets the task's `acceptance:` line, quoted. "
                    "Empty when state is not `done` - an empty quote is a result too, and is better than "
                    "an invented one."),
            },
            "notes": {
                "type": "string",
                "description": "One or two sentences for the person reading the chat.",
            },
        },
        "required": ["state"],
    },
}

OUTCOME_STATES = ("done", "partial", "blocked", "wrong-task")


def outcome_tool_call(ev):
    """(state, acceptance_quote, notes) from a worker room's outcome call, or None.

    Matched against the whole tuple of names, never one string: see the comment on OUTCOME_TOOL_NAMES.
    The argument shape mirrors `review_tool_call` - the canvas sometimes puts the arguments on `action`
    and sometimes leaves them as a JSON string on `tool_call`.
    """
    if (ev.get("tool_name") or "") not in OUTCOME_TOOL_NAMES or ev.get("kind") != "ActionEvent":
        return None
    args = ev.get("action") or {}
    if not args.get("state"):
        try:
            args = json.loads((ev.get("tool_call") or {}).get("arguments") or "{}")
        except Exception:                                        # noqa: BLE001
            args = {}
    state = str(args.get("state") or "").strip().lower()
    if state not in OUTCOME_STATES:
        return None
    return state, str(args.get("acceptance_quote") or "")[:600], str(args.get("notes") or "")[:600]


def capture_outcome(cid):
    """Read a room's own outcome call and put it where the pipeline looks. True when one was found.

    Written into the goal row, which is what `save_goal` mirrors into the conversation's `tags` - so the
    outcome arrives beside `branch`, `merged` and `testgreen` rather than in a store of its own.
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
            if row.get("outcome") == state and row.get("outcome_note") == notes:
                return True                      # already recorded; do not rewrite the tags every poll
            row["outcome"] = state
            row["outcome_note"] = notes
            if quote:
                row["outcome_quote"] = quote
            save_goal(cid, row)                  # -> tags_mirror -> conversation tags
            log("підсумок:", "%s сказала: %s" % (str(cid)[:8], state))
            return True
    except Exception as e:                                       # noqa: BLE001
        log("підсумок:", "не прочитався: %s" % str(e)[:110])
    return False


'''

if "OUTCOME_TOOL =" not in src:
    if ANCHOR_REVIEW not in src:
        sys.exit("anchor missing: REVIEW_TOOL definition")
    src = src.replace(ANCHOR_REVIEW, TOOL_SRC + ANCHOR_REVIEW, 1)

# ---------------------------------------------------------------- 2. carry it in the tags

ANCHOR_TAGS = '    ("merged", "merged"),\n)'
NEW_TAGS = '''    ("merged", "merged"),
    # rig-canvas-28: the room's own word about its own task. `outcome` is the enum a machine reads;
    # `outcomenote` is the sentence a person reads.
    ("outcome", "outcome"),
    ("outcome_note", "outcomenote"),
)'''

if '("outcome", "outcome")' not in src:
    if ANCHOR_TAGS not in src:
        sys.exit("anchor missing: TAG_FIELDS merged row")
    src = src.replace(ANCHOR_TAGS, NEW_TAGS, 1)

# ---------------------------------------------------------------- 3. give worker rooms the tool

ANCHOR_TOOLS = '        body["client_tools"] = [ASK_TOOL_SPEC] + list(extra_tools or [])'
NEW_TOOLS = '''        body["client_tools"] = [ASK_TOOL_SPEC] + list(extra_tools or [])
        # A worker room gets the outcome tool; a reviewer does not, because `submit_review_v1` is already
        # its way of saying the same kind of thing about somebody else's diff.
        if tools_profile != "review":
            body["client_tools"] = body["client_tools"] + [OUTCOME_TOOL_SPEC]'''

if "OUTCOME_TOOL_SPEC]" not in src:
    if ANCHOR_TOOLS not in src:
        sys.exit("anchor missing: client_tools assignment")
    src = src.replace(ANCHOR_TOOLS, NEW_TOOLS, 1)

# ---------------------------------------------------------------- 4. read it when the turn ends

ANCHOR_FIN = '''                if status == "finished":
                    # A finished turn does not mean a finished task: while the plan has a `- [ ]`, the goal returns.
                    redrive = False'''
NEW_FIN = '''                if status == "finished":
                    # Before deciding anything about the turn: if the room said what it achieved, that is
                    # the one account of the work written by the room itself, and it is worth having
                    # whether or not the plan still has open items.
                    try:
                        capture_outcome(cid)
                    except Exception as e:                        # noqa: BLE001
                        log("підсумок:", str(e)[:120])
                    # A finished turn does not mean a finished task: while the plan has a `- [ ]`, the goal returns.
                    redrive = False'''

if "capture_outcome(cid)" not in src:
    if ANCHOR_FIN not in src:
        sys.exit("anchor missing: finished-turn branch")
    src = src.replace(ANCHOR_FIN, NEW_FIN, 1)

# ---------------------------------------------------------------- install

if src == original:
    print("bridge-task-outcome: already installed, nothing to do")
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

print("bridge-task-outcome: installed into %s (backup %s)" % (target, backup.name))
