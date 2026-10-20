#!/usr/bin/env python3
"""Regression tests for three review-panel defects the operator saw live 2026-09-27 ~11:55 UTC
(docs/TASKS/evidence/rig-panel-2026-09-27-each-task-says-who-acts-next/) - a hand-over predecessor
splitting into a second card, a folded task reading a legacy attempt's status, and English reason
text under the Ukrainian panel.

Imports `devtools-stacks/host-scripts/review-server` directly (it is plain Python despite the
extensionless name) rather than re-implementing its logic, so a regression here means the actual
deployed functions, not a copy of them, would have caught the same bug.

Run: `python3 tests/test_review_server_folding.py` from the repo root. No network access and no
live room is touched - every function under test is a pure classifier over plain dicts.
"""
import importlib.util
import os
import sys
from importlib.machinery import SourceFileLoader

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER_PATH = os.path.join(ROOT, "devtools-stacks", "host-scripts", "review-server")

# `review-server` carries no `.py` suffix, so `spec_from_file_location()` cannot guess a loader for
# it on its own - named explicitly instead (`importlib.util.spec_from_loader`).
loader = SourceFileLoader("review_server_under_test", SERVER_PATH)
spec = importlib.util.spec_from_loader(loader.name, loader)
review_server = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = review_server
loader.exec_module(review_server)

failures = []
total = [0]


def check(name, cond):
    total[0] += 1
    print("[%s] %s" % ("ok" if cond else "FAIL", name))
    if not cond:
        failures.append(name)


# --- Defect 1 (rig-panel-2026-09-27-a-handover-heir-shows-as-two-items): a hand-over predecessor
# must fold into its heir's item, whatever either room's own state, and whichever of the two
# `tasks()`'s primary loop happens to meet first. Measured live: pie-js-18, predecessor ea78bf37
# (paused - and, because writing `handed_over` back onto its own goal record touches that file's
# mtime, read as *more recently updated* than the heir it handed off to) and heir 61d5eee1
# (`inherit_of` ea78bf37, "рев'ю не прийняло після 2 кіл").
predecessor = {"cid": "ea78bf37", "kind": "task", "inherit_of": "", "children": []}
heir = {"cid": "61d5eee1", "kind": "task", "inherit_of": "ea78bf37", "children": []}

check("heir becomes the card when the predecessor is met first (the paused-but-newer case)",
      review_server.fold_continuation(predecessor, heir) == "item")
check("predecessor folds into the heir's card when the heir is met first",
      review_server.fold_continuation(heir, predecessor) == "parent")
check("two rooms with no hand-over relation are left to the caller's own rule",
      review_server.fold_continuation({"cid": "a", "kind": "task", "inherit_of": ""},
                                       {"cid": "b", "kind": "task", "inherit_of": ""}) == "")


# --- Defect 2 (rig-panel-2026-09-27-a-folded-item-reads-the-wrong-attempts-status): a folded
# item's status must come from the task's recommended attempt, never from whichever room the canvas
# happened to answer with last. Measured live: pie-js-15, 902c23b8 (recommended attempt - a healthy
# tree beats 0c6429f5's broken one in `pick_recommended_attempt()`'s own rule) overwritten by
# 0c6429f5 ("рев'ю просить правки", legacy, its own worktree broken) because it sorted after it in
# the canvas's own conversation list.
recommended_row = {"cid": "902c23b8", "status": "", "review_verdict": "changes"}
legacy_row = {"cid": "0c6429f5", "status": "paused", "review_verdict": "changes"}
rooms_by_cid = {"902c23b8": recommended_row, "0c6429f5": legacy_row}

check("the recommended attempt's own room wins when it is among the ones seen",
      review_server.pick_task_room(rooms_by_cid, "902c23b8") is recommended_row)
check("the pre-existing last-write-wins fallback is untouched when no recommendation is known",
      review_server.pick_task_room(rooms_by_cid, "") is None)
check("the fallback is also untouched when the recommended attempt was not itself seen this pass",
      review_server.pick_task_room(rooms_by_cid, "deadbeef") is None)


# --- Defect 3 (rig-panel-2026-09-27-english-reason-strings-in-the-uk-panel): no English reason
# text under the Ukrainian panel. Measured live: pie-js-18's card read "the canvas says it is
# paused" on a page titled "рев'ю змін" - `room_verdict()` (this file, /dash's own English `why`)
# leaking straight into `reason_of()`'s output for every "working" card.
paused_text, paused_key, _paused_params = review_server.working_reason({"status": "paused"})
check("a paused room's reason is Ukrainian, not room_verdict()'s English",
      "canvas" not in paused_text.lower())
check("a paused room's reason carries the translation key the panel's 'EN' toggle needs",
      paused_key == "reasonPaused")

running_text, running_key, running_params = review_server.working_reason({"status": "running"})
check("a running room's reason is Ukrainian, not room_verdict()'s English",
      "canvas" not in running_text.lower())
check("a running room's reason carries its key and status param",
      running_key == "reasonAlive" and running_params.get("status") == "running")

gaveup_text, gaveup_key, _gaveup_params = review_server.working_reason(
    {"status": "idle", "held_gave_up": True, "held_limit": 3, "held_max_age_h": 6})
check("the held-gave-up variant is also Ukrainian", "canvas" not in gaveup_text.lower())
check("the held-gave-up variant carries its own translation key", gaveup_key == "reasonAliveGaveUp")

# A diagnostic failure message (the agent's or build tool's own words) is deliberately left as-is -
# not UI copy this panel authors - `working_reason()` returns no key for it.
diag_text, diag_key, _diag_params = review_server.working_reason(
    {"status": "stuck", "fail_code": "BuildError", "fail_detail": "something broke"})
check("a raw diagnostic message passes through untranslated (it is not authored UI copy)",
      diag_key == "" and diag_text.startswith("BuildError"))

# The reasons `working_reason()` hands back were worded by the old review list's own dictionary. That page is the task
# page's Review section now and names no room reason; the keys stay in `/api/tasks`, which the bridge's sweeps read.

if failures:
    print("\n%d of %d check(s) failed: %s" % (len(failures), total[0], ", ".join(failures)))
    sys.exit(1)
print("\nAll %d checks passed." % total[0])
