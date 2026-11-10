"""`rigcore.panel.taskpage` - what `GET /api/dash/task-page` answers (docs/research/panel-redesign-2026-10-04/design.md,
the task page and its Review section, 1.5): one task, every part of it, in one place.

The page opens with why the task is not merged yet, then the stages, the attempts, the check, the assumptions and the
spend, and then the Review section: the rounds, the findings anchored to file:line, the decisions. The diff itself is
not here: its files, lines, comments and viewed marks are read by their own endpoints, as they always were.

Nothing is decided here. Whose move it is, and in which state, is `rigcore.panel.states`; whether a merge is allowed is
the bridge's `merge_allowed` (`merge_ok`/`merge_why`, published into the room's tags); the owner's action buttons are
the inbox card's (`rigcore.panel.inbox`) for the same task. This module lays out the records those already keep, as
codes plus numbers - the page owns the wording in both languages - and never reads a file.

Pure rules: the host hands over the open task row, the task's rooms, the goal records and the room's card.
"""
import re
import time

import rigcore.common.attemptrank as _attemptrank
import rigcore.common.fixbudget as _fixbudget
import rigcore.common.ladder as _ladder
import rigcore.common.mergecode as _mergecode
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.parked as _parked
import rigcore.panel.inbox as _inbox
import rigcore.common.scrub as _scrub
import rigcore.common.taskfile as _taskfile
import rigcore.panel.stages as _stages
import rigcore.panel.states as _states
import rigcore.panel.working as _working

ANCHOR = re.compile(r"^\s*(.+?):(\d+)\b")
PATH = re.compile(r"^\s*((?:[\w@.\-]+/)*[\w@\-]+\.[A-Za-z0-9]{1,6})\b")       # a finding that names a file and no line
OK_COUNT = re.compile(r"(?i)\b(\d+)\s*ok\b")                   # "3 ok, 3 FAIL": how many the check really passed
UNCHECKED = re.compile(r"(?i)не перевірено|unverified|not (?:checked|measured)|skipped")
ATTEMPTS_SHOWN = 4              # the page folds the older ones ("N more"); the answer carries all of them
ROUNDS_SHOWN = 5
FINDING_LIMIT = 40
FINDING_TEXT = 1200             # a finding is cut at a word here; the page shows less and folds the rest
ITEMS_SHOWN = 60
DECISIONS = ("merge", "fix", "overrule", "park")


def anchor(where):
    """`{file, line}` out of a finding's `where` (`path:line`, maybe with words after it), or None."""
    hit = ANCHOR.match(str(where or ""))
    return {"file": hit.group(1).strip(), "line": int(hit.group(2))} if hit else None


def _item(key, status, code="", **vars_):
    return {"key": key, "status": status, "code": code or key, "vars": vars_}


def verdict_of(goal, room):
    """The review's verdict: the one word the Review section and the checklist both read."""
    return str(goal.get("review_verdict") or room.get("review_verdict") or "")


def _review_item(goal, room, findings):
    """The review row, from the same verdict and the same findings the Review section shows: a review that returned
    changes says so whatever else the record holds (a reviewer room's id stays on it after its verdict)."""
    rounds = int(goal.get("review_rounds") or room.get("review_rounds") or 0)
    verdict = verdict_of(goal, room)
    if goal.get("review_overruled"):
        return _item("review", "ok", "overruled", rounds=rounds)
    if goal.get("review_ok") or room.get("reviewed"):
        return _item("review", "ok", "ok", rounds=rounds)
    if verdict == "changes":
        return _item("review", "no", "changes", rounds=rounds, findings=len(findings),
                     blockers=sum(1 for f in findings if f["severity"] == "blocker"))
    if goal.get("review_cid") or room.get("review_cid"):
        return _item("review", "na", "running", rounds=rounds)
    if rounds:
        return _item("review", "no", "void", rounds=rounds)
    return _item("review", "na", "none")


