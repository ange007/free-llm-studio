"""`rigcore.panel.taskrows` - the rows the review list and the task page are built from: one row per room (`item_of`), the rooms of a
task folded into attempts, the recommended attempt, the diff of a file and the owner's draft comments.

Moved out of `devtools-stacks/host-scripts/review-server` by `rig/rigcore-move` (review-server slim 1). Git is asked through review-server's
own `git`/`git_in` (reached lazily through `_legacy_panel`), never through the canvas API."""

from concurrent.futures import ThreadPoolExecutor
import os
import re
import urllib.error
import urllib.parse
import urllib.request

import rigcore.common.filestore as _fs
import rigcore.common.places as _places
import rigcore.panel.roomadmission as _roomadmission
import rigcore.panel.dash_rooms as _dash_rooms
import rigcore.panel.stores as _stores
import rigcore.panel.taskrelations as _taskrelations
from rigcore import _legacy_panel


def item_of(cid, row, created, updated):
    """One card, with its chip decided from three signals instead of from the commit count alone.

    Measured 2026-09-09: room `bf532be6` read `merged` on this page with 85 uncommitted files in its
    worktree and `execution_status: running` in the canvas, because the chip was `ahead == 0` and
    nothing else. Across two specified tasks the agents produced no commits at all, so `ahead == 0` is
    exactly what a room that is *working* reports.

    `merged` is therefore claimed only when the base actually contains the branch tip
    (`git merge-base --is-ancestor`) **and** the tree is clean. Since rig-canvas-19 that tree is the
    room's own worktree whenever it has a readable one; when it has not, the shared checkout's count
    stands in **for the chip only**, which keeps `merged` conservative - while anything in the
    checkout is uncommitted, no branch in it reads as landed. That is the direction to be wrong in.
    """
    projects = _legacy_panel.as_list(row.get("projects"))
    branch = row.get("branch") or ""
    # The directory this room actually edits: from the record when it carries one, and from the
    # canvas otherwise - the bridge's `*.goal.json` records predate worktrees and never do.
    workdir = str(row.get("workdir") or "") or _legacy_panel.room_workdirs().get(cid, "")
    state = _legacy_panel.branch_state(projects[0] if projects else "", branch, workdir)
    # For deciding the chip, never for display: when a room's own tree cannot be read, the shared
    # checkout's count is the conservative stand-in, because `merged` is the one word a room with
    # pending work must not get. The displayed `dirty` stays None - see branch_state.
    dirty_now = state["dirty"] if state["dirty"] is not None else state["shared_dirty"]
    running = str(row.get("execution_status") or "").lower() in _roomadmission.ACTIVE_ROOM
    if running:
        mark = "working"                                               # the agent is still in there
    elif not branch:
        # Nothing to ask git about. Uncommitted work in the tree is the only thing that makes this
        # a room worth opening; without it there is nothing on the other side of the click.
        mark = "working" if dirty_now else "gone"
    elif not state["exists"]:
        mark = "gone"
    elif state["ahead"] > 0:
        mark = "live"                                                  # commits to review
    elif row.get("merged") and not dirty_now:
        # rig-canvas-2026-09-29 (operator addendum, item 3d): `merged_into_base` alone is not enough -
        # a branch that never diverged from its base (`ahead == 0`, the room produced no commits at
        # all) is trivially "an ancestor of its base" too, the same answer a real, landed merge gives.
        # Measured live: 6bd9c23a (pie-js-14), f54fe6b0 (pf-03), 8f4423be (kontrl-ts-16e), c0c54265
        # (kontrl-e2e-61) and 6e1e5425 (pie-js-20) all read `state=merged` this way with zero commits
        # ahead and no task file in `done/` - the rooms produced nothing, and "merged" said they had
        # landed work. `row["merged"]` is bridge.py's own record (`git_finish_branch()`'s own flag,
        # never inferred) - the same field `record_outcome()`/`room_gate()` already trust elsewhere in
        # this file for the identical claim.
        mark = "merged"
    else:
        mark = "working"
    return {
        "cid": cid,
        "kind": _legacy_panel.kind_of(row),
        "title": _legacy_panel.title_of(row, cid, projects[0] if projects else ""),
        "summary": _legacy_panel.summary_of(row),
        "branch": branch,
        "base": state["base"],
        "projects": projects,
        "created": int(created),
        "updated": int(updated),
        # when the attempt began: the goal record's own `created` (the file's ctime and mtime move with every write) - which attempt
        # replaced which is read from it (`pick_recommended_attempt`); 0 when the record does not say
        "started": started_of(row),
        "state": mark,
        "execution_status": str(row.get("execution_status") or ""),
        "merged_into_base": state["merged_into_base"],
        "ahead": state["ahead"],
        "behind": state["behind"],
        "files": state["files"],
        "added": state["added"],
        "removed": state["removed"],
        "dirty": state["dirty"],
        "dirty_partial": state["dirty_partial"],
        # rig-canvas-19: whether that number is this room's own, and when it is not, why not.
        "isolated": state["isolated"],
        "tree_why": state["tree_why"],
        "shared_dirty": state["shared_dirty"],
        "workdir": workdir,
        "top": state["top"],
        "left": row.get("last_left"),
        "review_of": row.get("review_of") or "",
        "review_ok": row.get("review_ok") or "",
        "verdict": row.get("review_note") or "",
        # The recorded test run (True green / False red / None never measured), read by
        # `pick_recommended_attempt()` - a red attempt must never be recommended over a green one.
        "test_green": row.get("test_green") if isinstance(row.get("test_green"), bool) else None,
        # rig-panel-2026-09-27-each-task-says-who-acts-next: the fields `taskStatus()` (panel.js)
        # classifies a task from, straight off the goal record - the review-to-fix loop's own
        # bookkeeping (`auto_fix_rounds`, `review_verdict`, `review_cid`) never reached this payload
        # before, so the review list could not tell "the loop already sent this back" from "a changes
        # verdict nobody has acted on". `tasks()` below overlays the live (tags-mirrored) values from
        # `dash_row` where one exists - this is the goal record's own, the fallback for a room the
        # canvas no longer holds.
        "auto_fix_rounds": int(row.get("auto_fix_rounds") or 0),
        "review_rounds": int(row.get("review_rounds") or 0),
        "review_cid": row.get("review_cid") or "",
        "review_verdict": row.get("review_verdict") or "",
        # rig-panel-2026-09-27-a-handover-heir-shows-as-two-items: the goal record's own `inherit_of`
        # (bridge.py's `maybe_auto_handover`, mirrored to the canvas as the `inheritof` tag - carried
        # here as the same key by `canvas_rows()` below) - the one fact that says this room is a
        # hand-over's heir, read here so `tasks()`'s own grouping can fold the predecessor into it
        # however their two `updated` timestamps compare.
        "inherit_of": str(row.get("inherit_of") or ""),
        "children": [],
    }


