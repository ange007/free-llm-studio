"""`rigcore.dispatcher.explain` - what one pass says about itself: the line it prints, the decision it keeps for `last.json`, the codes the panel
words a refusal and a hold by, the skip table printed only when it changed, and the notice told to a person at most once per kind.

`_LAST` is the pass's one record (the panel's Now page reads it from `last.json`); `say_line` prints and `note_decision` reads the printed line.
"""
import re
import subprocess
import time

import rigcore.dispatcher.knobs as _knobs


_LAST = {}

# What a refusal is, as a code the panel words in both languages; the rig's sentence travels beside it.
REFUSAL_CODES = (("the switch is off", "switch_off"), ("the load governor holds new rooms", "load_held"), ("the failure breaker", "breaker"),
                 ("already opened", "day_cap"), ("something was dispatched", "gap"),
                 ("this scheduler's last attempt failed", "cooloff"),
                 ("every lane this may use is taken", "lanes_full"),
                 ("has no link a room could start on", "lane_held"),
                 ("the panel says no place right now", "lanes_full"),
                 ("the panel would not", "panel_error"), (" cannot be read", "audit_unreadable"))

# The reason a task or project is held back, as a code (rigcore.panel.holds turns it into the owner's own language): the
# first needle found in the sentence `project_usable()` / `judge_task()` returned. Every sentence they can return has one;
# a sentence none matches is written with no code and the panel shows its raw text.
HOLD_CODES = (("not ready for the queue:", "not_ready"),         # first: the sentence after it is the readiness check's own and may contain any other needle
              (": being prepared since", "resource_warming"), (": not ready -", "resource_failed"),     # `common.ondemand` (PREPARING, NOT_READY): the host's reason may follow
              ("its base is broken", "base_broken"), ("its canonical tree has staged changes", "canon_dirty"), ("its canonical tree is on branch", "canon_off_base"), ("this rig's own repository", "own_repo"), ("not marked parallel-safe", "project_busy_unsafe"),
               ("its base pin does not confirm its base", "base_pin"),
              ("working there (limit", "project_busy"), ("there ended in error", "project_error"),
              ("project-caused-refused", "project_backoff"), ("not a git repository", "no_git"),
              ("git will not answer", "git_error"), ("no commit to branch from", "no_commit"),
              (" is on it", "room_on_it"), ("already merged this task into the base", "stage_merged"),
              ("the bridge's look at its tree is not recorded", "audit_unknown"), ("ended on a red base", "base_red_cooloff"), ("cool-off", "cooloff"),
              ("on review:", "on_review"), ("waiting for its merge:", "merge_pending"),
              ("no evidence file path", "overlap_unknown"), ("changed files could not be read", "overlap_unread"),
              ("already changes", "overlap"), ("every box in the file is ticked", "verdict"),
              ("a survey, not a unit of work", "too_big"), ("severity is", "bad_severity"),
              ("no front matter", "no_front"), ("waits for its stages", "umbrella"), ("the file says it is blocked", "blocked"),
              ("no acceptance criterion", "no_acceptance"), ("asks for a decision", "wants_person"),
              ("which is still open", "depends"), ("which was rejected", "dep_rejected"), ("the rig cannot run", "rig_gap"),
              ("its check cannot be measured (no_runner)", "check_no_runner"),
              ("its check cannot be measured (verb_refused)", "check_verb_refused"),
              ("its check cannot be measured (runner_absent)", "check_runner_absent"),
              ("green on the base before any work", "check_green_on_base"),
              ("measurement already holds on the base", "check_holds_on_base"),
              ("measurement is running on the base", "check_measuring_on_base"),
              ("base measurement failed twice", "check_measure_failed"),
              ("carried to the last stage", "stage0_carried"),
              ("(carry_conflict,", "carry_conflict"),
              ("has no approved head any more", "carry_missing"),
              ("does not contain the approved stage-0 head", "carry_stale"),
              ("ran on the base and proved nothing", "check_base_unmeasured"),
              ("cannot run on the base", "check_base_unrunnable"),
              ("the task check could not be run", "check_rig_unmeasured"), ("its fix round comes first", "fix_round_pending"),
              ("the bridge has not yet looked", "look_pending"),
              ("ended with a person", "split_person"), ("its split was refused for its form", "split_refused"), ("parked for the owner", "task_parked"), ("waits for the owner's merge", "ready_unmerged"),
              ("automation is off for it", "project_off"), (" until released", "project_paused"), ("project held by", "project_held"))


