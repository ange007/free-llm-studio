"""rig/room-steps: the weekly read of where task rooms spend their steps (docs/research/2026-10-23-room-productivity.md). Its counting
rules, on events shaped like the canvas writes them."""
import importlib.machinery
import importlib.util
import os

import conftest

PATH = os.path.join(conftest.REPO_ROOT, "rig", "room-steps")


def _tool():
    loader = importlib.machinery.SourceFileLoader("room_steps", PATH)
    spec = importlib.util.spec_from_loader("room_steps", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def test_actions_are_classified_by_what_they_do():
    rs = _tool()
    term = lambda cmd: rs.classify("terminal", {"command": cmd})          # noqa: E731
    assert term("cd /workspace/x && sed -n '10,40p' src/a.ts") == "read"
    assert term("rg -n renderObject packages/") == "search"
    assert term("/workspace/.tools/code-index where renderObject") == "search"
    assert term("sed -i 's/a/b/' src/a.ts") == "edit"
    assert term("cat > src/new.ts << 'EOF'") == "edit"
    assert term("npx vitest run src/a.test.ts") == "test"
    assert term("git log --oneline -5") == "git" and term("git show HEAD:src/a.ts") == "read"
    assert rs.classify("file_editor", {"command": "view", "path": "/x"}) == "read"
    assert rs.classify("file_editor", {"command": "str_replace", "path": "/x"}) == "edit"
    assert rs.classify("run_unit_spec", {}) == "test" and rs.classify("submit_task_outcome_v2", {}) == "finish"


def _view(eid, path, rng=None):
    action = {"command": "view", "path": "/workspace/.worktrees/8e3e47c9-aaaa/pie-js/" + path}
    if rng:
        action["view_range"] = rng
    return [{"kind": "ActionEvent", "id": eid, "tool_name": "file_editor", "action": action},
            {"kind": "ObservationEvent", "id": "o" + eid, "action_id": eid, "observation": {"content": [{"type": "text", "text": "x"}]}}]


def test_re_reads_are_split_by_whether_the_copy_was_still_in_context():
    rs = _tool()
    brief = {"kind": "MessageEvent", "source": "user",
             "llm_message": {"content": [{"type": "text", "text": "TASK t\nMove `renderObject`.\nWHERE (the code index...):\n  a.ts"}]}}
    events = [brief]
    events += _view("a1", "src/a.ts", [10, 80])
    events += _view("a2", "src/a.ts", [20, 40])            # inside 10-80, still in context: live
    events += [{"kind": "Condensation", "forgotten_event_ids": ["a1", "oa1", "a2", "oa2"]}]
    events += _view("a3", "src/a.ts", [30, 50])            # covered, but every covering copy was dropped: dropped
    events += [{"kind": "ActionEvent", "id": "s1", "tool_name": "terminal", "action": {"command": "rg -n renderObject src"}}]
    events += [{"kind": "ActionEvent", "id": "s2", "tool_name": "terminal",
                "action": {"command": "/workspace/.tools/code-index show renderObject"}}]
    events += [{"kind": "ActionEvent", "id": "e1", "tool_name": "file_editor", "action": {"command": "str_replace", "path": "src/a.ts"}}]
    events += _view("a4", "src/a.ts", [30, 50])            # the file changed since: a fresh read
    got = rs.room_numbers(events)
    assert got["actions"] == 7 and got["first_edit"] == 6 and got["reads"] == 4
    assert (got["reread_live"], got["reread_dropped"]) == (1, 1)
    assert got["searches_named"] == 2 and got["code_index"] == 1 and got["condensations"] == 1 and got["where"] is True
    assert got["cats"] == {"read": 4, "search": 2, "edit": 1}
    assert rs.summary([dict(got, merged=True)])["code_index_calls"] == 1
