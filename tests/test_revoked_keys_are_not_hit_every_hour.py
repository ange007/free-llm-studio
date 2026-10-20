"""rig-host-2026-10-03-revoked-room-keys-are-used-by-reading-finished-rooms-again-every-hour.

Measured 2026-10-03: the gateway (104) logged thousands of `Invalid proxy server token` with no model, all
`GET /v1/model/info` from 109, all from the canvas SDK loading a stored conversation whose room key was revoked.
Two causes on the host: canvas-watch restarted the canvas every 15 minutes (see
test_canvas_watch_restart_loop_after_a_restart) and room-failures re-read ~44 finished rooms every hour, because
its "seen" mark flipped between `finished` (its own canvas list) and `gone` (room-outcome-audit's limit=30 list).
The no-model rows also read as "(no model recorded)" in model-refusals.
"""

import conftest

HOST = conftest.REPO_ROOT + "/devtools-stacks/host-scripts/room-failures"
REFUSALS = conftest.REPO_ROOT + "/core/litellm/model-refusals"


def test_one_mark_for_a_room_whether_it_is_listed_as_finished_or_gone():
    mod = conftest._load_module_from_path(HOST, "room_failures_mark", {})
    goal = {"merged": True, "outcome": "done"}
    assert mod.fingerprint(goal, "finished") == mod.fingerprint(goal, "gone")


def test_a_real_status_change_still_changes_the_mark():
    mod = conftest._load_module_from_path(HOST, "room_failures_mark2", {})
    goal = {"outcome": "done"}
    assert mod.fingerprint(goal, "error") != mod.fingerprint(goal, "finished")
    assert mod.fingerprint({"outcome": "done"}, "finished") != mod.fingerprint({"outcome": "failed"}, "finished")


def test_model_refusals_ignores_rows_with_no_model():
    with open(REFUSALS, encoding="utf-8") as handle:
        text = handle.read()
    sql = text.split('SQL = """', 1)[1].split('"""', 1)[0]
    assert "coalesce(model, '') <> ''" in sql
    assert sql.index("coalesce(model, '') <> ''") < sql.index("GROUP BY")