def overlay_fix_loop_fields(card, dash_row):
    """The review-to-fix loop's own fields, fresher from the live canvas (`dash_row`, mirrored off
    conversation tags) when it has them, the goal record's own otherwise - the same fallback
    `refresh_live_status` already uses for `execution_status`. Also carries `fail_code`, which
    `item_of()` never computes at all (that costs an events read, done only for a room already
    broken - `room_fail()`, /dash's own)."""
    dash_row = dash_row or {}
    card["auto_fix_rounds"] = int(dash_row.get("auto_fix_rounds") or card.get("auto_fix_rounds") or 0)
    card["review_rounds"] = int(dash_row.get("review_rounds") or card.get("review_rounds") or 0)
    card["review_cid"] = dash_row.get("review_cid") or card.get("review_cid") or ""
    card["review_verdict"] = dash_row.get("review_verdict") or card.get("review_verdict") or ""
    card["fail_code"] = dash_row.get("fail_code") or ""


def fold_continuation(parent, item):
    """"item", "parent", or "" - which of two same-(project, branch) rows a hand-over's own rule
    keeps as the card, in `tasks()`'s primary fold below.

    rig-panel-2026-09-27-a-handover-heir-shows-as-two-items: a hand-over's heir must be the card
    whichever of the two `tasks()`'s loop met first - measured on pie-js-18's ea78bf37 (paused) and
    its heir 61d5eee1: writing `handed_over` back onto the predecessor's own goal record touches
    that file's mtime, so the predecessor can read *newer* than the heir it handed off to, and the
    plain "most recent wins" rule the caller falls back to put the paused predecessor in charge with
    the heir folded under it - backwards, whatever either room's own state is. "" means neither row
    names the other as its hand-over - the caller decides some other way (a review round, a plain
    re-drive).
    """
    if item.get("inherit_of") and item["inherit_of"] == parent.get("cid"):
        return "item"
    if parent.get("inherit_of") and parent["inherit_of"] == item.get("cid"):
        return "parent"
    return ""


