"""`rigcore.state.shadow` - the model's answer set against what today's pages say, task by task (design E, step 3). Read only.

For a day the model runs beside the pages and changes nothing. Each pass reads `/api/inbox` and `/api/dash/tasks` from the panel (the two readers that
stand for every page: the inbox's state, next actor and room, the task list's room) and names every open task on which the model answers otherwise:
`{key, what, new, old, rule}`. A difference is written once to `shadow.jsonl` when it first appears or changes, so the day's file is the list to classify
before step 4 lets a page read the snapshot.

The pages are cached (up to 120 s) and read inputs of their own a moment apart, so a page can say what the model said a few builds ago: each build's
answers are kept for WINDOW_S (`remember_build`), and a page whose answer the model gave within that window is the page reading an earlier moment,
not a disagreement (`drop_timing`): each page (the inbox's state, next actor, code and room; the task list's room) is compared with the model
at any one build of the window, so the count measures two rules disagreeing (2026-11-10: about 1,000 of 2,522 standing episodes in a week
were state/code pairs that flipped within minutes).
"""
import json
import urllib.request

import rigcore.common.filestore as _fs

PANEL = "http://localhost:8099"
SHADOW_EVERY_S = 60
STANDING_PASSES = 3                # a difference the same for this many passes (3 min, past every page cache) is a rule difference
SHADOW_FILE = "shadow.jsonl"
KEEP_ROWS = 100000              # a runaway guard; the rule is age: `compare.rotate` drops rows older than 14 days, once a day
FIELDS = ("state", "next_actor", "code", "room", "dash_room")
PAGE_FIELDS = (("state", "next_actor", "code", "room"), ("dash_room",))    # what the inbox says, what the task list says
WINDOW_S = 300.0                   # how long a build's answers are kept: past every page cache and the inputs the pages read on their own


def fetch_page(url, timeout=60):
    request = urllib.request.Request(url, headers={"User-Agent": "rig-state-shadow"})
    with urllib.request.urlopen(request, timeout=timeout) as answer:
        return json.loads(answer.read().decode("utf-8"))


def read_pages(base=PANEL, fetch=fetch_page, timeout=25):
    """`{inbox, tasks}`: the answers of `GET /api/inbox` and `GET /api/dash/tasks`."""
    return {"inbox": fetch(base + "/api/inbox", timeout), "tasks": fetch(base + "/api/dash/tasks", timeout)}


def page_answers(pages):
    """`{"project/task": {state, next_actor, code, room, dash_room}}` as the pages say it (`room` and `dash_room` are the first 8 characters)."""
    out = {}
    inbox = pages.get("inbox") or {}
    for card in inbox.get("cards") or []:
        if card.get("task") and card.get("task_open", True):
            out["%s/%s" % (card["project"], card["task"])] = {"state": card["state"], "next_actor": "owner", "code": card["reason"]["code"], "room": str(card.get("room") or "")[:8]}
    for line in (inbox.get("rig") or []) + (inbox.get("stopped") or []):
        out["%s/%s" % (line["project"], line["task"])] = {"state": line["state"], "next_actor": line.get("next_actor") or "rig", "code": line["reason"]["code"],
                                                          "room": str(line.get("room") or "")[:8]}
    for project, entry in (pages.get("tasks") or {}).items():
        for row in (entry or {}).get("open") or []:
            room = row.get("room") or {}
            out.setdefault("%s/%s" % (project, row["id"]), {})["dash_room"] = str(room.get("room_id") or room.get("cid") or "")[:8]
    return out


def model_answer(task):
    """One task of the snapshot as the pages' answers are shaped (`page_answers`)."""
    return {"state": task["state"], "next_actor": task["next_actor"], "code": task["reason"]["code"], "room": task["holder"][:8], "dash_room": task["holder"][:8]}


def remember_build(recent, snapshot, keep_s=WINDOW_S):
    """Keep this build's answers in `recent` (`[(at, {key: answer})]`, updated in place), dropping builds older than `keep_s`."""
    recent.append((float(snapshot["at"]), {key: model_answer(task) for key, task in snapshot["tasks"].items()}))
    recent[:] = [(at, answers) for at, answers in recent if at >= float(snapshot["at"]) - keep_s]
    return recent


def drop_timing(diffs, recent):
    """`(differences, timing)`: `timing` are those where each page said what the model said at some build of `recent` - a page reading an earlier
    moment; the rest is a disagreement. A task no page lists is never timing."""
    real, timing = [], []
    for diff in diffs:
        old = diff["old"]
        late = old is not None and all(any(past.get(diff["key"]) and all(old.get(f) == past[diff["key"]][f] for f in fields) for _at, past in recent)
                                       for fields in PAGE_FIELDS)
        (timing if late else real).append(diff)
    return real, timing


def diff_answers(snapshot, answers):
    """Every open task of the snapshot on which the pages answer otherwise: `[{key, what, new, old, rule}]` (`old` None: no page lists the task)."""
    out = []
    for key, task in sorted(snapshot["tasks"].items()):
        new = model_answer(task)
        old = answers.get(key)
        what = list(FIELDS) if old is None else [f for f in FIELDS if old.get(f) != new[f]]
        if what:
            out.append({"key": key, "what": what, "new": new, "old": old, "rule": task["holder_rule"], "role_of_old": _role_of(snapshot, (old or {}).get("room"))})
    return out


def _role_of(snapshot, short):
    """The role the model gave the room a page named (by its first 8 characters), "" when the model does not know it."""
    return next((room["role"] for cid, room in snapshot["rooms"].items() if short and cid.startswith(short)), "")


def log_new_differences(folder, diffs, last, at, build, say=print):
    """Write the differences that are new or changed since `last` (`{key: signature}`, updated in place) to `shadow.jsonl` and say each in one line."""
    seen = {}
    for diff in diffs:
        signature = json.dumps([diff["new"], diff["old"]], sort_keys=True)
        seen[diff["key"]] = signature
        if last.get(diff["key"]) != signature:
            _fs.append_jsonl("%s/%s" % (folder, SHADOW_FILE), dict(diff, at=at, build=build), keep=KEEP_ROWS)
            say("shadow: %s differs (%s): model %s, pages %s, holder rule %s" % (
                diff["key"], ", ".join(diff["what"]), _brief_answer(diff["new"]), _brief_answer(diff["old"]), diff["rule"] or "-"))
    last.clear()
    last.update(seen)
    return len(diffs)


def standing_count(diffs, age):
    """How many differences have stood unchanged for STANDING_PASSES passes in a row (`age`: `{key: [signature, passes]}`, updated in place). The pages
    are cached up to 120 s and the model is rebuilt every 20 s, so a difference younger than that is the two reading at different moments, not two
    rules: only a standing one says a rule differs (2026-10-27: 529 rows in a day, most of them a step the pages had not caught up with yet)."""
    seen = {}
    for diff in diffs:
        signature = json.dumps([diff["new"], diff["old"]], sort_keys=True)
        before = age.get(diff["key"])
        seen[diff["key"]] = [signature, before[1] + 1 if before and before[0] == signature else 1]
    age.clear()
    age.update(seen)
    return sum(1 for _sig, passes in seen.values() if passes >= STANDING_PASSES)


def _brief_answer(answer):
    if not answer:
        return "none"
    return "%s/%s/%s room %s" % (answer.get("state", "?"), answer.get("next_actor", "?"), answer.get("code", "?"), answer.get("room") or answer.get("dash_room") or "-")