def _run_item(goal):
    line = str(goal.get("test_line") or "")[:200]
    if goal.get("test_green") is True and goal.get("test_vs_base"):
        # red only where the dispatch base is red too: no new failure (`gate.tests.base_red_line`)
        return _item("run", "ok", "base", line=line, vs_base=str(goal["test_vs_base"])[:300])
    if goal.get("test_green") is True:
        return _item("run", "ok", "green", line=line, scope=str(goal.get("test_scope") or ""))
    if goal.get("test_green") is False:
        return _item("run", "no", "red", line=line)
    return _item("run", "na", "none")


def _check_item(goal, room):
    cmd = str(goal.get("check_cmd") or "")
    state = str(goal.get("check_state") or room.get("check_state") or "")
    line = str(goal.get("check_line") or room.get("check_line") or "")[:200]
    if not cmd and not state:
        return None
    if state == "unmeasured":
        return _item("check", "no", "unmeasured", line=line, cmd=cmd[:160])
    if goal.get("check_green") is True or state == "green":
        return _item("check", "ok", "green", line=line, cmd=cmd[:160])
    if goal.get("check_green") is False or state == "red":
        return _item("check", "no", "red", line=line, cmd=cmd[:160])
    return _item("check", "na", "not_run", cmd=cmd[:160])


def verified(line):
    """False when a check's own line says it verified nothing: no pass, and what it could not check ("0 ok | 5 не перевірено")."""
    ok = OK_COUNT.search(str(line or ""))
    return not (UNCHECKED.search(str(line or "")) and (ok is None or int(ok.group(1)) == 0))


def _card_item(key, block):
    """hygiene / validate: the card's own `{ok, line}`; "not measured" when the room has no card yet. A check that verified
    nothing is not green: its `ok` is the absence of a failure, not a pass (`verified`)."""
    if not isinstance(block, dict) or "ok" not in block:
        return _item(key, "na", "none")
    unverified = block["ok"] and not verified(block.get("line"))
    items = [dict({k: str(i.get(k) or "")[:200] for k in ("project", "kind", "what")}, path=_scrub.git_path(i.get("path"))[:200])
             for i in (block.get("items") or [])[:ITEMS_SHOWN] if isinstance(i, dict)]
    status, code = ("na", "unverified") if unverified else (("ok", "ok") if block["ok"] else ("no", "fail"))
    return _item(key, status, code, line=str(block.get("line") or "")[:200], items=items, excerpt=str(block.get("excerpt") or "")[:600])


NEEDS = ("review", "run", "check", "hygiene", "validate")      # the rows that are conditions; gate and automerge are not


def _merge_line(items, open_, why, automerge, merged=False):
    """What would merge the task, as one code: `merged`, `auto` (the gate is open and the rig merges), `owner` (open,
    and the merge is the owner's), or `need` with the rows that are not met yet (`need`, as `{key, code, vars}`) and who
    merges after them (`then`: auto|owner). The rows are the checklist's own: the line cannot name what the list does
    not show."""
    if merged:
        return {"code": "merged", "vars": {}, "need": []}
    then = "auto" if automerge else "owner"
    if open_:
        return {"code": then, "vars": {}, "need": []}
    need = [{"key": i["key"], "code": i["code"], "vars": i["vars"]} for i in items if i["key"] in NEEDS and i["status"] != "ok"]
    if not need:
        need = [{"key": "gate", "code": "shut", "vars": {"why": why}}]
    return {"code": "need", "vars": {"then": then}, "need": need}