# rig-panel-2026-09-28-a-note-sent-to-a-superseded-attempt-says-ok-and-goes-nowhere: a continuation
# on the SAME branch (`continue_task_branch()`, the panel's own re-dispatch - never bridge.py's
# `inherit_of` hand-over, which `fold_continuation()` above already recognises) shares its
# (project, branch) fold key with the attempt it continues, and nothing told the primary fold which
# of the two to keep as the card - it fell back to file mtime order, which a dead room's own
# untouched `.goal.json` can still win by accident. Measured 2026-09-28: `/api/tasks` named
# dd27b3bd (conversation deleted 2026-09-27) over 40b95573, the room that had actually continued
# vicus-web-50's branch that same day (actions.log: "room branch continues prior attempt", 40b95573,
# "continuing vicus-web-50's own branch (previous attempt dd27b3bd)").
def _reidentify_to_latest_attempt(card, latest=None):
    """Mutates `card` in place: if `latest_attempt()` - one rule, shared with the container's own
    gate/regate/automerge, for "which attempt of this task is current" - names a *different* room
    still holding this same branch, the card's own identity fields are swapped to that room's, so
    the list can never point an action at a cid a fresh dispatch would treat as superseded. Only the
    identity fields change (`cid`, `workdir`, `execution_status`, `state`, `left`, `top`); the
    diff/branch stats already computed are the branch's own and apply equally to either room holding
    it.

    rig-panel-2026-09-29-the-tasks-page-names-an-older-attempt-as-the-latest: this used to call
    `existing_task_branch()` - `pick_recommended_attempt()`'s own mergeable-then-reviewed-then-
    healthy-tree-then-newest rule, a legitimate answer to "which attempt should new work continue",
    not to "which attempt is current" (measured wrong on foundation-i18n-15: it named the older
    `15b65f2a` over `dff94626`, both read by file mtime, which any write to either record moves).
    """
    task = card.get("task")
    branch = card.get("branch")
    if not task or not branch:
        return
    try:
        recommended_cid = latest.get(task, "") if latest is not None else _legacy_panel.latest_attempt(task)
    except Exception:                                              # noqa: BLE001
        return
    if not recommended_cid:
        return
    if card["cid"].startswith(recommended_cid) or recommended_cid.startswith(card["cid"][:8]):
        return                                                      # already the latest attempt
    rows = _legacy_panel.raw_rows()
    hit = [args for args in rows if args[0].startswith(recommended_cid)]
    if not hit:
        return
    replacement = item_of(*hit[0])
    if replacement.get("branch") != branch:
        return                                                      # a different branch is fold_task_attempts's job
    for field in ("cid", "workdir", "execution_status", "state", "left", "top"):
        if field in replacement:
            card[field] = replacement[field]


