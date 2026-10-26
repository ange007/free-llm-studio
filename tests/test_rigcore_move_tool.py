"""Tests for `rig/rigcore-move` and `rig/rigcore-move-check` (design section 4.1,
`docs/research/2026-09-29-rig-core-module-design.md`; step 01,
`docs/TASKS/proposed/rig-core-2026-09-29-step-01-a-move-tool-that-proves-a-move-is-only-a-move.md`).

Every test builds its own tiny fixture tree (never the real 23k-line bridge.py) and points
`_movelib`'s module-level path constants at it - the same reason `plan_move`/`check_move`/`load_moves`
read those constants as `None`-sentinel defaults rather than binding them at import time (see
`_movelib.load_moves`'s own docstring): a stale bound default is exactly the class of bug this tool
exists to catch in bridge.py, so it cannot be present in the tool itself.
"""
import json
import os
import sys

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO_ROOT, "devtools-stacks", "rig-core"))
import _movelib  # noqa: E402


FIXTURE_BRIDGE = '''"""fixture bridge."""
import sys

_FREE_LLM_LIB = "/usr/local/lib/free-llm"
if _FREE_LLM_LIB not in sys.path:
    sys.path.append(_FREE_LLM_LIB)

from rigcore import _legacy as _rigcore_legacy

_rigcore_legacy.bind(globals())


def _rigcore_load_moves():
    return {}


_RIGCORE_MOVES = _rigcore_load_moves()

if sys.modules.get(__name__) is not None:
    _RigcoreBridgeModuleBase = type(sys.modules[__name__])

    class _RigcoreForwardingModule(_RigcoreBridgeModuleBase):
        def __setattr__(self, name, value):
            _RigcoreBridgeModuleBase.__setattr__(self, name, value)

    sys.modules[__name__].__class__ = _RigcoreForwardingModule

# a helper used by two clusters
NL = "\\n"


# logs a line
def log(msg):
    print(msg)


# reads the cache
_CACHE = {}


def cached(key, fn):
    if key not in _CACHE:
        _CACHE[key] = fn()
    return _CACHE[key]


def uses_log_and_gate(x):
    log("hi")
    return gate_run(x)


def gate_run(x):
    return x + 1


def budget_reader(n=BUDGET_CAP):
    return n


BUDGET_CAP = 10


def budget_writer():
    global _BUDGET_LAST
    _BUDGET_LAST += 1


def other_budget_writer():
    global _BUDGET_LAST
    _BUDGET_LAST = 0


def cyrillic_before_the_real_reference(e):
    print("СТАН: %s не читається (%s)" % (STATE_PATH, str(e)[:120]), flush=True)


STATE_PATH = "/data/state.json"


_BUDGET_LAST = 0
'''


# rig-core-2026-09-29-the-move-tool-refuses-any-source-file-but-bridge-py: a second, independent
# source, its own shim anchor and its own `_legacy_panel` binding (never `_legacy` - that alias is
# bridge.py's own, and `panel_helper` below deliberately shares a name, `cached`, with the fixture
# bridge above, so a test that confused the two aliases would silently pass).
FIXTURE_REVIEW_SERVER = '''"""fixture review-server."""
import sys

sys.path.insert(0, "/usr/local/lib/free-llm")

try:
    from rigcore import _legacy_panel as _rigcore_legacy_panel
except Exception:
    _rigcore_legacy_panel = None
else:
    _rigcore_legacy_panel.bind(globals())
    _RIGCORE_PANEL_MOVES = {}

    if sys.modules.get(__name__) is not None:
        _RigcorePanelModuleBase = type(sys.modules[__name__])

        class _RigcorePanelForwardingModule(_RigcorePanelModuleBase):
            def __setattr__(self, name, value):
                _RigcorePanelModuleBase.__setattr__(self, name, value)

        sys.modules[__name__].__class__ = _RigcorePanelForwardingModule


# review-server's own cache - same name as the fixture bridge's, a different function entirely
def cached(key, fn):
    return fn()


def mcp_answer(body):
    return {"ok": True, "body": body}


def calls_mcp_answer_and_cached(body):
    got = mcp_answer(body)
    return cached("k", lambda: got)
'''


