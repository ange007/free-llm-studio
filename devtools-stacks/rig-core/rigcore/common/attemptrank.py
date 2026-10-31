"""`rigcore.common.attemptrank` - which attempt of a task is its current one: THE ranking the panel's task cards (`panel.taskrows`), the dispatcher's
branch choice (`panel.worktrees`), the fix sweep (`admission.fix_round_startable`) and the state model's holder (`state.roles.recommend`) all read. (`common.attempts` is another question: what to do after rooms were rejected.)
Pure. An attempt is a dict with `execution_status`, `test_green`, `merge_ok`, `reviewed`, `review_verdict`, `tree_why`/`isolated`, `updated`, `ahead`,
`started` and `active` (epochs); a missing field reads as unknown.

It lived in `panel.taskrows`, and the state model kept its own copy of the order, which drifted: the copy had no `replaced_by_newer` (2026-10-26)
and no tree health, and the rig-state shadow showed the two naming different attempts of efi-a11y-...-s2 for a day.
"""
import rigcore.common.places as _places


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
    return any(other is not card and float(other.get("started") or 0) > last and not dead_attempt(other) for other in group)


def dead_attempt(card):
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
        return (0 if dead_attempt(card) else 1,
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


def is_current(cid, current):
    """True when room `cid` is its task's current attempt `current` (`pick_recommended_attempt`'s pick, a whole id or its first 8
    characters), or when nothing names one. THE comparison the decide door (`admission.not_current_attempt`) and every card and page that
    offers an action on a room (`panel.inbox`, `panel.taskpage`) make, so a card never offers what the door refuses (2026-10-31: the
    owner's fix was refused 8 times on rooms the cards named)."""
    current, cid = str(current or "").replace("-", ""), str(cid or "").replace("-", "")
    return not current or bool(cid) and cid[:8] == current[:8]


__all__ = ['tree_health', 'started_of', 'replaced_by_newer', 'dead_attempt', 'pick_recommended_attempt', 'is_current']