def tasks():
    """One card per piece of work, with its review rooms folded into it.

    The list used to be one row per record, and the records duplicate by design: a task has a review room,
    a re-review makes another, and each one carries the same branch. Measured on 2026-09-07: fourteen rows
    covering five branches, four of them for one branch. So rows are grouped by (project, branch) - the
    thing being reviewed - and the reviews of a branch hang under the work itself.
    """
    # Each record's git questions are independent, and each one waits on NFS rather than on a CPU, so they
    # are asked at the same time. Measured 2026-09-07: fourteen records took 94 s in sequence.
    rows = _legacy_panel.raw_rows()
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(rows)))) as pool:
        items = list(pool.map(lambda args: item_of(*args), rows)) if rows else []
    by_key, loose = {}, []
    for item in sorted(items, key=lambda row: row["updated"], reverse=True):
        key = ((item["projects"] or [""])[0], item["branch"])
        if not item["branch"]:
            loose.append(item)
            continue
        parent = by_key.get(key)
        if parent is None:
            by_key[key] = item
            continue
        decision = fold_continuation(parent, item)
        if decision == "item":
            item["children"] = parent["children"] + [parent]
            parent["children"] = []
            by_key[key] = item
        elif decision == "parent":
            parent["children"].append(item)
        # The work itself is the card; a review room of the same branch becomes a child of it. When two
        # records are both tasks (a re-drive), the newer one stays the card.
        elif parent["kind"] == "review" and item["kind"] == "task":
            item["children"] = parent["children"] + [parent]
            parent["children"] = []
            by_key[key] = item
        else:
            parent["children"].append(item)
    cards = list(by_key.values()) + loose
    # rig-panel-2026-09-27: the /dash fleet view's own taxonomy (merge_why, verdict_why), read here by
    # cid so this list can say the same "why it waits" about the same room instead of a second guess.
    try:
        dash_by_cid = {row["cid"]: row for row in (_dash_rooms.dash_rooms().get("rows") or [])}
    except Exception:                                                  # noqa: BLE001
        dash_by_cid = {}
    # rig-panel-confirm: the goal record's own `execution_status` (what `item_of()` classified
    # `state` from) can lag or be entirely absent - a fresh or unadopted room bridge.py has not
    # mirrored yet, measured on a scratch probe with no project at all. `dash_rooms()` reads the
    # live canvas directly, so it is the fresher of the two whenever they disagree, and this has to
    # run *before* `reason_of()` below - reason_of() itself branches on `state`, and a stale "gone"
    # here read back as "гілки немає" for a room that was actually waiting on a decision.
    def refresh_live_status(item, dash_row):
        live = (dash_row or {}).get("status") or ""
        if live and live != item.get("execution_status"):
            item["execution_status"] = live
            if live in _roomadmission.ACTIVE_ROOM:
                item["state"] = "working"

    try:                                                           # once for the whole list: `latest_attempt` per card walked every goal record per card
        latest_by_task = _legacy_panel._rigcore_records.open_attempt_of_each_task(snap_dir=_legacy_panel.SNAP_DIR) if _legacy_panel._rigcore_records is not None else None
    except Exception:                                              # noqa: BLE001 - an older rigcore: the per-card answer
        latest_by_task = None
    for card in cards:
        card["children"].sort(key=lambda row: row["updated"], reverse=True)
        card["reviews"] = len([1 for row in card["children"] if row["kind"] == "review"])
        verdicts = [row for row in card["children"] if row.get("verdict")]
        if not card.get("verdict") and verdicts:
            card["verdict"] = verdicts[0]["verdict"]
        project = (card["projects"] or [""])[0]
        _taskrelations.attach_task_relations(card, project)
        _reidentify_to_latest_attempt(card, latest_by_task)
        dash_row = dash_by_cid.get(card["cid"]) or {}
        refresh_live_status(card, dash_row)
        card["active"] = _places.epoch(dash_row.get("updated")) or 0.0     # the canvas's last activity of the room (`replaced_by_newer`)
        card["reason"] = _legacy_panel.reason_of(card, dash_row)
        card["large_deletion"] = bool(card.get("removed") and
                                      card["removed"] > max(200, (card.get("added") or 0) * 3))
        # what a room in `waiting_for_confirmation` is stuck on, read off the same /dash row
        # `reason` above already reads by cid - the review list and the fleet view agree on the
        # same room the same way `merge_why`/`verdict_why` already made them agree on the rest.
        card["pending_action"] = dash_row.get("pending_action") or ""
        card["pending_risk"] = dash_row.get("pending_risk") or ""
        # rig-panel-2026-09-27: the same two facts `pick_recommended_attempt()` ranks attempts by,
        # read once here rather than a second time inside that pass.
        card["merge_ok"] = bool(dash_row.get("merge_ok"))
        card["merge_code"] = dash_row.get("merge_code") or ""         # what the gate's sentence is about: `taskStatus()` reads this, not the words
        card["reviewed"] = bool(dash_row.get("reviewed"))
        overlay_fix_loop_fields(card, dash_row)
        card["merge_after"] = _taskrelations.unmerged_prereq(project, card.get("parent_task") or card.get("depends_on") or "")
        for child in card["children"]:
            _taskrelations.attach_task_relations(child, project)
            child_dash = dash_by_cid.get(child["cid"]) or {}
            refresh_live_status(child, child_dash)
            child["reason"] = _legacy_panel.reason_of(child, child_dash)
            child["pending_action"] = child_dash.get("pending_action") or ""
            child["pending_risk"] = child_dash.get("pending_risk") or ""
            overlay_fix_loop_fields(child, child_dash)
        # rig-panel-2026-09-27: a hand-over chain (bridge.py's own `inherit_of`, or - since the
        # owner's 2026-09-27 "one branch per task" rule - a plain re-dispatch continuing the same
        # branch) folds its predecessor rooms into `children` already (same (project, branch) key,
        # both `kind == "task"`). What was missing is saying so: a "рев'ю" child is an ordinary
        # review round, a "task" child is the *same attempt*, continued - a small timeline, not a
        # second card. Measured: pie-js-18, ea78bf37 (child) -> 61d5eee1 (this card, tag inheritof).
        continuations = sorted([c for c in card["children"] if c["kind"] == "task"],
                              key=lambda row: row["created"])
        if continuations:
            card["chain"] = [{"cid8": c["cid"][:8], "created": c["created"]} for c in continuations] + \
                            [{"cid8": card["cid"][:8], "created": card["created"]}]
            # rig-panel-2026-09-27-a-handover-heir-shows-as-two-items: the chain line above (drawn by
            # panel.js's `cardHtml()`, `!isChild && !isSub` only) is the whole of how a continuation
            # is shown - measured on pie-js-18: leaving ea78bf37 in `card["children"]` too drew it a
            # second time as a full nested card (`cardHtml(child, true, false)`), the exact "shows as
            # two items" the owner reported, "потребує тебе" counting both. A review round is a
            # distinct piece of work and stays; a continuation's own room does not - its part of the
            # timeline is the badge above, not a second row.
            card["children"] = [c for c in card["children"] if c["kind"] != "task"]
    fold_task_attempts(cards)
    cards.sort(key=lambda row: row["updated"], reverse=True)
    return cards