@pytest.fixture
def repo(tmp_path):
    """A minimal fixture tree with the same shape `_movelib` expects, and every `_movelib` path
    constant repointed at it - restored after the test regardless of outcome."""
    root = tmp_path / "repo"
    bridge_dir = root / "devtools-stacks" / "studio-bridge"
    host_dir = root / "devtools-stacks" / "host-scripts"
    rigcore_pkg = root / "devtools-stacks" / "rig-core"
    rigcore_root = rigcore_pkg / "rigcore"
    bridge_dir.mkdir(parents=True)
    host_dir.mkdir(parents=True)
    rigcore_root.mkdir(parents=True)
    (bridge_dir / "bridge.py").write_text(FIXTURE_BRIDGE, encoding="utf-8")
    (host_dir / "review-server").write_text(FIXTURE_REVIEW_SERVER, encoding="utf-8")
    (rigcore_pkg / "moves.json").write_text("{}", encoding="utf-8")
    (rigcore_root / "_legacy.py").write_text("_BOUND = None\n", encoding="utf-8")
    (rigcore_root / "_legacy_panel.py").write_text("_BOUND = None\n", encoding="utf-8")

    saved = (_movelib.REPO_ROOT, _movelib.RIGCORE_PKG_ROOT, _movelib.RIGCORE_ROOT,
             _movelib.BRIDGE_PATH, _movelib.MOVES_JSON_PATH, _movelib.REVIEW_SERVER_PATH,
             dict(_movelib._LEGACY_MODULE_FOR_SOURCE), dict(_movelib._SHIM_ANCHOR_FOR_SOURCE))
    _movelib.REPO_ROOT = str(root)
    _movelib.RIGCORE_PKG_ROOT = str(rigcore_pkg)
    _movelib.RIGCORE_ROOT = str(rigcore_root)
    _movelib.BRIDGE_PATH = str(bridge_dir / "bridge.py")
    _movelib.MOVES_JSON_PATH = str(rigcore_pkg / "moves.json")
    _movelib.REVIEW_SERVER_PATH = str(host_dir / "review-server")
    # The real anchor tables are keyed by the *real* review-server's absolute path - re-key them to
    # this fixture's own path, the same way a test repoints every other `_movelib` path constant.
    _movelib._LEGACY_MODULE_FOR_SOURCE.clear()
    _movelib._LEGACY_MODULE_FOR_SOURCE[os.path.abspath(_movelib.REVIEW_SERVER_PATH)] = "_legacy_panel"
    _movelib._SHIM_ANCHOR_FOR_SOURCE.clear()
    _movelib._SHIM_ANCHOR_FOR_SOURCE[os.path.abspath(_movelib.REVIEW_SERVER_PATH)] = (
        "        sys.modules[__name__].__class__ = _RigcorePanelForwardingModule\n")
    try:
        yield root
    finally:
        (_movelib.REPO_ROOT, _movelib.RIGCORE_PKG_ROOT, _movelib.RIGCORE_ROOT,
         _movelib.BRIDGE_PATH, _movelib.MOVES_JSON_PATH, _movelib.REVIEW_SERVER_PATH,
         legacy_map, anchor_map) = saved
        _movelib._LEGACY_MODULE_FOR_SOURCE.clear()
        _movelib._LEGACY_MODULE_FOR_SOURCE.update(legacy_map)
        _movelib._SHIM_ANCHOR_FOR_SOURCE.clear()
        _movelib._SHIM_ANCHOR_FOR_SOURCE.update(anchor_map)


def _fake_git_show(base_text):
    def fn(ref, rel_path, repo_root):
        return base_text
    return fn