def checklist(room, goal, card, automerge, has_room, findings=None, merged=False):
    """The conditions a merge needs, each as `{key, status: ok|no|na, code, vars}`, `gate`: the bridge's own answer, and
    `merge`: the one line that says what would merge the task, built from these same rows.

    The rows are the records `merge_allowed` reads; the last word on whether a merge is allowed is `merge_ok`, never a
    re-derivation here (one source of truth: `rigcore.merge.policy`). The review row reads the findings the Review section
    shows (`findings`, by default `findings_of`), so the two cannot say different things of the same review. The
    auto-merge row is only "on" green while the gate is open: shut, it says what it waits for."""
    room, goal, card = room or {}, goal or {}, card or {}
    if not has_room:
        return {"items": [], "gate": {"open": False, "why": ""}, "merge": _merge_line([], False, "", automerge, merged)}
    findings = findings_of(goal, card) if findings is None else findings
    facts = card.get("facts") or {}
    gate = facts.get("gate") if isinstance(facts.get("gate"), dict) else {}
    open_ = _parked.waits_for_merge(room) if room.get("merge_ok") is not None else bool(gate.get("open"))
    why = str(room.get("merge_why") or gate.get("why") or "")[:300]
    auto = _item("automerge", "ok" if automerge and open_ else "na", ("on" if open_ else "waits") if automerge else "off")
    items = [_review_item(goal, room, findings), _run_item(goal), _check_item(goal, room), _card_item("hygiene", card.get("hygiene")),
             _card_item("validate", card.get("validate")),
             _item("gate", "ok" if open_ else "no", "open" if open_ else "shut", why=why), auto]
    items = [i for i in items if i]
    shown = {"open": open_, "why": why}
    if not open_ and room.get("merge_code"):
        shown["code"] = str(room["merge_code"])           # which gate refused, as a code: `decide_of` keeps the merge live on one the owner decides
    return {"items": items, "gate": shown, "merge": _merge_line(items, open_, why, automerge, merged)}


def _finding(item):
    """`{severity, what, where, anchor, file}`: `anchor` when the finding names a line, `file` when it names only a file
    (the diff opens on it), neither when it names nothing - the page then says "no line" and opens no file of its own."""
    where = str(item.get("where") or "")[:160]
    hit = None if anchor(where) else PATH.match(where)
    return {"severity": str(item.get("severity") or "").lower(), "what": _scrub.plain(item.get("what"), FINDING_TEXT),
            "where": where, "anchor": anchor(where), "file": hit.group(1) if hit else ""}


def findings_of(goal, card):
    """The review's open findings as `{severity, what, where, anchor}`: the goal record's, else the card's."""
    raw = goal.get("review_findings") or ((card or {}).get("facts") or {}).get("findings") or []
    return [_finding(i) for i in raw[:FINDING_LIMIT] if isinstance(i, dict)]


def rounds_of(goal):
    """The review rounds, newest first: `{round, verdict, findings, author, reviewer, same_model, detail}`. The goal
    record keeps the last five in full (`review_rounds_history`) and every round's verdict in `review_round_log`, so an
    older round has a verdict and a same-model flag and no models."""
    full = {int(h.get("round") or 0): h for h in goal.get("review_rounds_history") or [] if isinstance(h, dict)}
    log = {int(r[0]): r for r in goal.get("review_round_log") or [] if isinstance(r, (list, tuple)) and len(r) >= 3}
    out = []
    for number in sorted(set(full) | set(log), reverse=True):
        entry = full.get(number)
        if entry:
            out.append({"round": number, "verdict": str(entry.get("verdict") or ""), "detail": True,
                        "findings": [_finding(f) for f in entry.get("findings") or [] if isinstance(f, dict)],
                        "author": str(entry.get("author_model") or ""),
                        "reviewer": str(entry.get("reviewer_model") or entry.get("model") or ""),
                        "same_model": bool(entry.get("same_model")), "independence": str(entry.get("independence") or "")})
        else:
            _n, verdict, same = log[number][:3]
            out.append({"round": number, "verdict": str(verdict or ""), "detail": False, "findings": [], "author": "",
                        "reviewer": "", "same_model": bool(same), "independence": ""})
    return out