# rig-panel-2026-09-27: "In review I see 2 items per task... not clear what to merge in which
# order" (owner, 2026-09-27). Measured: pie-js-15 dispatched twice 24h apart because the first
# room never merged and the task stayed open - room 902c23b8 (branch task/...-902c23b8, one
# commit, "чекає на рев'ю") and room 0c6429f5 (branch task/...-0c6429f5, two commits, "рев'ю
# просило правки", its own worktree broken - `.git` a directory). Two top-level cards, same task,
# different branches: `groupByProject()` (panel.js) already folded them into "siblings" that still
# rendered as two full cards with no order between them. Folded here instead, into one card's own
# `attempts` list, before the client ever sees more than one row per task.
#
# The owner's 2026-09-27 "one branch per task" decision makes a *second* branch for one task a
# thing that should no longer happen going forward (`existing_task_branch()`, used by
# `dispatch_task()`, continues the one that already exists) - so this fold is now explicitly for
# **legacy** duplicates like pie-js-15's, not the normal shape of a re-dispatch. It stays: today's
# fleet still holds them, and neither is merged or deleted by this - only shown as one item.
def tree_health(card):
    """"broken" - a worktree git cannot read at all (rig-canvas-19's three failure modes: missing,
    notree, unreadable). "healthy" - this attempt's own tree, read clean. "" - unmeasured (shared
    checkout, or no tree at all): neither claimed, so the recommendation rule below never prefers
    or penalises it for a fact nobody measured."""
    why = card.get("tree_why")
    if why in ("notree", "unreadable", "missing"):
        return "broken"
    if not why and card.get("isolated"):
        return "healthy"
    return ""


def started_of(row):
    """When an attempt began, as an epoch: its goal record's `created` (an ISO stamp, or a number), 0 when the record does not say."""
    value = (row or {}).get("created")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return (_places.epoch(value) or 0.0) if value else 0.0


def replaced_by_newer(card, group):
    """True when a newer attempt of the task replaced `card`: one that is not dead BEGAN (`started`) after `card` last worked (`active`, the
    canvas's last activity; its own start when the canvas no longer has it), and `card` holds nothing a merge could use: no open merge gate
    (`merge_ok`) and no green run of its own. The rig opens a newer attempt when the older one ended badly (a `done` over a red run, a hand-over,
    the ladder's next rung - `worktrees.redispatch_base`); an older room that worked again after it (a fix round) was not replaced. Ranking a
    replaced one by its review again named a room nobody continues: 2026-10-26, efi-a11y-...-s2's b2ed8f46 (approved, red, last active
    10-25 02:48) stayed recommended over 859ef521, cut from its head at 10-25 19:08, and 859ef521's heir 8a21936a; the fix sweep skipped
    their rounds for 10 h while the owner's card named 859ef521. An attempt whose times are unknown (0) is never replaced and never replaces."""
    last = float(card.get("active") or 0) or float(card.get("started") or 0)
    if not last or card.get("merge_ok") or card.get("test_green") is True:
        return False
    return any(other is not card and float(other.get("started") or 0) > last and not _dead_attempt(other) for other in group)


