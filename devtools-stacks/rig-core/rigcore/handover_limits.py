"""`rigcore.handover_limits` - the limits read from the merged rooms of a class: the class of a room, its action budget, stretch limit, no-change rungs and fresh budget (moved out of handover.py, statements unchanged)."""
import math
import time
from rigcore import common as _common
import rigcore.common.actionbudget as _actions
import rigcore.common.teststretch as _stretch
import rigcore.common.config as _config
from rigcore import lanes as _lanes
from rigcore import records as _records


BY_CLASS_SETTING = "lifecycle.budget_by_class"


def _by_class():
    """True while the budgets are read from the merged rooms of the room's own class (setting `lifecycle.budget_by_class`, default on); off pools them."""
    try:
        import rigcore.common.settings as _settings
        return bool(_settings.get(BY_CLASS_SETTING))
    except Exception:                                            # noqa: BLE001 - the default is per class
        return True


def room_class(cid, row):
    """The class whose merged rooms a task room's budgets are read from (`actionbudget.CLASSES`: whole, stage, deeper), or None - pooled - with the setting
    `lifecycle.budget_by_class` off. The cut depth of its task (`lanes.task_cut_depth`, read where the tree is) is stamped once on its record
    (`actionbudget.DEPTH_KEY`): the samples of later rooms read it, and this room reads no task file again."""
    if not _by_class():
        return None
    row = row or {}
    depth = row.get(_actions.DEPTH_KEY)
    if isinstance(depth, bool) or not isinstance(depth, int):
        try:
            depth = int(_lanes.task_cut_depth(row))
        except Exception:                                        # noqa: BLE001 - unread: the id's marks say it, nothing is stamped
            return _actions.goal_row_class(row)
        if cid:
            _records.update_goal(cid, lambda fresh: fresh.update({_actions.DEPTH_KEY: depth}) or fresh, light=True)
    return _actions.class_of_depth(depth)


def _class_samples(key, cls):
    """The `key` stamps of the merged, not heir-assisted rooms of the last `ACTION_BUDGET_DAYS` days, of class `cls` (None: all of them)."""
    return _actions.samples(list(_records.iter_goals()), time.time(), _config.ACTION_BUDGET_DAYS, key, cls=cls)


CLASS_FLOOR_SETTING = "lifecycle.budget_floor_%s"    # per class (`actionbudget.CLASSES`): the rank of the pooled merged rooms that is the class's least budget


def class_floor(cls):
    """The least action budget of a room of class `cls` (owner, 2026-11-20): `ACTION_BUDGET_FLOOR`, raised to the rank `lifecycle.budget_floor_<cls>` (+
    `ACTION_BUDGET_MARGIN`) of the merged rooms of EVERY class (`actionbudget.pooled_floor`) - the class's own reading can raise its budget, never take it
    under the pooled one. None (pooled anyway) or a setting of 0: `ACTION_BUDGET_FLOOR` alone."""
    floor = int(_config.ACTION_BUDGET_FLOOR)
    if not cls:
        return floor
    try:
        percent = _setting_int(CLASS_FLOOR_SETTING % cls)
    except Exception:                                            # noqa: BLE001 - an unknown class or an unread store: the fixed floor
        return floor
    return _actions.pooled_floor(_class_samples(_actions.KEY, None), percent, floor, _config.ACTION_BUDGET_MIN_ROOMS, _config.ACTION_BUDGET_MARGIN)


def action_budget(cls=None):
    """The actions a task room of class `cls` may take (`common.actionbudget`; `room_class`, None pools every class): the rank `ACTION_BUDGET_PERCENT` of the merged,
    not heir-assisted rooms of that class of the last `ACTION_BUDGET_DAYS` days, between `class_floor(cls)` (`ACTION_BUDGET_FLOOR`, raised to the pooled rank the
    owner set for the class) and the step limit; the step limit while fewer than `ACTION_BUDGET_MIN_ROOMS` of that class say it. Re-read at most every ten minutes."""
    def derive():
        return _actions.budget(_class_samples(_actions.KEY, cls), _config.ACTION_BUDGET_PERCENT, class_floor(cls), _config.TASK_ITERATIONS,
                               _config.ACTION_BUDGET_MIN_ROOMS, _config.ACTION_BUDGET_MARGIN)
    return _common.cached("action-budget:%s" % (cls or "all"), 600, derive)