def default_room(row, rooms):
    """The room a page is about when no link names one: the task's current attempt (`recommended_cid` of the row,
    `taskrows.current_attempts` - the room the inbox card names and the decide door acts on), else the room the task row names, else
    the newest attempt (a task nothing ranks yet). It was the newest running room, else the newest: a page about another attempt than
    the card's, whose fix the door refused (2026-10-31)."""
    own = [r for r in rooms or [] if not r.get("review_of")]
    current = str((row or {}).get("recommended_cid") or "")
    hit = next((r for r in own if current and _attemptrank.is_current(r.get("room_id") or r.get("cid"), current)), None)
    named = str(((row or {}).get("room") or {}).get("room_id") or "")
    newest = sorted(own, key=lambda r: str(r.get("created") or ""), reverse=True)
    return str((hit or {}).get("room_id") or "") or named or (str(newest[0].get("room_id") or "") if newest else "")


def _ladder_view(goal, room):
    """The rung of this room's task and why (`ladder.state_of`): `{rung, lane, why, rejections}` - the NEXT attempt's rung once a review has
    rejected work; a room nobody has rejected yet is on the first rung, the code lane."""
    state = _ladder.state_of(goal or {}, str((room or {}).get("task") or ""))
    history = _ladder.split_record(goal)[1]            # the rooms before this one: shown, never added to this room's own count
    seen = {"history": {"failures": history.get("model_failures") or {}, "from": str(history.get("from") or "")}} if history else {}
    if state:
        return dict({k: state.get(k) for k in ("rung", "lane", "why", "rejections")}, **seen)
    return dict({"rung": _ladder.RUNG_CODE, "lane": str((room or {}).get("queue") or ""), "why": "first attempt, nothing rejected yet",
                 "rejections": 0}, **seen)


def attempt_of(room, goal, current):
    """One room's line in the attempts list."""
    return {"cid": str(room.get("room_id") or ""), "cid8": str(room.get("cid") or "")[:8], "current": bool(current),
            "status": str(room.get("status") or ""), "verdict": str(room.get("verdict") or ""),
            "lane": str(room.get("queue") or goal.get("lane") or ""), "model": str(room.get("model") or ""),
            "created": str(room.get("created") or ""), "updated": str(room.get("updated") or ""),
            "ending": _scrub.scrub(room.get("outcome_note") or room.get("outcome"), 300),
            "error": _scrub.error(room.get("fail_detail")),
            "fail": str(room.get("fail_code") or ""), "steps": int(room.get("events") or 0),
            "calls": int(room.get("calls") or 0), "spend": round(float(room.get("spend") or 0), 4),
            "last_chance": float(room.get("last_chance_usd") or 0), "rung": str(room.get("last_chance_rung") or ""),
            "base_note": str(room.get("base_note") or "")[:400],
            "ladder": _ladder_view(goal, room),
            "switches": [{k: s.get(k) for k in ("at", "kind", "from", "to", "why", "failed_rounds", "failed")}
                         for s in goal.get("model_switches") or [] if isinstance(s, dict)],
            "clean_rounds": [{k: c.get(k) for k in ("at", "reason", "events", "note_tokens", "worker_lane")}
                             for c in goal.get("clean_rounds") or [] if isinstance(c, dict)],
            "regressions": [{"round": r.get("round"), "best_round": r.get("best_round"), "reasons": list(r.get("reasons") or []),
                             "reasons_en": list(r.get("reasons_en") or [])}
                            for r in goal.get("round_regressions") or [] if isinstance(r, dict)],
            "review_rounds": int(goal.get("review_rounds") or room.get("review_rounds") or 0),
            "fix_rounds": _fixbudget.review_rounds(goal) if goal else int(room.get("auto_fix_rounds") or 0),
            "side_rounds": {k: _fixbudget.side_rounds(goal, k) for k in _fixbudget.SIDE_FIELDS}}


def _after_deps(rows):
    """`rows` with every stage after the ones it depends on, ties by id."""
    ids, placed, out = {r["id"] for r in rows}, set(), []
    while len(out) < len(rows):
        left = [r for r in rows if r["id"] not in placed]
        ready = [r for r in left if not any(d in ids and d not in placed
                                            for d in _taskfile.depends_ids(r.get("depends_on")))] or left
        for r in sorted(ready, key=lambda r: r["id"]):
            out.append(r)
            placed.add(r["id"])
    return out