def test_move_and_check_round_trip(repo, monkeypatch):
    """The proof the step needs: move a small cluster (a function, a constant), a caller left behind
    in bridge.py keeps working through the re-export/legacy mechanism, and rigcore-move-check passes
    against the pre-move source."""
    monkeypatch.setattr(_movelib, "_git_show", lambda ref, rel, root: FIXTURE_BRIDGE)

    dest = os.path.join(_movelib.RIGCORE_ROOT, "common.py")
    plan = _movelib.plan_move(["log", "cached"], ["NL", "_CACHE"], dest)
    result = _movelib.apply_move(plan)

    assert _movelib.load_moves() == {"log": "common", "cached": "common", "NL": "common", "_CACHE": "common"}
    dest_text = open(dest, encoding="utf-8").read()
    assert "def log(msg):" in dest_text
    assert "def cached(key, fn):" in dest_text
    bridge_text = open(_movelib.BRIDGE_PATH, encoding="utf-8").read()
    assert "def log(" not in bridge_text
    assert "from rigcore.common import *" in bridge_text
    # the caller left behind (uses_log_and_gate) is untouched - the re-export/legacy shim carries it
    assert 'log("hi")' in bridge_text
    assert "return gate_run(x)" in bridge_text

    problems = _movelib.check_move("BASE")
    assert problems == [], problems

    # a second move: a function still in bridge.py that calls both an already-moved name (log) and
    # a name that stays behind (gate_run) - both must get qualified correctly.
    dest2 = os.path.join(_movelib.RIGCORE_ROOT, "callers.py")
    plan2 = _movelib.plan_move(["uses_log_and_gate"], [], dest2)
    _movelib.apply_move(plan2)
    dest2_text = open(dest2, encoding="utf-8").read()
    assert "_common.log(\"hi\")" in dest2_text
    assert "_legacy.gate_run(x)" in dest2_text
    assert "from rigcore import common as _common" in dest2_text
    assert "from rigcore import _legacy" in dest2_text

    assert _movelib.check_move("BASE") == []


def test_a_move_writes_two_blank_lines_around_every_def_and_leaves_none_piled_up_behind(repo):
    """rig-core-2026-10-18-the-move-tool-writes-modules-with-no-blank-lines-between-defs: the appended defs are not glued
    together, a constant next to a def is separated by two blank lines, and the removed spans leave bridge.py no run of
    three blank lines."""
    dest = os.path.join(_movelib.RIGCORE_ROOT, "common.py")
    shim = os.path.join(_movelib.RIGCORE_ROOT, "_legacy_panel.py")
    with open(shim, "w", encoding="utf-8") as handle:
        handle.write('"""Not a caller of `_legacy.log()`."""\n\n\ndef log(msg):\n    return msg\n')
    _movelib.apply_move(_movelib.plan_move(["log", "cached"], ["NL", "_CACHE"], dest))
    with open(shim, encoding="utf-8") as handle:
        assert handle.read() == '"""Not a caller of `_legacy.log()`."""\n\n\ndef log(msg):\n    return msg\n', "the shim is never requalified"
    text = open(dest, encoding="utf-8").read()
    lines = text.split("\n")
    for index, line in enumerate(lines):
        if line.startswith("def "):
            before = lines[:index]
            while before and before[-1].startswith("#"):
                before.pop()                                   # a leading comment belongs to the def below it
            assert before[-2:] == ["", ""], "two blank lines before %r, got %r" % (line, before[-3:])
    assert "\n\n\n__all__ = [" in text
    assert "NL = " in text and "_CACHE = {}" in text
    bridge = open(_movelib.BRIDGE_PATH, encoding="utf-8").read()
    assert "\n\n\n\n" not in bridge, "the spans the move removed left a pile of blank lines behind"
    # the new file reads: docstring, a blank line, the imports (none here), then the first piece
    assert text.startswith('"""`rigcore.common`')


def test_check_fails_on_changed_token(repo, monkeypatch):
    monkeypatch.setattr(_movelib, "_git_show", lambda ref, rel, root: FIXTURE_BRIDGE)
    dest = os.path.join(_movelib.RIGCORE_ROOT, "common.py")
    plan = _movelib.plan_move(["log"], [], dest)
    _movelib.apply_move(plan)
    assert _movelib.check_move("BASE") == []

    # change one token in the moved function - the check must now fail
    text = open(dest, encoding="utf-8").read()
    text = text.replace("print(msg)", "print(msg, msg)")
    with open(dest, "w", encoding="utf-8") as fh:
        fh.write(text)

    problems = _movelib.check_move("BASE")
    assert any("log" in p and "changed" in p for p in problems), problems


def test_check_fails_on_a_rename(repo, monkeypatch):
    monkeypatch.setattr(_movelib, "_git_show", lambda ref, rel, root: FIXTURE_BRIDGE)
    dest = os.path.join(_movelib.RIGCORE_ROOT, "common.py")
    plan = _movelib.plan_move(["log"], [], dest)
    _movelib.apply_move(plan)

    # simulate a renamed def smuggled into the moved file by hand (never through the tool - see the
    # refusal test below for the tool's own side of this)
    text = open(dest, encoding="utf-8").read()
    text = text.replace("def log(msg):", "def log_renamed(msg):").replace("__all__ = ['log']",
                                                                            "__all__ = ['log_renamed']")
    with open(dest, "w", encoding="utf-8") as fh:
        fh.write(text)

    problems = _movelib.check_move("BASE")
    assert any("log" in p and "not found" in p for p in problems), problems


