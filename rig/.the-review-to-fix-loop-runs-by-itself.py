#!/usr/bin/env python3
"""A `changes` verdict with findings runs the fix loop by itself, bounded to two rounds.

Measurement (docs/research/2026-09-27-why-rooms-do-not-finish.md): the review gate is the single
biggest reason rooms never reach merged - 8 of 15 finished rooms in the sample (53%) are stuck only on
it, every one with `merge_why` "рев'ю просило правки ... і схвалення не давало" or "рев'ю завершилось
без вердикту". The card that follows a `changes` verdict already offers "віддати дефекти задачі" (the
`fix` card action, `rvfix:`/`card_act(cid, "fix", ...)`) - it just sits there, because pressing it is a
person's job and nobody comes back to the card. Traced end to end for dd27b3bd, decbf9ea, 0c6429f5 and
ea78bf37 in the research file: `deliver_review()` -> `take_reviews()` -> `set_goal(..., iterations=30)`
is real, working code with one missing caller for the common case - a verdict that already told us
in the same breath.

Change (docs/TASKS/proposed/rig-panel-2026-09-26-...): when `collect_reviewer_verdicts()` reads a
`changes` verdict that carries findings, it now runs exactly the code the `fix` button runs - by
itself, no card, no click - bounded to `AUTO_FIX_ROUNDS_MAX` (2) automatic rounds, counted in the
task's own goal record (`auto_fix_rounds`). A verdict with no findings, an empty review, or one that
never reached a verdict (`no_verdict`) is unaffected - only `changes` with real findings loops. After
the budget is spent the normal verdict card goes out, naming that plainly. The loop itself is bound to
the per-project policy the companion review-server patch introduces (`rig-panel-2026-09-26-...md`,
"the level 'off' means no loop") - every project starts at "auto-review", which keeps this loop on by
default, exactly as the task asks.

In passing: `row.get("review_note")` is read by the `fix` action, by `rvfix:`'s own dead duplicate
branch and by `resend_card()`, and is never written anywhere in this file - the field is permanently
empty, so the *manual* fix button already hands the room an empty string today. `review_fix_note()`
below is the one place that composes real content (the structured findings, formatted, with the
reviewer's own words in front of them when there are any) and both the manual `fix` action and this
automatic loop now go through it - otherwise the acceptance line ("the findings in its message") would
be false for the automatic path while staying true only by accident for the manual one.

Run on devtools as root: python3 this.py [/opt/stacks/oh-telegram/bridge.py]

The target is a single-file bind mount into a running container (see this task's own instructions) -
written in place with a truncate-and-rewrite, never replaced by a new inode. Restart with
`docker restart oh-telegram` and check `docker logs --since 2m oh-telegram`.
"""
import ast
import hashlib
import os
import sys

PATH = sys.argv[1] if len(sys.argv) > 1 else "/opt/stacks/oh-telegram/bridge.py"
BAK = PATH + ".bak-the-review-to-fix-loop-runs-by-itself"
MARK = "the-review-to-fix-loop-runs-by-itself"

ANCHOR_1 = '''def collect_reviewer_verdicts():
    """Turn a finished reviewer's verdict into the task's own card, and retire the reviewer.'''