def _dead_attempt(card):
    """An `error`/`stuck` attempt with no review of its own: out of the recommendation first of all."""
    return card.get("execution_status") in ("error", "stuck") and not card.get("review_verdict")


def pick_recommended_attempt(group):
    """THE task's current attempt - the one the card names, the fix sweep starts rounds for and the decide door acts on (`/api/tasks`
    carries it to the bridge, `dash_tables` to the inbox). An attempt a newer one replaced (`replaced_by_newer`) is out, after the dead
    ones. Then the stated rule, in the order the owner gave it: a red run never beats a green one (once any
    attempt has a recorded green run, a recorded red one is out - pie-js-24-s15: the panel
    recommended red a4f8069b over green 96a5463c, 526/526, and the bridge then skipped the fix
    rounds of the green one); mergeable first; then the reviewer's own ok; then a recorded green
    run over an unmeasured one; then an attempt whose review left open findings over one without
    (the work a fix round continues); then a healthy tree over a broken one; then the most recent;
    then the one with more work. A dead attempt - `error`/`stuck` with no review of its own - is
    out first of all (60c7b25c, one blocker, lost to 4eafa5e6: `error`, 0 calls, and its fix round
    was skipped for days). `test_green` is the goal record's own (True/False/None).
    Read this docstring back through the tooltip `attempt_summary()` writes for `recommendedWhy` -
    the two must never say something different."""
    any_green = any(card.get("test_green") is True for card in group)

    def key(card):
        return (0 if _dead_attempt(card) else 1,
                0 if replaced_by_newer(card, group) else 1,
                0 if (any_green and card.get("test_green") is False) else 1,
                1 if card.get("merge_ok") else 0,
                1 if card.get("reviewed") else 0,
                1 if card.get("test_green") is True else 0,
                1 if card.get("review_verdict") in ("changes", "diagnosis") else 0,
                0 if tree_health(card) == "broken" else 1,
                card.get("updated") or 0,
                card.get("ahead") or 0)
    return max(group, key=key)


def attempt_preview_state(cid):
    """The card's own preview state, read off disk directly - a local file, not a network call, and
    the one field `card_facts()`/`card_load()` compute that this list needs beside what `tasks()`
    already carries for every attempt."""
    store = _stores.card(cid)
    return str((store.get("preview") or {}).get("state") or "")


def attempt_summary(card, lead):
    """A `dict(card)` copy, not `card` itself: `lead["attempts"]` is going to hold one of these for
    the lead attempt too (a person picks the recommended row same as any other), and `lead` IS that
    card - assigning the live object into its own `attempts` list would make `json.dumps` walk a
    cycle. A copy carries every field the client's `taskByCid()`/`loadCard()` already expect on any
    task-shaped row (title, branch, base, about, acceptance, verdict...), plus the three this
    listing adds; it is never written back, so mutating it here cannot leak into the card it copied.
    """
    health = tree_health(card)
    if card is lead:
        label = "recommended"
    elif health == "broken" or (card.get("updated") or 0) < (lead.get("updated") or 0):
        label = "outdated"
    else:
        label = "alternative"
    copy = dict(card)
    copy.pop("attempts", None)
    copy["cid8"] = card["cid"][:8]
    copy["tree_health"] = health
    copy["preview"] = attempt_preview_state(card["cid"])
    copy["label"] = label
    return copy


def fold_task_attempts(cards):
    """Mutates `cards` in place: every task with more than one independent-branch attempt keeps
    exactly one top-level card (the recommended attempt), carrying the rest as `attempts` - the
    others are removed from `cards` outright rather than left for the client to hide, so a list's
    own count and a group's own total need no second accounting for them (clause 1's "count the
    task once")."""
    groups = {}
    for card in cards:
        if not card.get("task"):
            continue
        groups.setdefault((card.get("project"), card["task"]), []).append(card)
    for group in groups.values():
        if len(group) < 2:
            continue
        lead = pick_recommended_attempt(group)
        lead["attempts"] = [attempt_summary(c, lead)
                            for c in sorted(group, key=lambda c: c["updated"], reverse=True)]
        lead["attempt_count"] = len(group)
        # Every attempt's own copy carries the count too - not just the lead's - so a merge
        # confirmation still knows "this task has siblings" when the owner picked a
        # non-recommended attempt directly (taskByCid() then resolves to that copy, which has no
        # `attempts` list of its own to check).
        for copy in lead["attempts"]:
            copy["attempt_count"] = len(group)
        for card in group:
            if card is not lead:
                cards.remove(card)