def test_check_fails_on_new_code_smuggled_into_bridge(repo, monkeypatch):
    monkeypatch.setattr(_movelib, "_git_show", lambda ref, rel, root: FIXTURE_BRIDGE)
    dest = os.path.join(_movelib.RIGCORE_ROOT, "common.py")
    plan = _movelib.plan_move(["log"], [], dest)
    _movelib.apply_move(plan)
    assert _movelib.check_move("BASE") == []

    with open(_movelib.BRIDGE_PATH, "a", encoding="utf-8") as fh:
        fh.write("\n\ndef sneaky_new_helper():\n    return 1\n")

    problems = _movelib.check_move("BASE")
    assert any("sneaky_new_helper" in p for p in problems), problems


def test_move_refuses_a_rename(repo):
    dest = os.path.join(_movelib.RIGCORE_ROOT, "common.py")
    with pytest.raises(_movelib.MoveError, match="rename"):
        _movelib.plan_move(["gate_run:renamed"], [], dest)


def test_move_refuses_a_local_name_collision_with_a_needed_alias(repo):
    with open(_movelib.BRIDGE_PATH, "a", encoding="utf-8") as fh:
        fh.write(
            "\n\ndef collider(_legacy):\n    return log_again(_legacy)\n\n\ndef log_again(x):\n    return x\n")
    dest = os.path.join(_movelib.RIGCORE_ROOT, "gatepkg.py")
    with pytest.raises(_movelib.MoveError, match="collide with a module alias"):
        _movelib.plan_move(["collider"], [], dest)


def test_move_refuses_a_global_whose_other_writer_is_not_in_the_batch(repo):
    """`budget_writer` and `other_budget_writer` both rebind `_BUDGET_LAST` with `global` - moving
    only one of the two (or the constant without both writers) must be refused."""
    dest = os.path.join(_movelib.RIGCORE_ROOT, "lanes.py")
    with pytest.raises(_movelib.MoveError, match="global"):
        _movelib.plan_move(["budget_writer"], [], dest)


def test_move_allows_a_global_moved_together_with_every_writer(repo):
    dest = os.path.join(_movelib.RIGCORE_ROOT, "lanes.py")
    plan = _movelib.plan_move(["budget_writer", "other_budget_writer"], ["_BUDGET_LAST"], dest)
    _movelib.apply_move(plan)
    text = open(dest, encoding="utf-8").read()
    assert "global _BUDGET_LAST" in text
    assert "_legacy._BUDGET_LAST" not in text


def test_move_refuses_a_default_argument_reading_a_name_that_would_change_owner(repo):
    dest = os.path.join(_movelib.RIGCORE_ROOT, "common.py")
    with pytest.raises(_movelib.MoveError, match="default argument"):
        _movelib.plan_move(["budget_reader"], [], dest)


def test_move_refuses_naming_the_same_thing_in_both_flags(repo):
    dest = os.path.join(_movelib.RIGCORE_ROOT, "common.py")
    with pytest.raises(_movelib.MoveError, match="both"):
        _movelib.plan_move(["log"], ["log"], dest)


def test_move_refuses_a_name_already_moved(repo):
    dest = os.path.join(_movelib.RIGCORE_ROOT, "common.py")
    _movelib.apply_move(_movelib.plan_move(["log"], [], dest))
    with pytest.raises(_movelib.MoveError, match="already moved"):
        _movelib.plan_move(["log"], [], os.path.join(_movelib.RIGCORE_ROOT, "other.py"))


def test_move_survives_a_cyrillic_string_before_the_qualified_reference(repo, monkeypatch):
    """`ast`'s col_offset/end_col_offset are *byte* offsets into the line's UTF-8 encoding - measured
    live moving bridge.py's real `load_state`, where a Cyrillic message text sits on the same line,
    before `STATE_PATH` (design 4.1's own token-stream promise). A naive character-index slice
    corrupts everything after the multi-byte text; `_byte_col_to_char_col` is what fixes it."""
    monkeypatch.setattr(_movelib, "_git_show", lambda ref, rel, root: FIXTURE_BRIDGE)
    dest = os.path.join(_movelib.RIGCORE_ROOT, "callers.py")
    plan = _movelib.plan_move(["cyrillic_before_the_real_reference"], [], dest)
    _movelib.apply_move(plan)
    text = open(dest, encoding="utf-8").read()
    assert '"СТАН: %s не читається (%s)" % (_legacy.STATE_PATH, str(e)[:120]), flush=True)' in text
    assert _movelib.check_move("BASE") == []