def stages_of(task, siblings, closed, automerge):
    """The task's stages (`rigcore.panel.stages`: open tasks that belong to it) with their own states, in `depends_on` order,
    how many are already merged (`closed`: the ids closed lately) and how many the rig gave up on. None when it has none."""
    parent_of = _stages.parents(siblings, closed)
    mine = [r for r in siblings if parent_of.get(r.get("id")) == task]
    merged = [i for i in closed if parent_of.get(i) == task]
    if not mine and not merged:
        return None
    ids = [r.get("id") for r in siblings]
    rows = []
    for r in _after_deps(mine):
        room = r.get("room") or {}
        answer = _states.task_state(r, room, ids, automerge)
        rows.append({"id": r["id"], "state": answer["state"], "reason": answer["reason"], "room": str(room.get("room_id") or ""),
                     "check_state": str(room.get("check_state") or ""), "check_line": str(room.get("check_line") or "")[:160]})
    stuck = sorted(r["id"] for r in rows if r["state"] == "gaveup")
    return {"rows": rows, "merged": len(merged), "total": len(rows) + len(merged), "stuck": len(stuck), "first": stuck[0] if stuck else ""}


def merge_line_of(umbrella, stages, answer, has_room, line):
    """What would merge a task that has no checklist of its own, or `line` (the checklist's) when it has one. An umbrella is never
    merged itself: it closes when every stage is merged. A verdict task has no branch: it closes when its boxes are decided. A
    task with no room has nothing yet to merge."""
    if umbrella:
        stages = stages or {"merged": 0, "total": 0, "stuck": 0, "first": ""}
        return {"code": "stages", "vars": {k: stages[k] for k in ("merged", "total", "stuck", "first")}, "need": []}
    if has_room or answer["state"] == "merged":
        return line
    code = "verdict" if answer["reason"]["code"] == "verdict" else "no_room"
    return {"code": code, "vars": {"boxes": answer["reason"]["vars"].get("boxes", 0)}, "need": []}


def card_of(card, working=False, writing=None):
    """What the room's card record adds to the page: the extra actions it offers (reviewer, minors, a separate task,
    stop auto-merge, preview ...), the preview, the outcome and the merge check's lines - the card's, as they are."""
    card = card or {}
    pv = card.get("preview") or {}
    outcome = card.get("outcome") or {}
    actions = [str(a) for a in card.get("actions") or []]
    if working:                       # the brake is on offer while the room works: stop it, or give the task up
        actions += [a for a in ("stop", "abandon") if a not in actions]
    return {"actions": actions,
            "off": {k: _working.WORKING_OFF for k in _working.PANEL_KEY_ACTION if _working.working_key_off(k, working, writing)},     # every changing key, whichever menu draws it
            "preview": {k: pv.get(k) for k in ("state", "urls", "expires", "errors", "reason", "stack")} if pv.get("state") else None,
            "outcome": {k: outcome.get(k) for k in ("state", "at", "source", "text")} if outcome else None,
            "merge_check": [str(x)[:300] for x in card.get("merge_check") or []][:8],
            "notes": [{"at": n.get("at"), "text": str(n.get("text") or "")[:600], "sent": bool(n.get("sent"))}
                      for n in card.get("notes") or [] if isinstance(n, dict)][-6:]}


