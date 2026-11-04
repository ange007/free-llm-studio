"""A small world for the state model's tests: a bundle (`rigcore.state.inputs.gather_inputs`' shape) built from a few rooms, goal records and task rows,
with the defaults of a quiet rig. A test names only what it is about."""
import calendar
import copy
import time

NOW = float(calendar.timegm((2026, 10, 22, 12, 0, 0)))
PROJECT = "proj"
SHA = "b" * 40
INPUT_NAMES = ("canvas", "goal_records", "projects", "holds", "edits", "cards", "asks", "decisions", "policy", "dispatcher", "audit")


def iso(seconds_ago):
    return time.strftime("%Y-%m-%dT%H:%M:%S.000000Z", time.gmtime(NOW - seconds_ago))


def uid(n):
    return "%08d-0000-4000-8000-000000000000" % n


def room(cid, task, status="finished", ago=3600, created_ago=None, project=PROJECT, **fields):
    """A room row as `inputs` makes it. `ago`: seconds since its last word; `created_ago`: since it began (default: a day before its last word)."""
    row = {"cid": cid, "kind": "attempt" if task else "service", "project": project, "projects": [project], "task": task, "review_of": "", "of": "",
           "status": status, "queue": "code", "created": iso(created_ago if created_ago is not None else ago + 86400), "updated": iso(ago), "last_step": None,
           "workdir": "", "branch": "", "parent": "", "inherit_of": "", "origin": "rig", "has_goal": True, "merged": False, "merge_ok": False, "merge_why": "", "merge_code": "",
           "reviewed": False, "carried_ok": False, "check_state": "", "check_line": "", "outcome": "", "outcome_note": "", "fail_code": "", "fail_kind": "",
           "fail_retryable": None, "pending_action": "", "auto_fix_rounds": 0, "review_rounds": 0, "review_cid": "", "review_verdict": "", "held": False,
           "held_attempts": 0, "held_gave_up": False}
    row.update(fields)
    return row


def helper(cid, of, kind="reviewer", status="idle", ago=300, project=PROJECT, **fields):
    return room(cid, "", status=status, ago=ago, project=project, kind=kind, of=of, review_of=of if kind == "reviewer" else "", **fields)


def task_row(task_id, **fields):
    row = {"id": task_id, "severity": "minor", "age": 1.0, "todo": 1, "boxes": 1, "words": 300, "about": "", "parent_task": "", "parent_inferred": False,
           "depends_on": "", "carried_from": "", "blocked_on": "", "kind": "", "assumptions": [], "cleared_on": "", "rooms_opened": 0, "empty_rooms": 0, "carried_by": []}
    row.update(fields)
    return row


def git_entry(open_ids, done=(), reopened=None, heads=None, ahead=None, attempts=None, **fields):
    entry = {"readable": True, "name": "main", "sha": SHA, "on_base": True, "staged": False, "open": list(open_ids), "done": list(done),
             "reopened": dict(reopened or {}), "refs": {"heads": dict({"main": SHA}, **(heads or {})), "ahead": dict(ahead or {}), "attempts": dict(attempts or {})}}
    entry.update(fields)
    return entry


def world(rooms=(), tasks=(), goals=None, project=PROJECT, git=None, **extra):
    """The bundle. `tasks`: ids or rows of the open task files; `goals`: `{cid: goal view}`; `git`: the project's git entry (default: clean, on its base)."""
    rows = [t if isinstance(t, dict) else task_row(t) for t in tasks]
    bundle = {"version": 1, "at": NOW, "gather_s": 0.1, "inputs": {name: {"at": NOW, "ok": True, "error": "", "n": 1} for name in INPUT_NAMES}, "inputs_ok": True,
              "rooms": list(rooms), "goals": dict(goals or {}),
              "projects": {project: {"readable": True, "tasks": rows, "done_n": 0, "stop": None, "automerge": False, "parallel": [2, True],
                                     "git": git if git is not None else git_entry([r["id"] for r in rows])}},
              "owner_hold": {}, "edits": {}, "cards": {}, "asks": {}, "decisions": {}, "limits": {"quiet_min": 2, "stuck_min": 15, "lanes": {}},
              "settings": {"max_running": 4, "count_reviewers": False, "close_grace_h": 6}, "dispatch": {"at": NOW, "verdicts": None, "ledger": [], "eligible": []},
              "audit": {"held": {}, "held_gave_up": {}, "judged": {}, "told": {}}}
    bundle.update(extra)
    return copy.deepcopy(bundle)


def goal(**fields):
    view = {"task": "", "project": PROJECT, "projects": [PROJECT], "branch": "", "created": iso(86400), "merged_at": 0.0, "check_cmd": False, "review_findings": 0,
            "fix_coming": False}
    view.update(fields)
    return view