def test_move_and_check_round_trip_from_review_server(repo, monkeypatch):
    """rig-core-2026-09-29-the-move-tool-refuses-any-source-file-but-bridge-py: `--source` names
    review-server, not bridge.py - the anchor and the `_legacy`-alias are both review-server's own
    (`_legacy_panel`, never `_legacy`), a caller left behind in review-server keeps working, and
    `rigcore-move-check --source review-server` (`extra_source_paths`, the CLI's own `--source
    review-server` flag) passes. Proves this without ever touching the real repo, the same way step
    01's own `test_move_and_check_round_trip` proved the bridge.py side."""
    monkeypatch.setattr(_movelib, "_git_show", lambda ref, rel, root: (
        FIXTURE_BRIDGE if rel.endswith("bridge.py") else FIXTURE_REVIEW_SERVER))

    review_server_path = _movelib.REVIEW_SERVER_PATH
    dest = os.path.join(_movelib.RIGCORE_ROOT, "panel", "mcp_demos.py")
    plan = _movelib.plan_move(["mcp_answer"], [], dest, source_path=review_server_path)
    assert plan.legacy_module == "_legacy_panel"
    _movelib.apply_move(plan)

    assert _movelib.load_moves() == {"mcp_answer": "panel.mcp_demos"}
    dest_text = open(dest, encoding="utf-8").read()
    assert "def mcp_answer(body):" in dest_text

    review_server_text = open(review_server_path, encoding="utf-8").read()
    assert "def mcp_answer(" not in review_server_text
    assert "from rigcore.panel.mcp_demos import *" in review_server_text
    # the caller left behind (calls_mcp_answer_and_cached) is untouched - never rewritten (only a
    # moved node's own body is qualified; a caller that stays behind keeps working through the
    # re-export line alone, exactly like `uses_log_and_gate`'s own `log("hi")` call in the bridge.py
    # track's own round-trip test above) - both its bare `mcp_answer(body)` call and its own
    # `cached(...)` call (a *different*, review-server-only `cached` - never the fixture bridge's own,
    # which a shared `_legacy` slot would have silently read instead; see rigcore/_legacy_panel.py's
    # own docstring) are exactly as they were.
    assert "def calls_mcp_answer_and_cached(body):" in review_server_text
    assert "got = mcp_answer(body)" in review_server_text
    assert 'return cached("k", lambda: got)' in review_server_text

    # bridge.py's own move track is untouched by a review-server-sourced move - no _legacy_panel
    # anywhere in it, and its own names are exactly as they were.
    bridge_text = open(_movelib.BRIDGE_PATH, encoding="utf-8").read()
    assert "_legacy_panel" not in bridge_text
    assert "def log(msg):" in bridge_text

    problems = _movelib.check_move("BASE", extra_source_paths=(review_server_path,))
    assert problems == [], problems

    # the bridge-only track (no --source) must still pass too - a review-server move is invisible to
    # a check that was never told to look at review-server at all.
    assert _movelib.check_move("BASE") == []


def test_move_refuses_when_review_servers_own_shim_anchor_is_missing(repo, monkeypatch):
    """The exact bug this task fixed: before review-server had its own scaffolding, any move
    `--source`d from it refused at the very first `_ensure_reexport_line` call, before any
    qualification logic even ran."""
    stripped = FIXTURE_REVIEW_SERVER.replace(
        "        sys.modules[__name__].__class__ = _RigcorePanelForwardingModule\n", "")
    (open(_movelib.REVIEW_SERVER_PATH, "w", encoding="utf-8")).write(stripped)
    monkeypatch.setattr(_movelib, "_git_show", lambda ref, rel, root: stripped)

    dest = os.path.join(_movelib.RIGCORE_ROOT, "panel", "mcp_demos.py")
    plan = _movelib.plan_move(["mcp_answer"], [], dest, source_path=_movelib.REVIEW_SERVER_PATH)
    with pytest.raises(_movelib.MoveError, match="shim anchor line is missing"):
        _movelib.apply_move(plan)