def task_by_cid(cid):
    """The card for this id, resolved from the records rather than from the whole list.

    It used to call `tasks()`, i.e. every git question about every record, to answer a question about one:
    `/api/files` therefore cost 117 s, most of it spent measuring cards nobody had opened.
    """
    if not cid:
        return None
    rows = _legacy_panel.raw_rows()
    hit = [args for args in rows if args[0].startswith(cid)]
    if hit:
        card = item_of(*hit[0])
        # A review room is opened by its own id, but what is reviewed is the branch, so the card carries the
        # branch's record when there is one.
        if card["kind"] == "review" and card["branch"]:
            same = [args for args in rows
                    if args[1].get("branch") == card["branch"] and not args[1].get("review_of")]
            if same:
                parent = item_of(*same[0])
                parent["children"] = [card]
                parent["reviews"] = 1
                parent["verdict"] = parent.get("verdict") or card.get("verdict") or ""
                return parent
        return card
    for card in tasks():
        if card["cid"].startswith(cid):
            return card
        for child in card["children"]:
            if child["cid"].startswith(cid):
                return card
    return None


def _latest_open_attempt_cid(cid):
    """The task's own still-open continuation of `cid`'s branch, when one exists and differs from
    `cid` itself - "" when there is none, or not enough is known about `cid` to look at all (no goal
    record on disk). Reads the raw goal record the same way `latest_attempt()`'s own candidates are
    matched (`row.get("task")`) rather than through `task_by_cid()`'s heavier, title-matched
    `attach_task_relations()` - this only ever needs to name a sibling of a cid already in hand,
    never to resolve a card from scratch.

    rig-panel-2026-09-28-a-note-sent-to-a-superseded-attempt-says-ok-and-goes-nowhere: shared by
    every action that must not silently act on a conversation confirmed gone (404) once a later
    attempt has continued its task's own branch. rig-panel-2026-09-29-the-tasks-page-names-an-older-
    attempt-as-the-latest: now asks `latest_attempt()`, the one rule, rather than `existing_task_
    branch()`'s own mergeable/healthy-tree ranking - see that function's own docstring for why they
    answer different questions.
    """
    row = _stores.goal(cid)
    branch = str(row.get("branch") or "")
    task = str(row.get("task") or "")
    if not task or not branch:
        return ""
    try:
        recommended_cid = _legacy_panel.latest_attempt(task)
    except Exception:                                              # noqa: BLE001
        return ""
    if not recommended_cid or recommended_cid.startswith(cid[:8]) or cid.startswith(recommended_cid[:8]):
        return ""
    recommended_row = _stores.goal(recommended_cid)
    if str(recommended_row.get("branch") or "") != branch:
        return ""                                                  # a different branch: a legacy duplicate, not a continuation
    return recommended_cid


def conversation_confirmed_gone(cid):
    """True only when the canvas confirms, with an HTTP 404, that `cid`'s own conversation is gone -
    never for a transient failure (a timeout, a 5xx), which must not be misread as "gone" and refuse
    an action that was never actually unsafe."""
    try:
        _legacy_panel.canvas("/api/conversations/%s" % cid, timeout=20)
        return False
    except urllib.error.HTTPError as error:
        return error.code == 404
    except Exception:                                              # noqa: BLE001
        return False