def stretch_limit(cls=None):
    """The actions a task room of class `cls` may take after an edit before it is asked to run its check (`common.teststretch`): the same reading as
    `action_budget` - the `ACTION_BUDGET_PERCENT`-th rank over the merged, not heir-assisted rooms of that class of the last `ACTION_BUDGET_DAYS` days, of their
    longest such stretch (the goal record's `test_stretch`) - with no floor and no margin; the step limit while fewer than `ACTION_BUDGET_MIN_ROOMS` rooms say
    it, so a rig with no data nudges no one."""
    def derive():
        return _actions.budget(_class_samples(_stretch.KEY, cls), _config.ACTION_BUDGET_PERCENT, 0, _config.TASK_ITERATIONS, _config.ACTION_BUDGET_MIN_ROOMS)
    return _common.cached("test-stretch-limit:%s" % (cls or "all"), 600, derive)


NO_CHANGE_FLOOR_SETTING = "lifecycle.no_change_floor_calls"


NO_CHANGE_CEILING_SETTING = "lifecycle.no_change_ceiling_calls"


FRESH_PERCENT_SETTING = "lifecycle.switch_fresh_percent"


FRESH_FLOOR_SETTING = "lifecycle.switch_fresh_floor_calls"


FRESH_CEILING_SETTING = "lifecycle.switch_fresh_ceiling_calls"


def _setting_int(key):
    """An owner setting as an int; its registry default when the store cannot be read (`common.settings.get` gives the default for a missing store)."""
    import rigcore.common.settings as _settings
    try:
        return int(_settings.get(key))
    except Exception:                                            # noqa: BLE001 - the registry's own default
        return int(_settings.BY_KEY[key].default)


def _clamp(value, floor, ceiling):
    """`value` within [`floor`, `ceiling`]; a floor above the ceiling loses to it (as `actionbudget.budget`)."""
    return int(min(int(ceiling), max(int(floor), int(value))))


def no_change_limit(cls=None):
    """The calls a task room of class `cls` (`room_class`; None pools every class) may take with no changed file of its tree before the commit guard's second rung
    moves it up its ladder (`switch_before_end`), and the second time ends it (owner, 2026-11-20: from data, like `action_budget`): the `ACTION_BUDGET_PERCENT`-th
    rank, plus `ACTION_BUDGET_MARGIN`, of the calls the merged, not heir-assisted rooms of that class of the last `ACTION_BUDGET_DAYS` days took before their FIRST
    changed file (`actionbudget.FIRST_CHANGE_KEY`), held between the settings `lifecycle.no_change_floor_calls` and `lifecycle.no_change_ceiling_calls`; the ceiling
    while fewer than `ACTION_BUDGET_MIN_ROOMS` rooms of the class carry the stamp (a record from before it says nothing). Re-read at most every ten minutes."""
    def derive():
        floor, ceiling = _setting_int(NO_CHANGE_FLOOR_SETTING), _setting_int(NO_CHANGE_CEILING_SETTING)
        return _actions.budget(_class_samples(_actions.FIRST_CHANGE_KEY, cls), _config.ACTION_BUDGET_PERCENT, min(floor, ceiling), ceiling,
                               _config.ACTION_BUDGET_MIN_ROOMS, _config.ACTION_BUDGET_MARGIN)
    return _common.cached("no-change-limit:%s" % (cls or "all"), 600, derive)


def no_change_rungs(cls=None):
    """`(rung1, rung2)` of the commit guard for a task room of class `cls` (`supervise.stall.commit_progress_recover`): the nudge at half of `no_change_limit(cls)`,
    the move up the ladder (then the end) at the limit itself. With the default settings 20-50 and 40-100 calls."""
    limit = no_change_limit(cls)
    return max(1, limit // 2), limit


def no_change_first_rung_min():
    """The smallest first rung of the commit guard over every class and the pooled reading: under it no task room is asked anything, whatever its class."""
    return min(no_change_rungs(cls)[0] for cls in (None,) + _actions.CLASSES)


def switch_fresh_calls(cls=None):
    """The calls a room of class `cls` moved up its ladder for making no change has on the new rung to change a file (`switch_before_end`):
    `lifecycle.switch_fresh_percent` of `no_change_limit(cls)`, held between `lifecycle.switch_fresh_floor_calls` and `lifecycle.switch_fresh_ceiling_calls` (40 with
    the defaults and no data); 0 when the share is 0 - the owner's off: nothing is switched, the room is ended as before."""
    percent = _setting_int(FRESH_PERCENT_SETTING)
    if percent <= 0:
        return 0
    return _clamp(math.ceil(no_change_limit(cls) * percent / 100.0), _setting_int(FRESH_FLOOR_SETTING), _setting_int(FRESH_CEILING_SETTING))