def test_module_dotted_path_and_alias():
    assert _movelib.module_dotted_path(
        os.path.join(_movelib.RIGCORE_ROOT, "gate", "tests.py")) == "gate.tests"
    assert _movelib.module_alias("gate.tests") == "tests"
    assert _movelib.module_dotted_path(os.path.join(_movelib.RIGCORE_ROOT, "records.py")) == "records"
    assert _movelib.module_alias("records") == "records"


FIXTURE_REVIEW_SERVER_OWN_NAMES = FIXTURE_REVIEW_SERVER + '''

PARALLEL_MIN, PARALLEL_MAX, PARALLEL_DEFAULT = 1, 3, 1


def reads_cached_and_tuple_consts(n):
    v = cached("k", lambda: n)
    return max(PARALLEL_MIN, min(PARALLEL_MAX, v or PARALLEL_DEFAULT))


def odd():
    return max(1, mystery_name)
'''


def _own_names_review_server(repo):
    (repo / "devtools-stacks" / "host-scripts" / "review-server").write_text(
        FIXTURE_REVIEW_SERVER_OWN_NAMES, encoding="utf-8")


def test_move_requalifies_a_name_the_other_source_moved_against_this_sources_own_copy(repo):
    """rig-core-2026-09-30-move-tool-resolves-an-already-moved-name-against-the-wrong-source:
    bridge.py moved its `cached` to common; review-server still has its own, different `cached`.
    A review-server move reading `cached` must reference `_legacy_panel.cached`, never `_common.cached`."""
    _own_names_review_server(repo)
    _movelib.save_moves({"cached": "common"})
    dest = os.path.join(_movelib.RIGCORE_ROOT, "panel", "own.py")
    plan = _movelib.plan_move(["reads_cached_and_tuple_consts"], [], dest,
                              source_path=_movelib.REVIEW_SERVER_PATH)
    _movelib.apply_move(plan)
    text = open(dest, encoding="utf-8").read()
    assert "_legacy_panel.cached(" in text
    assert "_common.cached" not in text


def test_move_still_uses_the_moved_name_when_this_source_no_longer_has_it(repo):
    """The other direction: a name really moved out of this source keeps resolving to its module."""
    _own_names_review_server(repo)
    _movelib.save_moves({"mcp_answer": "panel.mcp_demos"})
    src = open(_movelib.REVIEW_SERVER_PATH, encoding="utf-8").read()
    src = src.replace('def mcp_answer(body):\n    return {"ok": True, "body": body}\n', "")
    open(_movelib.REVIEW_SERVER_PATH, "w", encoding="utf-8").write(src)
    dest = os.path.join(_movelib.RIGCORE_ROOT, "panel", "own.py")
    plan = _movelib.plan_move(["calls_mcp_answer_and_cached"], [], dest,
                              source_path=_movelib.REVIEW_SERVER_PATH)
    _movelib.apply_move(plan)
    assert "_mcp_demos.mcp_answer(" in open(dest, encoding="utf-8").read()


def test_move_qualifies_a_tuple_unpacked_constant(repo):
    """rig-core-2026-09-30-move-tool-never-qualifies-a-tuple-unpacked-constant: `A, B, C = 1, 3, 1`
    is a module constant; a moved function reading it must qualify it, not leave it bare."""
    _own_names_review_server(repo)
    dest = os.path.join(_movelib.RIGCORE_ROOT, "panel", "own.py")
    plan = _movelib.plan_move(["reads_cached_and_tuple_consts"], [], dest,
                              source_path=_movelib.REVIEW_SERVER_PATH)
    _movelib.apply_move(plan)
    text = open(dest, encoding="utf-8").read()
    for n in ("PARALLEL_MIN", "PARALLEL_MAX", "PARALLEL_DEFAULT"):
        assert "_legacy_panel.%s" % n in text
        assert n not in text.replace("_legacy_panel.%s" % n, "")


def test_dry_run_separates_builtins_from_names_to_verify(repo):
    """The unresolved report says which names are real builtins and which need a hand check."""
    _own_names_review_server(repo)
    dest = os.path.join(_movelib.RIGCORE_ROOT, "panel", "own.py")
    plan = _movelib.plan_move(["odd"], [], dest, source_path=_movelib.REVIEW_SERVER_PATH)
    assert plan.unresolved["odd"] == ["max", "mystery_name"]
    builtin, verify = _movelib.split_unresolved(plan.unresolved["odd"])
    assert builtin == ["max"] and verify == ["mystery_name"]