def hold_code(why):
    """The code for a hold sentence; "" when no needle of `HOLD_CODES` is in it."""
    return next((code for needle, code in HOLD_CODES if needle in why), "")


def say_line(text):
    print(text, flush=True)
    note_decision(text)


def note_decision(text):
    """Keep the decision a line of output states, for `last.json`: the first refusal, or what was done."""
    text = str(text)
    if text.startswith("mode: "):
        _LAST["mode"] = text.split()[1]
    elif text.startswith("refusing: ") and "decision" not in _LAST:
        code = next((c for needle, c in REFUSAL_CODES if needle in text), "refused")
        _LAST.update(decision="refused", code=code, why=text[len("refusing: "):][:300])
    elif text.startswith("nothing to dispatch"):
        _LAST.update(decision="idle", code="nothing", why=text[:300])
    elif text.startswith("DRY RUN: would dispatch"):
        _LAST.update(decision="dry", code="dry", why=text[:300])
    elif text.startswith("dispatched: room"):
        _LAST.update(decision="dispatched", code="dispatched", why=text[:300])


# rig-host-2026-10-03-rig-autodispatch-prints-its-whole-skip-table-every-three-minutes: the per-task "not eligible"
# table is ~25 lines a pass and is the same pass after pass (36k journal lines in 3 days). It is printed when it
# changed since the last pass, or once an hour; the decisions (mode, lane, budget, pool, refusal) still print
# every pass. "Changed" ignores what ticks by itself - ages like "13.9 h ago" - and the order of a room list.
SKIP_TABLE_EVERY_S = 3600.0


def skip_table_signature(lines):
    import hashlib
    ids = re.compile(r"\b[0-9a-f]{8}(?:, ?[0-9a-f]{8})+\b")
    out = []
    for line in lines:
        line = ids.sub(lambda m: ",".join(sorted(re.split(r", ?", m.group(0)))), line)
        line = re.sub(r"(?<![0-9A-Za-z])\d+(?:\.\d+)? ?(?:h|min|d|m|s)\b", "N", line)
        out.append(line)
    return hashlib.sha1("\n".join(out).encode("utf-8")).hexdigest()


def skip_table_due(state, lines, now=None, force=False):
    """True when the table should be printed this pass; records the decision in `state` unless forced."""
    now = time.time() if now is None else now
    sig = skip_table_signature(lines)
    last = state.get("skip_table") or {}
    due = force or last.get("sig") != sig or now - float(last.get("at") or 0) >= SKIP_TABLE_EVERY_S
    if due and not force:
        state["skip_table"] = {"sig": sig, "at": now}
    return due


def tell(text, urgent=False, kind="", state=None, every_h=6.0, category="", room="", task=""):
    """Say it to a human, at most once per `every_h` per `kind`. rig-notify folds a repeat of the same notice
    for 24 h; this second window exists because the *same situation* usually produces a slightly
    different sentence each run (a changing percentage, a changing age) and would otherwise nag.

    `room` / `task`: what the notice is about. rig-notify says it in that task's topic (109) instead of the rig topic.

    `category`, when given, is rig-notify's own `--category` (docs/contract.md's grouping label, e.g.
    `rooms`) - absent, rig-notify falls back to what this script's own name is known to say, which is not
    right for a notice that is about a room rather than about this scheduler itself.

    `kind` is also passed to rig-notify as its own `--kind` (a stable subject rig-notify folds a repeat
    of onto one row in the notices file - rig-host-2026-09-29-the-notice-feed-repeats-itself) - not only
    used for the `every_h` throttle right below. The two must actually be stable: a `kind` built from a
    list that changes shape between calls (e.g. which rooms happen to be paused this run) defeats both -
    22 "paused rooms released" notices in 24 h were exactly this (`kind` embedded the released rooms'
    own names, so it was a fresh key on almost every call and `every_h` never once held)."""
    if kind and state is not None:
        last = float((state.setdefault("told", {})).get(kind) or 0)
        if time.time() - last < every_h * 3600:
            say_line("  (already told about %s %.1f h ago)" % (kind, (time.time() - last) / 3600.0))
            return False
    args = ([_knobs.NOTIFY] + (["--urgent"] if urgent else []) + (["--category", category] if category else [])
            + (["--kind", kind] if kind else []) + (["--room", room] if room else [])
            + (["--task", task] if task else []) + ["--quiet", text])
    try:
        done = subprocess.run(args, capture_output=True, text=True, timeout=60)
        sent = done.returncode == 0
    except Exception as error:                                         # noqa: BLE001
        say_line("  could not tell anybody: %s" % str(error)[:120])
        sent = False
    if sent and kind and state is not None:
        state["told"][kind] = time.time()
    return sent