NEW_FUNCS = '''# the-review-to-fix-loop-runs-by-itself: the per-project switch from rig-panel-2026-09-26. Stored on
# devtools beside review-server's other panel settings and mirrored into this container's own /data,
# the same way `panel-settings.json` already is (see `gate_settings()` above) - never read from a
# project's own tree, so a room cannot grant its own project the loop, let alone auto-merge.
GATE_PROJECT_POLICY = os.environ.get("GATE_PROJECT_POLICY", os.path.join(GATE_DIR, "project-policy.json"))
PROJECT_POLICY_LEVELS = ("off", "auto-review", "auto-merge")
PROJECT_POLICY_DEFAULT = "auto-review"
_PROJECT_POLICY = {"stamp": None, "data": {}}


def project_policy_all():
    """Every project's own level, as last mirrored into /data - re-read only when the file changed."""
    try:
        stamp = os.stat(GATE_PROJECT_POLICY).st_mtime
    except OSError:
        return {}
    if _PROJECT_POLICY["stamp"] != stamp:
        try:
            with open(GATE_PROJECT_POLICY, encoding="utf-8") as fh:
                found = json.load(fh)
            _PROJECT_POLICY["data"] = found if isinstance(found, dict) else {}
            _PROJECT_POLICY["stamp"] = stamp
        except Exception:                                        # noqa: BLE001 - half-written: keep the last
            return _PROJECT_POLICY["data"]
    return _PROJECT_POLICY["data"]


def project_policy(projects):
    """A room's own level: the strictest (most cautious) of its projects', "auto-review" where none is set.

    A room touching two projects is only as automatic as the more cautious one names it - "off" on
    either project means no loop and no automatic merge for the room, not a majority vote between them.
    Seeding the running minimum with the default itself (rather than with the first project's own
    level) meant a lone project explicitly turned up to "auto-merge" could never beat the "auto-review"
    it started at - "auto-merge" sorts *after* "auto-review", so the comparison never fired and every
    room read back "auto-review" regardless of what the panel actually stored. Measured live
    (rig-panel-2026-09-26 proof): `project_policy_all()` correctly held `{"...": "auto-merge"}` while
    `project_policy()` on that same project still answered "auto-review".
    """
    all_levels = project_policy_all()
    order = {name: i for i, name in enumerate(PROJECT_POLICY_LEVELS)}
    level = None
    for project in (projects or []):
        entry = all_levels.get(project)
        got = entry.get("level") if isinstance(entry, dict) else entry
        got = got if got in order else PROJECT_POLICY_DEFAULT
        if level is None or order[got] < order[level]:
            level = got
    return level if level is not None else PROJECT_POLICY_DEFAULT


AUTO_FIX_ROUNDS_MAX = int(os.environ.get("AUTO_FIX_ROUNDS_MAX", "2"))


def review_fix_note(row, extra_text=None):
    """The text handed to a room for "fix": its structured findings, formatted, with the reviewer's own
    words in front of them where those say more than the list already does.

    `row.get("review_note")` (what the `fix` button used to send verbatim) is never written anywhere in
    this file - only `review_findings`, parsed from the verdict tool call, ever carries real content.
    Falling back to it silently sent an empty string; this is the one place that composes what actually
    goes to the room, for the manual button and the automatic loop alike.
    """
    findings = findings_text(row.get("review_findings") or [])
    prefix = strip_machine_blocks(str(extra_text if extra_text is not None
                                       else row.get("review_note") or "")).strip()
    if findings and prefix and findings not in prefix:
        return prefix + NL + NL + findings
    return findings or prefix or (
        "Рев'ю попросило правок (кіл: %s), але не лишило ні знахідок, ні тексту в записі."
        % (row.get("review_rounds") or "?"))


def auto_fix_round(parent, prow=None, spoken=None):
    """Run the fix loop once, exactly as the verdict card's own "fix" button would (`card_act`'s `fix`).

    Returns True when it ran. False for any reason the room still gets the normal card instead: the
    project's level is "off", the round budget (`AUTO_FIX_ROUNDS_MAX`) is already spent, there is no
    branch to hand anything to, or the hand-off itself failed.
    """
    prow = prow if prow is not None else (recall_goal(parent) or {})
    if project_policy(row_projects(prow)) == "off":
        return False
    rounds = int(prow.get("auto_fix_rounds") or 0)
    if rounds >= AUTO_FIX_ROUNDS_MAX:
        return False
    branch = prow.get("branch")
    if not branch:
        return False
    note = review_fix_note(prow, spoken)
    if not deliver_review(parent, branch, note):
        return False
    fresh = recall_goal(parent) or prow
    fresh["auto_fix_rounds"] = rounds + 1
    save_goal(parent, fresh)
    card_note(parent, "Рев'ю просить правок (автоматичний раунд %d/%d) - віддав знахідки задачі сама, "
                       "без картки; вона вже працює над ними, і новий рев'ювер прочитає наступний коміт."
                       % (rounds + 1, AUTO_FIX_ROUNDS_MAX))
    log("рев'ю:", "%s: автоматичний раунд правок %d/%d" % (str(parent)[:8], rounds + 1, AUTO_FIX_ROUNDS_MAX))
    return True


''' + ANCHOR_1

ANCHOR_2 = '''        if judged and verdict in (VERDICT_CHANGES, VERDICT_DIAGNOSIS):
            prow["review_head"] = judged
        elif judged and verdict == VERDICT_NONE:
            void = int(prow.get("review_void") or 0) + 1
            prow["review_void"] = void
            if void >= 2:
                prow["review_head"] = judged
                prow["review_stop"] = judged
        save_goal(parent, prow)
        # rig-panel-34 (c): a verdict is half of the gate, and this is the moment it becomes known.
        # Published rather than only stored, so the panel can act on the same answer this file gives.
        try:
            publish_merge_gate(parent)
        except Exception as e:                                    # noqa: BLE001
            log("ворота:", "не опублікував: %s" % str(e)[:100])
        # a-no-verdict-review-sends-no-card: a reader that said nothing is followed by one more on the
        # same head; a card now would ask the owner about a review that has not happened (f148b92e got
        # two cards in 75 s). The card waits for that reader, or for the rule to stop new ones.
        if verdict == VERDICT_NONE and not prow.get("review_stop"):
            log("рев'ю:", "%s: рев'ювер %s скінчив без вердикту - картки не шлю, на цю голову піде "
                          "ще один читач" % (str(parent)[:8], str(rcid)[:8]))
        else:
            try:
                say_verdict(parent, row.get("branch") or prow.get("branch") or "", verdict, spoken)
            except Exception as e:                                # noqa: BLE001
                log("рев'ю:", "вердикт не показав: %s" % str(e)[:100])
        row["verdict_taken"] = True'''

