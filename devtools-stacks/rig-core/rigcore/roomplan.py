"""`rigcore.roomplan` - a strong plan before the first room of a medium or high-complexity task or stage (owner, 2026-10-22).

The scout and the splitter say how big and how complex the work is; for work that is medium by size or by complexity ONE single-shot completion (never an
agent) on a reasoning lane writes a `## Plan` section into the task file before any room opens on it: what changes where, the approach, the edge cases,
how the check proves the acceptance, what could break. It asks over the same context the scout gathers (`scout.gather`: the task file, the outline of
the named files, grep hits, the check, the test command). The worker brief carries the section (`panel.brief.worker_brief`).

After a failed rung - a rejection, a room out of steps - the next room's plan is made again by the same step, given what the failed room left (its
findings, where it stopped): once per rung, counted by `parked.failed_attempts` and kept in the file as `plan_failed`. A plan the rig wrote carries the
stamps `planned:` and `plan_failed:`; a `## Plan` an author wrote has no stamp and is never touched.

Lane names, the client timeout and which complexities plan are data in the scout policy (`plan_lanes`, `plan_timeout_s`, `plan_complexities`); a paid,
last-chance or presiding lane is never asked (`ladder.routable`). When no lane answers the room starts without a plan, and says so. Host-safe like
`scout`: the model is injected (`complete`), the file is committed by the caller together with the lane (`dispatcher.scouting.before_room`).
"""
import re
import time

import rigcore.common.checkplan as _plan
import rigcore.common.ladder as _ladder
import rigcore.common.taxonomy as _taxonomy
import rigcore.common.taskfile as _taskfile
from rigcore import scout as _scout
from rigcore import split as _split

PLAN_CALLER = "rig-autodispatch-plan"
MIN_PLAN_CHARS = 40
PLAN_STAMP, PLAN_FAILED = "planned", "plan_failed"
FAILED_STATUSES = ("unavailable", "empty", "truncated", "uncommitted")      # what a plan step that made no plan says: asked again only after `SPLIT_RETRY_H`
SHORTER = "\n\nYOUR PREVIOUS ANSWER WAS CUT OFF AT THE TOKEN LIMIT. Write the plan again, shorter: at most 250 words, one line per item."

SYSTEM = (
    "You are the planner of ONE software task. A weak coding model will do the work from your plan, with nobody to ask. Read the context and answer "
    "with MARKDOWN only, no fence around the whole answer, at most about 400 words, in exactly these parts, each a short list: "
    "`Changes` (file: the functions or blocks to change or add, and what each one does), `Approach` (the order of the work and why), "
    "`Edge cases`, `Proof` (how the check proves the acceptance: which assertion is red before the work and green after it), "
    "`Risks` (what could break, and what to run to see it). Name only files and symbols that appear in the context; write `unknown` instead of "
    "guessing. Never write the code itself, and never a step that commits, pushes or installs packages."
)


def plan_lanes_of(policy, free=None):
    """The lanes the plan may be asked of, in order: the policy's `plan_lanes` that are routable by name (never last-chance, paid or presiding) and, when
    `free` is given (a callable on a lane: the gateway's own answer that EVERY deployment the lane can reach is free - `ladder.lane_is_free`, or the
    dispatcher's `laneread.lane_is_free`), only those. A lane's name never proves it costs nothing."""
    names = [lane for lane in (_ladder.routable(name) for name in (policy or _scout.DEFAULT_POLICY)["plan_lanes"]) if lane]
    return [lane for lane in names if free is None or free(lane)]


def _int(value):
    try:
        return int(str(value).strip())
    except ValueError:
        return 0


def wanted(root, text, policy, failed):
    """`(yes, why)`: whether the task file needs a plan now. Medium work (by size or by complexity, `scout.work_route_of`) or a complexity of the policy's
    `plan_complexities` plans; low complexity and small work do not. A plan the rig wrote for this many failed rungs (`failed`, `parked.failed_attempts`)
    stands; one for fewer is made again; a `## Plan` of the author's own (no `planned:` stamp) is never touched."""
    policy = policy or _scout.DEFAULT_POLICY
    if not policy.get("plan_enabled"):
        return False, "plans are off in the scout policy"
    if _taxonomy.is_read_only(_taskfile.parse(text)[0] if str(text or "").lstrip().startswith("---") else {}):
        return False, "a read-only task is one report: no plan"
    complexity = _split.clean_complexity(_plan.field(text, "complexity"))
    route, why = _scout.work_route_of(root, text, policy)
    if route != "medium" and complexity not in policy["plan_complexities"]:
        return False, "small work of low or unknown complexity needs no plan"
    reason = why if route == "medium" else "complexity %s" % complexity
    if _taskfile.plan_section(text) and not _plan.field(text, PLAN_STAMP):
        return False, "the task file carries its author's own plan"
    if _taskfile.plan_section(text) and _int(_plan.field(text, PLAN_FAILED)) >= int(failed):
        return False, "planned already for this rung"
    return True, reason