DEAD_SINCE_KEY = "zero_eligible_since"     # the dispatcher's state: when a pass first found no eligible task while open ones existed
DEAD_NOT_COUNTED = ("own_repo",)           # open tasks no pass may ever dispatch (this rig's own repository): they never make a queue look alive or dead


DEAD_TOLD_KEY = "dead_queue"               # `tell`'s kind for the notice, and its key in the dispatcher state's `told`: dropped when the episode ends


def dead_queue(state, now, open_tasks, eligible, held, hours, min_open=0):
    """`None`, or `{since, hours, open, top}` once no pass has found an eligible task for `hours` while open tasks exist (owner, 2026-11-20: 0 of 235 eligible
    for hours, and nobody was told). `held` is this pass's groups of refused tasks (`{project, code, count}`); a group whose code is in `DEAD_NOT_COUNTED`
    is not an open task here. Keeps `DEAD_SINCE_KEY` in `state`: set by the first such pass, dropped by a pass with an eligible task or with nothing open.
    `min_open` (setting `dispatch.dead_queue_min_open`): a queue of at most this many open tasks is not dead, it is just short. The end of an episode also
    forgets the notice told for it (`DEAD_TOLD_KEY`), so the caller tells once per episode, not once per `hours` (owner, 2026-11-21).
    `top`: the four biggest reasons, `[(code, project or "", count)]` (the project named when a reason sits in one project). `hours` 0: off."""
    counted = int(open_tasks) - sum(int(g.get("count") or 0) for g in held or [] if str(g.get("code") or "") in DEAD_NOT_COUNTED)
    if counted <= 0 or counted <= int(min_open) or int(eligible) > 0:
        state.pop(DEAD_SINCE_KEY, None)
        (state.get("told") or {}).pop(DEAD_TOLD_KEY, None)
        return None
    since = float(state.setdefault(DEAD_SINCE_KEY, float(now)))
    age = (float(now) - since) / 3600.0
    if float(hours) <= 0 or age < float(hours):
        return None
    by_code = {}
    for group in held or []:
        code = str(group.get("code") or group.get("category") or "other")
        if code in DEAD_NOT_COUNTED:
            continue
        entry = by_code.setdefault(code, {"count": 0, "projects": set()})
        entry["count"] += int(group.get("count") or 0)
        entry["projects"].add(str(group.get("project") or ""))
    top = sorted(((code, next(iter(e["projects"])) if len(e["projects"]) == 1 else "", e["count"]) for code, e in by_code.items()),
                 key=lambda item: (-item[2], item[0]))[:4]
    return {"since": since, "hours": round(age, 1), "open": counted, "top": top}


def dead_queue_line(dead):
    """The one line of a dead queue (`dead_queue`), for the journal, the notice and rig-health-daily (which looks for its `dead queue:` start)."""
    return "dead queue: 0 of %d open task(s) eligible for %.1f h - %s" % (dead["open"], dead["hours"], ", ".join(
        "%s%s %d" % (code, (" " + project) if project else "", count) for code, project, count in dead["top"]) or "no reason recorded")


def note_verdict(project, task, category, code=""):
    """Keep this pass's verdict on one open task for `last.json` `verdicts` (`"project/task": [category, code]`): `eligible`, or the category of the hold or refusal (`held`, `audit`, `other`) with its code. The state model reads the map whole."""
    _LAST.setdefault("verdicts", {})["%s/%s" % (project, task)] = [category, code]


def hold_task(project, task, why, code=""):
    """The panel's held list names `why` as the reason (its code, or the one `HOLD_CODES` finds in it); the task leaves this pass's eligible list."""
    say_line("  %s/%s: held - %s" % (project, task, why))
    _LAST.setdefault("held", []).append({"project": project, "why": why[:160], "category": "other", "code": code or hold_code(why),
                                         "count": 1, "tasks": [task]})
    _LAST["eligible"] = [e for e in _LAST.get("eligible") or [] if e.get("task") != task]


__all__ = ['DEAD_NOT_COUNTED', 'DEAD_TOLD_KEY', 'DEAD_SINCE_KEY', 'HOLD_CODES', 'REFUSAL_CODES', 'SKIP_TABLE_EVERY_S', '_LAST', 'dead_queue', 'dead_queue_line', 'hold_code', 'hold_task', 'note_decision', 'note_verdict', 'say_line', 'skip_table_due', 'skip_table_signature', 'tell']