NEW_2 = '''        if judged and verdict in (VERDICT_CHANGES, VERDICT_DIAGNOSIS):
            prow["review_head"] = judged
        elif judged and verdict == VERDICT_NONE:
            void = int(prow.get("review_void") or 0) + 1
            prow["review_void"] = void
            if void >= 2:
                prow["review_head"] = judged
                prow["review_stop"] = judged
        save_goal(parent, prow)
        # rig-panel-34 (c): a verdict is half of the gate, and this is the moment it becomes known.
        # Published rather than only stored, so the panel can act on the same answer this file gives.
        try:
            publish_merge_gate(parent)
        except Exception as e:                                    # noqa: BLE001
            log("ворота:", "не опублікував: %s" % str(e)[:100])
        # the-review-to-fix-loop-runs-by-itself: the biggest measured reason rooms never finish (8/15
        # in the 2026-09-27 sample) is a `changes` verdict, with real findings, that nobody presses
        # "fix" on. A project not switched to "off" hands the findings to the room itself, the same
        # path the card's own button runs - bounded so a reviewer that never approves cannot spend a
        # room's whole run on rounds nobody asked for.
        auto_ran = False
        if verdict == VERDICT_CHANGES and prow.get("review_findings"):
            auto_ran = auto_fix_round(parent, prow, spoken)
        # a-no-verdict-review-sends-no-card: a reader that said nothing is followed by one more on the
        # same head; a card now would ask the owner about a review that has not happened (f148b92e got
        # two cards in 75 s). The card waits for that reader, or for the rule to stop new ones.
        if auto_ran:
            pass
        elif verdict == VERDICT_NONE and not prow.get("review_stop"):
            log("рев'ю:", "%s: рев'ювер %s скінчив без вердикту - картки не шлю, на цю голову піде "
                          "ще один читач" % (str(parent)[:8], str(rcid)[:8]))
        else:
            spoken_final = spoken
            if verdict == VERDICT_CHANGES and prow.get("review_findings") \\
                    and project_policy(row_projects(prow)) != "off":
                fresh_parent = recall_goal(parent) or prow
                if int(fresh_parent.get("auto_fix_rounds") or 0) >= AUTO_FIX_ROUNDS_MAX:
                    spoken_final = (str(spoken or "").rstrip() + NL + NL +
                                    "%d автоматичні раунди правок рев'ювера не задовольнили - рішення "
                                    "тепер за тобою." % AUTO_FIX_ROUNDS_MAX)
            try:
                say_verdict(parent, row.get("branch") or prow.get("branch") or "", verdict, spoken_final)
            except Exception as e:                                # noqa: BLE001
                log("рев'ю:", "вердикт не показав: %s" % str(e)[:100])
        row["verdict_taken"] = True'''

ANCHOR_3 = '''    elif action == "fix":
        deliver_review(cid, branch, str(row.get("review_note") or ""))
        text = ("Віддав дефекти задачі. Вона працює над ними, і коли гілка зміниться - рев'ю буде знову '''

NEW_3 = '''    elif action == "fix":
        deliver_review(cid, branch, review_fix_note(row))
        text = ("Віддав дефекти задачі. Вона працює над ними, і коли гілка зміниться - рев'ю буде знову '''

EDITS = [(ANCHOR_1, NEW_FUNCS), (ANCHOR_2, NEW_2), (ANCHOR_3, NEW_3)]


def main():
    text = open(PATH, encoding="utf-8").read()
    if MARK in text:
        print("already installed, nothing to do (md5 %s)" % hashlib.md5(text.encode()).hexdigest()[:8])
        return
    for old, new in EDITS:
        count = text.count(old)
        if count != 1:
            sys.exit("anchor miss (%d matches): %r" % (count, old[:70]))
        text = text.replace(old, new, 1)
    ast.parse(text)
    if not os.path.exists(BAK):
        with open(PATH, encoding="utf-8") as src, open(BAK, "w", encoding="utf-8") as out:
            out.write(src.read())
    # Single-file bind mount: written in place (truncate + rewrite), never replaced by a new inode -
    # `os.replace` here would leave the running container looking at the old one.
    with open(PATH, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    check = open(PATH, encoding="utf-8").read()
    if (check.count(MARK) < 2 or "auto_fix_round(parent, prow, spoken)" not in check
            or "review_fix_note(row)" not in check):
        sys.exit("post-install assertion failed")
    ast.parse(check)
    print("installed, md5 %s" % hashlib.md5(check.encode()).hexdigest()[:8])


if __name__ == "__main__":
    main()