def failure_text(prior, findings, limit=1800):
    """What the previous room left, for the plan that follows it: how it ended, where it stopped, the findings of the review. `prior` is the goal
    record of the task's newest failed room (`parked.newest_rejected`), `findings` its open findings (`parked.carried_findings`). "" when nothing is known."""
    rows = []
    if prior:
        if prior.get("steps_out"):
            mark = prior["steps_out"] if isinstance(prior["steps_out"], dict) else {}
            rows.append("The previous room ran out of its steps without a result (lane %s)." % (mark.get("lane") or "?"))
        elif prior.get("action_budget_cut"):
            cut = prior["action_budget_cut"] if isinstance(prior["action_budget_cut"], dict) else {}
            rows.append(("The previous room was ended at %s actions, short of the %s that merged rooms needed, because it had made no progress for a third of its work and had no green run: the task is too big for one room, or this approach does not work."
                         if cut.get("stalled") else
                         "The previous room was ended at %s actions, over the %s that merged rooms needed, with no green run: the task is too big for one room.") % (cut.get("steps") or "?", cut.get("budget") or "?"))
        elif prior.get("ceiling_cut"):
            rows.append("The previous room was cut by the calls ceiling before it finished.")
        else:
            rows.append("The previous room was rejected by the review.")
        for key, label in (("outcome_note", "Its own last note"), ("test_line", "Its last test run")):
            said = " ".join(str(prior.get(key) or "").split())[:300]
            if said:
                rows.append("%s: %s" % (label, said))
    for item in list(findings or [])[:6]:
        if isinstance(item, dict):
            rows.append("- finding at %s: %s" % (" ".join(str(item.get("where") or item.get("file") or "?").split())[:80],
                                                " ".join(str(item.get("what") or item.get("text") or "").split())[:220]))
    return "\n".join(rows)[:limit]


def messages(task, project, ctx, failure="", max_chars=30000):
    """(system, user): the planner's question over the scout's own context, and - after a failed rung - what that room left."""
    user = _scout.scout_user(task, project, ctx, max_chars)
    if failure:
        user += ("\n\nTHE PREVIOUS ATTEMPT AT THIS TASK FAILED:\n" + failure
                 + "\nWrite the plan so that the next room does not fail the same way: say where the last one went wrong and what it must do instead.")
    return SYSTEM, user


_HEADING = re.compile(r"^#{1,6}[ \t]+(.*)$", re.M)


def plan_text_of(raw, limit=4000):
    """The plan's text out of a model's answer: no fence around it, no heading of its own (`## ` would end the `## Plan` section: a heading is made bold),
    cut at a line break under `limit`. "" when it is too short to be a plan."""
    body = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", str(raw or "").strip())
    body = _HEADING.sub(lambda m: "**%s**" % m.group(1).strip(), body).strip()
    if len(body) > limit:
        body = body[:limit].rsplit("\n", 1)[0].rstrip() + "\n(cut)"
    return body if len(body) >= MIN_PLAN_CHARS else ""


def plan_into(text, plan, failed, lane, date):
    """`text` with the `## Plan` section set and the stamps `planned: <date> (<lane>)` and `plan_failed: <failed rungs>`; None without front matter."""
    return _taskfile.set_fields(_taskfile.with_plan(text, plan), {PLAN_STAMP: "%s (%s)" % (date, lane or "?"), PLAN_FAILED: str(int(failed))})


def run_plan(root, project, task, complete, policy=None, failed=0, failure="", date="", now=None, outline_py=""):
    """Plan one task file. Never raises for a model or IO problem. `status`: `not-found`, `not-wanted`, `unavailable` (no lane answered: the room
    starts without a plan), `empty` (the answer was no plan), `truncated` (cut off by the token limit twice), `planned` - then `text` is the task file with the plan in it, `lane` the lane that
    answered (`complete.used`, set by the completion), `elapsed_s` the time of the one call."""
    policy = policy or _scout.DEFAULT_POLICY
    date = date or time.strftime("%Y-%m-%d", time.gmtime(now))
    res = {"task": task, "project": project, "status": "", "why": "", "text": "", "plan": "", "lane": "", "failed": int(failed), "elapsed_s": 0.0}
    text = _split._read("%s/docs/TASKS/%s.md" % (str(root).rstrip("/"), task))
    if text is None:
        res["status"] = "not-found"
        return res
    ok, why = wanted(root, text, policy, failed)
    res["why"] = why
    if not ok:
        res["status"] = "not-wanted"
        return res
    started = time.time()
    system, user = messages(task, project, _scout.gather(root, project, task, text, policy, outline_py), failure, policy["context_chars"])
    try:
        raw = complete(system, user)
        if getattr(raw, "finish", "") == "length":                                  # cut off by the token limit: a half plan is no plan - once more, shorter
            raw = complete(system, user + SHORTER)
            if getattr(raw, "finish", "") == "length":
                res["status"], res["why"] = "truncated", "the answer was cut off by the token limit twice"
                res["elapsed_s"] = round(time.time() - started, 1)
                return res
    except Exception as exc:                                                       # noqa: BLE001 - the room starts without a plan
        res["status"], res["why"] = "unavailable", "no plan lane answered: %s" % str(exc)[:160]
        res["elapsed_s"] = round(time.time() - started, 1)
        return res
    res["elapsed_s"] = round(time.time() - started, 1)
    res["lane"] = str(getattr(complete, "used", "") or "")
    res["plan"] = plan_text_of(raw, int(policy["plan_max_chars"]))
    if not res["plan"]:
        res["status"], res["why"] = "empty", "the answer was no plan"
        return res
    changed = plan_into(text, res["plan"], failed, res["lane"], date)
    if changed is None:
        res["status"], res["why"] = "not-found", "the task file has no front matter"
        return res
    res["status"], res["text"] = "planned", changed
    return res


__all__ = ["MIN_PLAN_CHARS", "PLAN_CALLER", "PLAN_FAILED", "PLAN_STAMP", "FAILED_STATUSES", "SHORTER", "SYSTEM", "plan_into", "plan_text_of", "failure_text", "plan_lanes_of", "messages", "run_plan", "wanted"]
