#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Nothing counts the reviewers a task has already been given, so one dead room collected eight.

Measured 2026-09-22 on LXC 109 (devtools), from the bridge's own goal records in
`/opt/stacks/oh-telegram/data/run-snapshots`: eight `*.goal.json` files carry
`review_of: 964ba9db-...`, every one of them on the same branch
`task/components-jqueryformsty-jqfsm-01-crlf-drift-964ba9db`, started one every 15-60 minutes
(a1af378d, a03638ca, 7b5b02b0, 43c30b96 12:09, 3dde9c87 12:25, f8ebcb10 13:07, 0660fe50 14:18,
085a6229 15:18) and every one of them `error`. The task's own record stood at `review_rounds: 1`
the whole time: seven of the eight read nothing and said nothing.

Nothing anywhere counted them. The only existing guard, `reviewer_alive(parent)`, asks the canvas
which reviewer is *working right now* and deliberately excludes `paused` - so it answers None the
moment the previous reviewer dies, which is exactly the moment the next one is started. That is a
"do not run two at once" rule, and there was no "do not keep starting them" rule at all.

Patches /opt/stacks/oh-telegram/bridge.py (mounted read-only into the container, so the container is
restarted afterwards) and the repo copy; pass the path as argv[1].

Why the rule is placed in `start_reviewer` and nowhere else: it is the single door. All four paths
that can create a reviewer go through it - the overseer (`goal-watch.py`, `b.start_reviewer`, the
one that produced all eight), the panel's `.reviewer.json` drop picked up by `take_reviews()`, the
`revsub:` chat button and the merge button's review-missing fallback. One gate there covers them all,
covers `review-server`'s dispatch path without touching that file, and a fifth path added later
inherits it.

Three pieces:

1. `reviewers_of(parent, branch=None)` - every reviewer ever started for a task, counted from the
   goal records rather than from the canvas. The canvas link does not exist:
   `parent_conversation_id` is `None` on every reviewer **by construction**, because a conversation
   whose working directory differs from its parent's is refused a parent
   (`422 {"detail":"Parent conversation ... belongs to a different workspace"}`) and `start_reviewer`
   hands over the task's own directory deliberately, after a measured bug where an inheriting child
   reviewed `master` instead of the branch. `tags.reviewof` is the only link the canvas carries, and
   `review_of` in the record is the same fact without a listing call. A record also outlives the
   conversation's status, which is the whole point: the population being counted here is dead.

2. `review_refused(cid, projects, branch)` - the rule, as a string reason or "". Two clauses:
   nothing to read (`branch_is_empty` is True - the bridge's own `rev-list --count "$BASE"..<branch>`
   accounting, the same answer the overseer already prints as `гілка ще нічого не несе`), and too
   many that said nothing (`len(reviewers_of(...)) - review_rounds >= REVIEW_MAX_VOID`, default 3).
   `None` from `branch_is_empty` - we failed to count - does not refuse.

   Deliberately *not* a third clause "the task room ended in `error`". Measured at the moment of
   writing: all five task rooms on this rig were `error` or `paused`, and the one room whose branch
   actually carries work (964ba9db, 88 commits over base) is itself `error`. That rule would have
   stopped every review on this rig. For the same reason the count is of *void* starts rather than of
   starts: a task that genuinely goes three, four, five rounds of "changes -> fix -> read again"
   raises `review_rounds` on each of them and is never capped.

3. The two chat buttons stop claiming a reviewer was started when none was. The merge button's
   review-missing fallback said "Поставив незалежного рев'ювера" unconditionally, already a lie
   whenever `start_reviewer` returned None; with a refusal rule above it that stops being rare, and a
   person told a reviewer is reading waits for a verdict nobody is coming to give.