# --- S2a of the model-plan split (docs/research/2026-10-12-model-plan-split-design.md 2.4): the same tool, another package ----------------

FIXTURE_MODEL_PLAN = '''"""fixture model-plan."""
import sys

_TOOL = "model-plan"
if sys.modules.get(__name__) is not None:
    sys.modules[__name__].__class__ = _ForwardingModule

NL = "\\n"


def log(msg):
    print(msg)


def uses_log(x):
    log("hi")
    return x
'''


@pytest.fixture
def planner(repo):
    """The `repo` fixture plus a model-plan source and a `modelplan` package directory beside it."""
    litellm = repo / "devtools-stacks" / "litellm"
    (litellm / "modelplan").mkdir(parents=True)
    (litellm / "model-plan").write_text(FIXTURE_MODEL_PLAN, encoding="utf-8")
    source = str(litellm / "model-plan")
    saved = dict(_movelib._SHIM_ANCHOR_FOR_SOURCE)
    _movelib._SHIM_ANCHOR_FOR_SOURCE[os.path.abspath(source)] = "    sys.modules[__name__].__class__ = _ForwardingModule\n"
    package = _movelib.package_in("modelplan", str(litellm / "modelplan"))
    try:
        yield source, package
    finally:
        _movelib._SHIM_ANCHOR_FOR_SOURCE.clear()
        _movelib._SHIM_ANCHOR_FOR_SOURCE.update(saved)


def test_a_move_into_the_model_planner_package_writes_its_own_files_and_leaves_rigcore_alone(repo, planner, monkeypatch):
    source, package = planner
    monkeypatch.setattr(_movelib, "_git_show", lambda ref, rel, root: FIXTURE_MODEL_PLAN)
    rigcore_before = open(_movelib.MOVES_JSON_PATH, encoding="utf-8").read()
    dest = os.path.join(package.root, "quota.py")
    plan = _movelib.plan_move(["log"], ["NL"], dest, source_path=source, package=package)
    _movelib.apply_move(plan)

    assert plan.dest_dotted == "quota" and plan.moves_path == os.path.join(package.root, "moves.json")
    assert _movelib.load_moves(package.moves_path) == {"log": "quota", "NL": "quota"}
    assert open(_movelib.MOVES_JSON_PATH, encoding="utf-8").read() == rigcore_before, "rigcore's own record is not touched"
    dest_text = open(dest, encoding="utf-8").read()
    assert dest_text.startswith('"""`modelplan.quota` - built by') and "def log(msg):" in dest_text
    source_text = open(source, encoding="utf-8").read()
    assert "def log(" not in source_text
    assert "# >>> modelplan re-exports (rig/rigcore-move; design section 4.1) >>>" in source_text
    assert "from modelplan.quota import *  # noqa: F401,F403" in source_text
    assert "rigcore" not in source_text.replace("rig/rigcore-move", "")
    assert _movelib.check_move("BASE", package=package, primary_source=source) == []

    # a caller left behind that reads a moved name: the import line is the package's, not rigcore's
    plan2 = _movelib.plan_move(["uses_log"], [], os.path.join(package.root, "callers.py"), source_path=source, package=package)
    _movelib.apply_move(plan2)
    callers = open(os.path.join(package.root, "callers.py"), encoding="utf-8").read()
    assert "from modelplan import quota as _quota" in callers and "_quota.log(" in callers
    assert "rigcore" not in callers.replace("rig/rigcore-move", "")
    assert _movelib.check_move("BASE", package=package, primary_source=source) == []


def test_the_destination_must_lie_under_the_package_asked_for(repo, planner):
    source, package = planner
    with pytest.raises(_movelib.MoveError) as refused:
        _movelib.plan_move(["log"], [], os.path.join(_movelib.RIGCORE_ROOT, "common.py"), source_path=source, package=package)
    assert "devtools-stacks/litellm/modelplan" in str(refused.value)
    with pytest.raises(_movelib.MoveError):
        _movelib.module_dotted_path(os.path.join(package.root, "__init__.py"), package)
    assert _movelib.module_dotted_path(os.path.join(package.root, "quota.py"), package) == "quota"
    assert _movelib.module_dotted_path(os.path.join(package.root, "sub", "deep.py"), package) == "sub.deep"
    # rigcore stays the default of every function
    assert _movelib.module_dotted_path(os.path.join(_movelib.RIGCORE_ROOT, "records.py")) == "records"
    assert _movelib.import_line_for("records") == "from rigcore import records as _records\n"
    assert _movelib.import_line_for("sub.deep", package) == "import modelplan.sub.deep as _deep\n"


