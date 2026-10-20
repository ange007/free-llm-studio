"""`last_chance()` and `lead()` of the planner (design 4.3 S8 of docs/research/2026-10-12-model-plan-split-design.md): the two sibling modules that
`marked` consults were loaded - their file executed - when the planner was imported (`LAST_CHANCE = load_module(...)`). An imported module must not
do that, so they are accessors now: nothing is loaded at import, the first call loads, the answer (a module or None) is kept in
`state.MARKED_MODULES`, and a module that could not be loaded stays None (it is said once, not at every call).
"""
import sys

import conftest


def _state():
    return sys.modules["modelplan.state"]


def test_nothing_is_loaded_when_the_planner_is_imported(tmp_path):
    conftest.load_model_plan(tmp_path)
    assert _state().MARKED_MODULES == {}


def test_the_first_call_loads_the_module_and_the_next_one_returns_the_same(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    first = module.last_chance()
    assert first is not None and hasattr(first, "baskets")
    assert module.last_chance() is first
    assert _state().MARKED_MODULES["last_chance"] is first
    second = module.lead()
    assert second is not None and hasattr(second, "base_lane")
    assert set(_state().MARKED_MODULES) == {"last_chance", "lead_lane"}


def test_a_module_that_could_not_be_loaded_is_not_asked_for_again(tmp_path):
    """The answer is kept even when it is None: `load_module` says why it failed once, and the next call must not say it again."""
    module = conftest.load_model_plan(tmp_path)
    _state().MARKED_MODULES["last_chance"] = None
    _state().MARKED_MODULES["lead_lane"] = None
    assert module.last_chance() is None
    assert module.lead() is None
    assert _state().MARKED_MODULES == {"last_chance": None, "lead_lane": None}


def test_state_reset_forgets_the_loaded_modules(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    module.last_chance()
    assert _state().MARKED_MODULES
    _state().reset()
    assert _state().MARKED_MODULES == {}