Verified against the live records before this ran: `review_refused` answers a refusal for 964ba9db
(8 starts - 1 verdict = 7 void, over the limit of 3) and "" for the same branch with no reviewer
history behind it, so this is a cap and not a stop.
"""
import ast
import io
import os
import sys

DEFAULT_PATH = "/opt/stacks/oh-telegram/bridge.py"
SUFFIX = ".bak-reviewer-respawn-cap"
MARKER = "def review_refused(cid, projects=None, branch=None):"

INSERT_BEFORE = "def start_reviewer(cid, projects, branch, title=None):"

RULES = '''
# How many reviewers may be sent to one task on one branch while not a single verdict comes back.
# Measured 2026-09-22: room `964ba9db` (jqfsm-01-crlf-drift) had collected eight, one every 15-60
# minutes, every one of them `error`, while the task's own `review_rounds` stood at 1 the whole time -
# seven of the eight read nothing and said nothing, and a ninth was on its way. Nothing counted them:
# `reviewer_alive()` answers "is one reading right now", which is False the moment the previous one
# dies, and that is exactly the moment the next one is started.
# The count is of starts that produced no verdict, never of starts: a task that really does go three,
# four, five rounds of "changes -> fix -> read again" raises `review_rounds` on each of them, so it is
# never capped by this.
REVIEW_MAX_VOID = int(os.environ.get("REVIEW_MAX_VOID", "3"))


def reviewers_of(parent, branch=None):
    """Every reviewer ever started for this task (on this branch, when one is named), as ids.

    Counted from the goal records, not from the canvas, for two measured reasons.

    The canvas link does not exist: `parent_conversation_id` is `None` on every reviewer **by
    construction**. A conversation whose working directory differs from its parent's is refused a
    parent (`422 {"detail":"Parent conversation ... belongs to a different workspace"}`), and
    `start_reviewer` below hands the reviewer the task's own directory deliberately, after a measured
    bug where an inheriting child reviewed `master` instead of the branch. `tags.reviewof` is the only
    link the canvas carries, and `review_of` in the record is that same fact without a listing call.

    And a record outlives the conversation. `reviewer_alive()` asks which reviewer is working *now*
    and deliberately excludes `paused`, so it is blind to the dead ones - which is the entire
    population this has to count.
    """
    out = []
    want = str(branch or "")
    try:
        names = os.listdir(SNAP_DIR)
    except Exception:                                            # noqa: BLE001
        return out
    for name in sorted(names):
        if not name.endswith(".goal.json"):
            continue
        rcid = name[: -len(".goal.json")]
        row = recall_goal(rcid) or {}
        if str(row.get("review_of") or "") != str(parent):
            continue
        # A reviewer of another branch of the same task judged another diff and does not count against
        # this one. A branch missing on either side is not a mismatch we can prove, so it still counts.
        got = str(row.get("branch") or "")
        if want and got and got != want:
            continue
        out.append(rcid)
    return out


def review_refused(cid, projects=None, branch=None):
    """Why another reviewer must not be started for this task - or "" when one may be.

    Two rules, and deliberately not a third.

    *Nothing to read.* `branch_is_empty` is the bridge's own count of what the branch holds over the
    base (`branch_load`, `rev-list --count "$BASE"..<branch>`) - the same answer the overseer already
    prints as `гілка ще нічого не несе` before it refuses to finish a task. A reader sent to an empty
    diff can only invent something. `None` there means we failed to count, which is not "empty" and
    does not refuse: unknown is never a reason to stop reviewing.

    *Too many that said nothing.* `len(reviewers_of(...)) - review_rounds`, per branch, against
    `REVIEW_MAX_VOID`.

    And not: "the task room ended in `error`". That was the tempting third rule and it is wrong.
    Measured on this rig the day this was written, all five task rooms were `error` or `paused`, and
    the one room whose branch actually carries work (964ba9db, 88 commits over base) is itself
    `error`. A room's last turn failing says nothing about whether the branch it left behind is worth
    reading, so that rule would have stopped every review on this rig - the one outcome worse than
    reviewing too often.
    """
    row = recall_goal(cid) or {}
    branch = branch or row.get("branch")
    apps = row_projects(row) if projects is None else [str(p) for p in (projects or [])]
    if not branch:
        return "гілки немає - читати нічого"
    if branch_is_empty(cid, apps, branch) is True:
        return "гілка `%s` нічого не несе - читати нічого" % branch
    started = reviewers_of(cid, branch)
    verdicts = int(row.get("review_rounds") or 0)
    void = len(started) - verdicts
    if void >= REVIEW_MAX_VOID:
        return ("на гілку `%s` уже ходило рев'юверів: %d, вердиктів звідти: %d - тобто %d без "
                "жодного слова, а межа %d" % (branch, len(started), verdicts, void, REVIEW_MAX_VOID))
    return ""

'''

GATE_ANCHOR = [
    "    row = recall_goal(cid) or {}",
    "    # A project's memory is written by the same agents that later believe it. The only thing holding it together is",
]
GATE_NEW = [
    "    # Before anything is created: is another reader wanted at all? This function is the one door -",
    "    # the overseer (`goal-watch.py`), the panel's `.reviewer.json`, the `revsub:` button and the merge",
    "    # button's review-missing fallback all arrive here - so the rule lives here instead of in four",
    "    # copies, and a fifth path added later inherits it.",
    "    stop = review_refused(cid, projects, branch)",
    "    if stop:",
    "        log(\"рев'ю:\", \"%s: нового рев'ювера не ставлю - %s\" % (str(cid)[:8], stop))",
    "        return None",
    "    row = recall_goal(cid) or {}",
    "    # A project's memory is written by the same agents that later believe it. The only thing holding it together is",
]

REVSUB_ANCHOR = [
    "        toast(\"Запускаю рев'ювера\")",
    "        rcid = start_reviewer(cid, projects, branch, title)",
    "        if not rcid:",
    "            say2(chat_id, thread, \"Рев'ювера не вдалось запустити - спробуй ще раз пізніше.\")",
    "            return",
]
REVSUB_NEW = [
    "        # Asked before starting rather than read off a None afterwards: a refusal has a reason, and",
    "        # \"не вдалось запустити - спробуй ще раз пізніше\" is the wrong thing to tell somebody about a",
    "        # branch that carries nothing or has already had three readers say nothing.",
    "        stop = review_refused(cid, projects, branch)",
    "        if stop:",
    "            toast(\"Не ставлю\", True)",
    "            say2(chat_id, thread, \"Рев'ювера не ставлю: %s.\" % stop)",
    "            return",
    "        toast(\"Запускаю рев'ювера\")",
    "        rcid = start_reviewer(cid, projects, branch, title)",
    "        if not rcid:",
    "            say2(chat_id, thread, \"Рев'ювера не вдалось запустити - спробуй ще раз пізніше.\")",
    "            return",
]

MERGE_ANCHOR = [
    "                if \"рев'ю\" in why:",
    "                    rcid = row.get(\"review_cid\")",
    "                    if not rcid:",
    "                        rcid = start_reviewer(cid, projects, branch, title)",
    "                        if rcid:",
    "                            row[\"review_cid\"] = str(rcid)",
    "                            save_goal(cid, row)",
    "                    say2(chat_id, thread,",
    "                         \"Не зливаю: %s.\\n\\nПоставив незалежного рев'ювера на `%s` - він читає дифф з \"",
    "                         \"нуля. Спитаю про злиття, коли буде вердикт.\" % (why, branch))",
]
MERGE_NEW = [
    "                if \"рев'ю\" in why:",
    "                    rcid = row.get(\"review_cid\")",
    "                    if not rcid:",
    "                        rcid = start_reviewer(cid, projects, branch, title)",
    "                        if rcid:",
    "                            row[\"review_cid\"] = str(rcid)",
    "                            save_goal(cid, row)",
    "                    # The claim used to be unconditional, and was already untrue whenever",
    "                    # `start_reviewer` returned None. With a refusal rule in front of it that stops",
    "                    # being rare, and a person told a reviewer is reading waits for a verdict that",
    "                    # nobody is coming to give.",
    "                    if rcid:",
    "                        say2(chat_id, thread,",
    "                             \"Не зливаю: %s.\\n\\nПоставив незалежного рев'ювера на `%s` - він читає дифф з \"",
    "                             \"нуля. Спитаю про злиття, коли буде вердикт.\" % (why, branch))",
    "                    else:",
    "                        say2(chat_id, thread,",
    "                             \"Не зливаю: %s.\\n\\nІ рев'ювера не ставлю: %s. Вердикту сам собою не буде - \"",
    "                             \"або дай гілці коміт, або перекрий вердикт кнопкою.\"",
    "                             % (why, review_refused(cid, projects, branch) or \"не створився\"))",
]


def splice(lines, anchor, replacement, what):
    """Replace the one occurrence of `anchor` (a list of whole lines) with `replacement`."""
    hits = [index for index in range(len(lines) - len(anchor) + 1)
            if lines[index:index + len(anchor)] == anchor]
    assert len(hits) == 1, "%s: anchor matches %d times" % (what, len(hits))
    at = hits[0]
    print("   %-22s at line %d: %d -> %d lines" % (what, at + 1, len(anchor), len(replacement)))
    return lines[:at] + list(replacement) + lines[at + len(anchor):]


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_PATH
    backup = path + SUFFIX
    text = io.open(path, encoding="utf-8").read()
    if MARKER in text:
        print("already installed:", path)
        return 0
    mode = os.stat(path).st_mode
    lines = text.split("\n")

    assert lines.count(INSERT_BEFORE) == 1, "start_reviewer def is not unique"

    lines = splice(lines, GATE_ANCHOR, GATE_NEW, "start_reviewer gate")
    lines = splice(lines, REVSUB_ANCHOR, REVSUB_NEW, "revsub button")
    lines = splice(lines, MERGE_ANCHOR, MERGE_NEW, "merge button honesty")

    at = lines.index(INSERT_BEFORE)
    fresh = "\n".join(lines[:at]) + RULES + "\n".join(lines[at:])
    print("   %-22s before line %d" % ("rules", at + 1))

    ast.parse(fresh)
    if not os.path.exists(backup):
        with io.open(backup, "w", encoding="utf-8") as handle:
            handle.write(text)
    tmp = path + ".new"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(fresh)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)
    os.chmod(path, mode & 0o7777)
    print("patched", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