def decide_of(has_room, gate, deciding=None, working=False, writing=None, not_current=False):
    """The four decisions and whether each can be used now, `{key: {on, off}}`. A disabled merge sends nothing: its `off`
    says why (the gate's own words are in `review.gate.why`) and the page draws a real `disabled` button. While a decision
    is being carried out (`deciding`) none can be used: a second click would be a second decision. While a room works on the
    task (`working`) its work is not decided on - the merge only while a room that can change the branch does (`writing`,
    `panel.working.working_key_off`): a running reviewer does not hold it. A gate shut by a refusal that is the owner's to decide
    (`mergecode.OWNER_DECIDES`: a weak approval) keeps the merge live: pressing it IS that decision (`decide.card_merge`), as on the inbox card.
    The fix acts on the task's current attempt only (`inbox.CURRENT_ONLY`, the door's `admission.not_current_attempt`): on a page about
    another attempt (`not_current`) it is off, `not_current`."""
    if not has_room:
        return {k: {"on": False, "off": "no_room"} for k in DECISIONS}
    if deciding:
        return {k: {"on": False, "off": "deciding"} for k in DECISIONS}
    shut = not gate["open"]
    merge_shut = shut and gate.get("code") not in _mergecode.OWNER_DECIDES
    out = {"merge": {"on": not merge_shut, "off": "gate" if merge_shut else None}, "fix": {"on": True, "off": None},
           "overrule": {"on": shut, "off": None if shut else "gate_open"}, "park": {"on": True, "off": None}}
    for key in _inbox.CURRENT_ONLY if not_current else ():
        out[key] = {"on": False, "off": "not_current"}
    for key in DECISIONS:
        if _working.working_key_off(key, working, writing):
            out[key] = {"on": False, "off": _working.WORKING_OFF}
    return out


