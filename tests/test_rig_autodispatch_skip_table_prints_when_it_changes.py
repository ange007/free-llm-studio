"""rig-host-2026-10-03-rig-autodispatch-prints-its-whole-skip-table-every-three-minutes.

Measured: ~25 lines a pass every 3 minutes, 36k journal lines in 3 days, nearly all the per-task "not eligible"
table, identical pass after pass. It is now printed when it changed or once an hour; what ticks by itself (an age,
the order of a room list) is not a change. The dispatch logic is untouched.
"""
import conftest

PATH = conftest.REPO_ROOT + "/devtools-stacks/host-scripts/rig-autodispatch"

TABLE = [
    "  components/pie-js            20 task(s) skipped: room(s) de9f914d, 0877cd56, dc8598cc working there (limit 2)",
    "  components/poster-gen        poster-gen-01  dispatched 13.9 h ago (cool-off 24 h) - a machine does not re-send",
    "  kontrl                       kontrl-e2e-61  a room has already worked it (told as c0c54265)",
]


def _mod():
    return conftest._load_module_from_path(PATH, "rig_autodispatch_skip", {})


def test_first_pass_prints_and_an_identical_pass_does_not():
    mod = _mod()
    state = {}
    assert mod.skip_table_due(state, TABLE, now=1000.0) is True
    assert mod.skip_table_due(state, TABLE, now=1180.0) is False


def test_an_age_ticking_and_a_reordered_room_list_are_not_a_change():
    mod = _mod()
    state = {}
    assert mod.skip_table_due(state, TABLE, now=1000.0) is True
    ticked = [TABLE[0].replace("de9f914d, 0877cd56, dc8598cc", "0877cd56, dc8598cc, de9f914d"),
              TABLE[1].replace("13.9 h", "14.0 h"), TABLE[2]]
    assert mod.skip_table_due(state, ticked, now=1180.0) is False


def test_a_new_skip_prints_again():
    mod = _mod()
    state = {}
    mod.skip_table_due(state, TABLE, now=1000.0)
    assert mod.skip_table_due(state, TABLE + ["  vicus   4 task(s) skipped: room 69f6fdf6 ended in error"], now=1180.0)


def test_an_unchanged_table_prints_once_an_hour():
    mod = _mod()
    state = {}
    mod.skip_table_due(state, TABLE, now=1000.0)
    assert mod.skip_table_due(state, TABLE, now=1000.0 + 3599) is False
    assert mod.skip_table_due(state, TABLE, now=1000.0 + 3601) is True


def test_a_dry_run_by_hand_always_prints_and_leaves_the_mark_alone():
    mod = _mod()
    state = {}
    assert mod.skip_table_due(state, TABLE, now=1000.0, force=True) is True
    assert "skip_table" not in state