def test_the_cli_names_the_planner_package_by_one_word(repo):
    package = _movelib.package_for_cli("modelplan")
    assert package.name == "modelplan" and package.root == os.path.join(_movelib.REPO_ROOT, "core", "litellm", "modelplan")
    assert _movelib.default_source_for(package) == os.path.join(_movelib.REPO_ROOT, "core", "litellm", "model-plan")
    assert _movelib.package_for_cli("rigcore").root == _movelib.RIGCORE_ROOT
    assert _movelib.default_source_for(_movelib.package_for_cli("rigcore")) == _movelib.BRIDGE_PATH
    with pytest.raises(_movelib.MoveError):
        _movelib.package_for_cli("other")


# rig-autodispatch is the third source: its own `_legacy_dispatcher` binding, its anchor is the `bind` line (the re-export block goes under it and
# `install` follows the block), and the tool refuses a move whose destination would bind a source alias for another module.
FIXTURE_AUTODISPATCH = '''"""fixture rig-autodispatch."""
import sys

from rigcore import _legacy_dispatcher
_legacy_dispatcher.bind(globals())
_legacy_dispatcher.install(sys.modules[__name__])

import rigcore.admission as _admission          # the script's own alias of rigcore.admission


def judge(row):
    return _admission, kept(row)


def kept(row):
    return row
'''


def _autodispatch(repo, monkeypatch):
    path = repo / "devtools-stacks" / "host-scripts" / "rig-autodispatch"
    path.write_text(FIXTURE_AUTODISPATCH, encoding="utf-8")
    (repo / "devtools-stacks" / "rig-core" / "rigcore" / "_legacy_dispatcher.py").write_text("_BOUND = None\n", encoding="utf-8")
    monkeypatch.setattr(_movelib, "AUTODISPATCH_PATH", str(path))
    _movelib._LEGACY_MODULE_FOR_SOURCE[os.path.abspath(str(path))] = "_legacy_dispatcher"
    _movelib._SHIM_ANCHOR_FOR_SOURCE[os.path.abspath(str(path))] = _movelib.AUTODISPATCH_SHIM_ANCHOR
    monkeypatch.setattr(_movelib, "_git_show", lambda ref, rel, root: FIXTURE_AUTODISPATCH if rel.endswith("rig-autodispatch") else FIXTURE_BRIDGE)
    return str(path)


def test_a_move_out_of_rig_autodispatch_goes_through_legacy_dispatcher_and_lands_under_its_anchor(repo, monkeypatch):
    path = _autodispatch(repo, monkeypatch)
    dest = os.path.join(_movelib.RIGCORE_ROOT, "dispatcher", "pool.py")
    plan = _movelib.plan_move(["judge"], [], dest, source_path=path)
    assert plan.legacy_module == "_legacy_dispatcher"
    _movelib.apply_move(plan)
    dest_text = open(dest, encoding="utf-8").read()
    assert "from rigcore import _legacy_dispatcher" in dest_text and "_legacy_dispatcher.kept(row)" in dest_text
    script = open(path, encoding="utf-8").read()
    assert "def judge(" not in script and "def kept(" in script
    order = [script.index(token) for token in ("_legacy_dispatcher.bind(globals())", "# >>> rigcore re-exports", "from rigcore.dispatcher.pool import *",
                                               "# <<< rigcore re-exports", "_legacy_dispatcher.install(")]
    assert order == sorted(order), "the block sits between bind and install"
    assert _movelib.check_move("BASE", extra_source_paths=(path,)) == []


def test_a_move_is_refused_when_the_destination_alias_is_a_name_the_function_reads_from_the_scripts_imports(repo, monkeypatch):
    path = _autodispatch(repo, monkeypatch)
    dest = os.path.join(_movelib.RIGCORE_ROOT, "dispatcher", "admission.py")
    with pytest.raises(_movelib.MoveError) as refused:
        _movelib.plan_move(["judge"], [], dest, source_path=path, moves_path=_movelib.MOVES_JSON_PATH)
    assert "_admission" in str(refused.value) and "different module" in str(refused.value)