def changed_files(task):
    """Changed files: committed on the branch against its base, and whatever is uncommitted in the tree."""
    out = []
    for project in task.get("projects") or []:
        branch = task.get("branch")
        base = _legacy_panel.base_branch(project)
        # rig-canvas-19: the uncommitted half of this list is whatever is in the tree, so it has to
        # be *this room's* tree. Measured 2026-09-11 by the owner: two `components/pie-js` cards
        # both listed ~228 files, because both were listing the shared checkout's changes.
        tree, _tree_why = _legacy_panel.room_tree(project, task.get("workdir") or "")
        root = tree or os.path.join(_legacy_panel.PROJECTS_ROOT, project)
        if branch and base:
            numstat = {}
            for line in _legacy_panel.git_in(root, "diff", "--numstat", "%s...%s" % (base, branch)).splitlines():
                parts = line.split(None, 2)
                if len(parts) == 3:
                    numstat[parts[2].strip()] = (parts[0], parts[1])
            for line in _legacy_panel.git_in(root, "diff", "--name-status", "%s...%s" % (base, branch)).splitlines():
                parts = line.split(None, 1)
                if len(parts) == 2:
                    path = parts[1].strip()
                    added, removed = numstat.get(path, ("0", "0"))
                    out.append({"project": project, "path": path, "mark": parts[0].strip(),
                                "state": "branch", "added": added, "removed": removed})
        dirty = {}
        numstat = _legacy_panel.cached(("dirtystat", root), _legacy_panel.CACHE_TTL,
                         lambda: _legacy_panel.git_in(root, "diff", "--numstat", "HEAD").splitlines())
        for line in numstat:
            parts = line.split(None, 2)
            if len(parts) == 3:
                dirty[parts[2].strip()] = (parts[0], parts[1])
        modes = _legacy_panel.mode_only_in(root)
        for line in _legacy_panel.full_status_in(root):
            if len(line) > 3:
                path = line[3:].strip()
                added, removed = dirty.get(path, ("0", "0"))
                mark = line[:2].strip() or "M"
                # git calls it modified, and the diff is empty: either the mode changed, or the
                # working copy differs only in line endings. Both are worth saying out loud - the
                # alternative reads as "changed, contents unknown".
                if path not in dirty and mark not in ("??", "D"):
                    mark = "mode" if path in modes else "noop"
                out.append({"project": project, "path": path, "mark": mark,
                            "state": "dirty", "added": added, "removed": removed})
    seen, unique = set(), []
    for row in out:
        key = (row["project"], row["path"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(row)
    return unique


HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def diff_rows(project, path, branch, workdir=""):
    """Diff lines carrying both line numbers: the old side and the new one.

    rig-canvas-19: read from the room's own worktree when it has a readable one, so an uncommitted
    change shown here belongs to the room whose card was opened rather than to the shared checkout
    every other room on that project also edits.
    """
    base = _legacy_panel.base_branch(project)
    tree, _tree_why = _legacy_panel.room_tree(project, workdir)
    root = tree or os.path.join(_legacy_panel.PROJECTS_ROOT, project)
    text = ""
    if branch and base:
        text = _legacy_panel.git_in(root, "diff", "%s...%s" % (base, branch), "--", path)
    if not text.strip():
        text = _legacy_panel.git_in(root, "diff", "HEAD", "--", path)
    if not text.strip():
        text = _legacy_panel.git_in(root, "diff", "--", path)
    rows, old, new = [], 0, 0
    for line in text.splitlines():
        found = HUNK.match(line)
        if found:
            old, new = int(found.group(1)), int(found.group(2))
            rows.append({"kind": "hunk", "text": line, "old": None, "new": None})
            continue
        if line.startswith(("diff --git", "index ", "--- ", "+++ ", "new file", "deleted file",
                            "similarity", "rename ")):
            rows.append({"kind": "meta", "text": line, "old": None, "new": None})
            continue
        if line.startswith("+"):
            rows.append({"kind": "add", "text": line[1:], "old": None, "new": new})
            new += 1
        elif line.startswith("-"):
            rows.append({"kind": "del", "text": line[1:], "old": old, "new": None})
            old += 1
        else:
            rows.append({"kind": "ctx", "text": line[1:] if line.startswith(" ") else line,
                         "old": old, "new": new})
            old += 1
            new += 1
    return rows


def draft_path(cid):
    os.makedirs(_legacy_panel.DRAFT_DIR, exist_ok=True)
    return os.path.join(_legacy_panel.DRAFT_DIR, "%s.json" % cid)


def load_draft(cid):
    draft = _fs.read_json(draft_path(cid), {}, dict)
    draft.setdefault("comments", [])
    draft.setdefault("note", "")
    draft.setdefault("viewed", [])
    return draft


def save_draft(cid, draft):
    _fs.write_json(draft_path(cid), draft, ensure_ascii=False, indent=1)


__all__ = ['started_of', 'replaced_by_newer', '_dead_attempt', 'HUNK', '_latest_open_attempt_cid', '_reidentify_to_latest_attempt', 'attempt_preview_state', 'attempt_summary', 'changed_files', 'conversation_confirmed_gone', 'diff_rows', 'draft_path', 'fold_continuation', 'fold_task_attempts', 'item_of', 'load_draft', 'overlay_fix_loop_fields', 'pick_recommended_attempt', 'save_draft', 'task_by_cid', 'tasks', 'tree_health']