def task_page(project, task, row, rooms, goals, card, siblings=(), closed=(), automerge=False, asks=None, current="",
              draft=None, deciding=None, reviewer="", gates=None, working=None, limits=None, writing=None, refusals=None):
    """The whole answer. `row` is the open task's `/api/dash/tasks` row (`{}` for a task already closed), `rooms` the task's
    rooms (`/api/dash/rooms` rows), `goals` `{room id: goal record}`, `card` the current room's card record (`/api/card`),
    `siblings` the project's open rows (stages, dependencies), `closed` the ids closed lately, `asks` the bridge's open
    questions (`inbox.asks_from_state`), `current` the room the page is about, `draft` the owner's unsent comments, `deciding` the owner's decision the rig is
    carrying out for `current` (`decisions.pending`), `reviewer` the reviewer's room the link came from (`roomref`), `gates` the host's questions the card's actions
    obey (`inbox` module text). `working`/`writing`: a room of the task is active / one that can change the branch is (`panel.working`), read
    from `rooms` when not given. `refusals`: `{room id: refusal}` of the task's rooms (`decisions.last_refusal`), shown on the owner's card as on the inbox."""
    row, card, draft, goals, asks = row or {}, card or {}, draft or {}, goals or {}, asks or {}
    if working is None:
        working, writing = any(_working.room_active(r) for r in rooms or []), any(_working.room_writes(r) for r in rooms or [])
    working = bool(working)
    writing = working if writing is None else bool(writing)
    rooms = sorted((r for r in rooms or [] if not r.get("review_of")), key=lambda r: str(r.get("created") or ""), reverse=True)
    by_id = {str(r.get("room_id") or ""): r for r in rooms}
    current = current or str((row.get("room") or {}).get("room_id") or "") or (str(rooms[0].get("room_id")) if rooms else "")
    room = by_id.get(current) or dict(row.get("room") or {})
    goal = goals.get(current) or {}
    has_room = bool(current)
    attempt = str(row.get("recommended_cid") or "")          # the task's current attempt (`taskrows.current_attempts`)
    not_current = has_room and not _attemptrank.is_current(current, attempt)
    live = dict(row, room=dict(row.get("room") or room)) if row else {}
    if row:
        card_out = _inbox.inbox_answer({project: {"open": [live]}}, {c: a for c, a in asks.items() if c == current}, rooms,
                                       [project] if automerge else (), deciding={current: deciding} if deciding else None, gates=gates, limits=limits,
                                       refusals=refusals)
        asked = {**(row.get("room") or {}), "deciding": deciding, "ask_open": current in asks and not _inbox.ask_is_stale(asks[current], (row.get("room") or {}).get("status"))}
        asked["dead"] = _states.room_dead(asked, time.time(), limits)
        answer = _states.task_state(row, asked, [r.get("id") for r in siblings], automerge)
        owner_card = (card_out["cards"] or [None])[0]
    else:
        owner_card = None
        merged = _mergetruth.is_merged(room) or str(task) in closed
        answer = {"state": "merged" if merged else "queued", "next_actor": "nobody",
                  "reason": {"code": "merged" if merged else "queued", "vars": {}}}
    findings = findings_of(goal, card)
    umbrella = _stages.is_umbrella(row.get("blocked_on"))
    stage_block = stages_of(task, list(siblings), list(closed), automerge)
    if answer["reason"]["code"] == "umbrella":          # the umbrella waits for its stages: say how they stand, as the lists do
        code, vars_ = _stages.progress({r["id"]: r["state"] for r in (stage_block or {"rows": []})["rows"]})
        answer = dict(answer, reason={"code": code, "vars": vars_})
    checks = checklist(room, goal, card, automerge, has_room and not umbrella, findings, answer["state"] == "merged")
    checks["merge"] = merge_line_of(umbrella, stage_block, answer, has_room, checks["merge"])
    rounds = rounds_of(goal)
    attempts = [attempt_of(r, goals.get(str(r.get("room_id") or "")) or {}, str(r.get("room_id") or "") == current) for r in rooms]
    previous = next((a for a in attempts if not a["current"] and (a["ending"] or a["error"])), None)
    paid = round(sum(a["last_chance"] for a in attempts), 4)
    return {
        "project": project, "task": task, "cid": current, "open": bool(row), "from_reviewer": str(reviewer or "")[:8],
        "about": _scrub.plain(row.get("about"), 400), "acceptance": str(row.get("acceptance") or ""),
        "kind": str(row.get("kind") or ""), "blocked_on": str(row.get("blocked_on") or "")[:300],
        "depends_on": str(row.get("depends_on") or ""),
        "parent": _stages.parents(list(siblings), closed).get(task) or str(row.get("parent_task") or ""),
        "hold": bool((row.get("owner_hold") or {}).get("kind")) and (row.get("owner_hold") or {}).get("kind") != "held",   # a park or a cap: the owner may clear it (a `cleared_on:` line, used once), whatever the state
        "taken": str((row.get("owner_hold") or {}).get("reason") or "") if (row.get("owner_hold") or {}).get("kind") == "held" else "",   # "taken by <who> until HH:MM UTC - <why>" (`common.holds`, worded in the language in effect): a person or an agent works it by hand
        "state": answer["state"], "next_actor": answer["next_actor"], "reason": answer["reason"],
        "working": working, "working_why": _working.WORKING_WHY if working else "",
        "umbrella": umbrella, "next": owner_card,
        "why": dict(checks, base_note=_scrub.plain(room.get("base_note"), 400),
                    previous={"cid8": previous["cid8"], "ending": previous["ending"], "error": previous["error"]} if previous else None),
        "stages": stage_block,
        "attempts": attempts, "attempts_shown": ATTEMPTS_SHOWN,
        "check": next((i for i in checks["items"] if i["key"] == "check"), None),
        "assumptions": list(row.get("assumptions") or []),
        "spend": {"total": round(sum(a["spend"] for a in attempts), 4), "last_chance": paid} if paid > 0 else None,
        "review": {"cid": current, "branch": str(room.get("branch") or goal.get("branch") or ""),
                   "verdict": verdict_of(goal, room),
                   "overruled": bool(goal.get("review_overruled")), "rounds": rounds, "rounds_shown": ROUNDS_SHOWN,
                   "same_model": sum(1 for r in rounds if r["same_model"]), "findings": findings,
                   "gate": checks["gate"], "decide": decide_of(has_room and not umbrella, checks["gate"], deciding, working, writing, not_current),
                   "current_attempt": attempt[:8], "pending": deciding, "card": card_of(card, working, writing),
                   "comments": len(draft.get("comments") or []), "note": str(draft.get("note") or "")},
    }
