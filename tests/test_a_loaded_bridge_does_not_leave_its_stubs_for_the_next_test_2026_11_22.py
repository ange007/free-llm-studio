"""A test that loads the bridge and assigns `module.start_conversation = <stub>` writes the stub into the `rigcore` module that owns the name
(the loaded module forwards assignments), and that module is what a later bare `import rigcore.dispatch` gets. `conftest._a_loaded_module_leaves_with_its_test`
drops the generation the loading test made. Measured 2026-11-22: `tests/test_git_finish_branch_safe_merge.py` followed by
`tests/test_a_reviewer_checkout_in_the_main_tree_is_refused.py` in one worker failed two tests with "DID NOT RAISE" (older than 67f542e9; it showed in
`--affected`, where the tests that would have purged in between are deselected). The two tests below run in file order."""
import os

import conftest


def test_the_first_test_stubs_start_conversation_through_a_loaded_bridge(tmp_path):
    module, _router = conftest.load_bridge(tmp_path)
    module.start_conversation = lambda *a, **kw: {"id": "stub"}
    import rigcore.dispatch as dispatch
    assert dispatch.start_conversation(None) == {"id": "stub"}


def test_the_next_test_that_only_imports_rigcore_gets_the_real_one():
    import rigcore.dispatch as dispatch
    assert os.path.basename(dispatch.start_conversation.__code__.co_filename) == "dispatch.py"
