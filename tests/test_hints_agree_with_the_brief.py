"""rig-prompts-2026-10-04-injected-hints-contradict-the-brief.

The bridge's hints named tools a worker room lacks (`serverkit_run_tests <project>`), dropped the `worktree` key
("only `app` and `filter`"), said "read the whole file" (refused over 400 lines), "ask me and wait" (5 of 6 panel
rooms ended their turn right after `ladder_to_code`), arrived in Ukrainian into English-briefed rooms, and two
could land in one poll cycle with opposite orders.

Now: model-facing keys are English whatever DEFAULT_LANG is; every ServerKit call a hint shows carries `app` and
`worktree`; the ladder and the PROJECT-MAP request never reach a panel task's room; and every model-facing
message goes through `room.inject`, one per cool-down.
"""
import ast
import io
import json
import os
import re

import conftest

RATCHET = os.path.join(os.path.dirname(os.path.abspath(__file__)), "model-text-cyrillic-ratchet.json")
CYR = re.compile(r"[Ѐ-ӿ]")
SEND = {"send_message", "inject", "set_goal", "ask_agent", "deliver_review", "push_goal", "request_clean_round"}
PERSON = {"log", "say", "say2", "say_conv", "say_kb", "tg", "toast", "card_update", "card_note", "decision_result",
          "note_action", "room_notice", "room_say", "clear_pending", "_handover_warn", "RuntimeError", "ValueError",
          "Exception"}
# Keys only a person's Telegram chat room can get: the ladder is gated off panel rooms (tier_ladder).
CHAT_ONLY = {"ladder_to_code", "ladder_save_plan", "ladder_to_review", "project_notes"}
# The functions rewritten here: they build or send model-facing text and must hold no Ukrainian literal.
CLEAN = {"rigcore/gate/hygiene.py": ["hygiene_auto_fix", "hygiene_fix_note"],
         "rigcore/gate/rounds.py": ["pre_review_fix_note", "_revert_message"],
         "rigcore/review/claim.py": ["reject_done_over_bad_run", "done_refusal_text"],
         "rigcore/review/fixround.py": ["review_fix_note", "review_text", "fix_round_objective", "minors_fix_note", "build_fix_note"],
         "rigcore/review/sweeps.py": ["continue_gave_up_early"],
         "rigcore/supervise/nudges.py": ["nudge_silent_finish"],
         "rigcore/supervise/stall.py": ["commit_progress_recover"],
         "studio-bridge/bridge.py": ["take_reviews"]}


def _src(rel):
    base = os.path.join(conftest.REPO_ROOT, "devtools-stacks")
    path = os.path.join(base, "rig-core", rel) if rel.startswith("rigcore/") else os.path.join(base, rel)
    return io.open(path, encoding="utf-8").read()


def _name(node):
    return node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else ""


def model_cyrillic(source, only=None):
    """{function: Cyrillic string literals} in functions that send to a room, person-facing calls excluded."""
    out = {}
    for fn in ast.walk(ast.parse(source)):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) or (only and fn.name not in only):
            continue
        calls = [n for n in ast.walk(fn) if isinstance(n, ast.Call)]
        if not only and not any(_name(c.func) in SEND for c in calls):
            continue
        skip = {id(n) for c in calls if _name(c.func) in PERSON for n in ast.walk(c)}
        # the person-facing return value of take_reviews/card_act sits in an `except` or a say; docstrings too
        lits = [n.value for n in ast.walk(fn) if isinstance(n, ast.Constant) and isinstance(n.value, str)
                and CYR.search(n.value) and id(n) not in skip]
        if lits:
            out[fn.name] = lits
    return out


def test_model_facing_keys_are_english_whatever_the_rigs_language(bridge):
    m = bridge.module
    m.STATE["lang"] = "uk"
    assert m.lang() == "uk"
    for key in m.MODEL_KEYS:
        assert key in m.MSG_EN, key
        assert key not in m.MSG_UK, key
        assert not CYR.search(m.MSG_EN[key]), key
        assert m.tr(key) == m.MSG_EN[key]
    assert m.tr("commit_guard_rung1_op", 3) != m.MSG_EN["commit_guard_rung1_op"] % 3   # a person's still uk


def test_every_call_a_hint_shows_has_app_and_worktree_and_a_real_tool(bridge):
    m = bridge.module
    tree = ast.parse(_src("serverkit-mcp/server.py"))
    real = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    for key in m.MODEL_KEYS:
        text = m.MSG_EN[key]
        assert "serverkit_" not in text, key
        for tool, args in re.findall(r"\b(run_[a-z_]+)\(([^)]*)\)", text):
            assert tool in real, (key, tool)
            assert "app" in args and "worktree" in args, (key, tool, args)


def test_no_worker_hint_says_ask_wait_or_read_the_whole_file(bridge):
    m = bridge.module
    for key in m.MODEL_KEYS - CHAT_ONLY:
        low = m.MSG_EN[key].lower()
        assert "read the whole file" not in low, key
        assert not re.search(r"\bask me\b|\band wait\b|\bwait for\b", low), key
    assert "for `run_tests` that is `app` and `filter`" not in m.MSG_EN["loop_body_bad_args"]
    assert "worktree" in m.MSG_EN["loop_body_bad_args"] and "submit_task_outcome_v2" in m.MSG_EN["loop_tail"]


def test_the_ladder_and_the_map_notes_never_reach_a_panel_tasks_room(bridge):
    m = bridge.module
    import rigcore.room as RM
    m.is_panel_room = RM.is_panel_room = lambda cid: True
    sent = []
    m.inject = RM.inject = lambda key, cid, text, via=None: sent.append(text) or True
    import rigcore.handover as H
    H._dispatch.switch_profile = lambda cid, name, rung="": sent.append("switched to " + name)
    H._room.conversation_model = lambda cid: "plan"
    H._records.saved_plan_items = lambda cid, key: 4
    assert m.tier_ladder("room:c", "c", None, None, []) is False
    m._set_stage("room:c", notes_at_start="x")
    assert m.nudge_project_notes("room:c", "c", None, None, ["kontrl"]) is False
    assert sent == []


def test_one_door_a_second_hint_in_the_same_cycle_is_refused(bridge):
    m = bridge.module
    import rigcore.room as RM
    sent = []
    RM._canvas.send_message = lambda cid, text: sent.append(text)
    RM._rerun_if_interrupted = lambda cid, wait=3.5: False
    assert m.inject("room:c", "c", "first") is True
    assert m.inject("room:c", "c", "second") is False
    asked = []
    assert m.inject("room:d", "d", "q", via=lambda cid, q: asked.append(q) or True) is True
    assert m.inject("room:d", "d", "again", via=lambda cid, q: asked.append(q) or True) is False
    assert sent == ["first"] and asked == ["q"]


def test_the_finished_cascade_stays_quiet_after_the_announced_nudge_and_push_unfinished_says_it_acted(bridge):
    src = _src("rigcore/loop.py")
    assert 'p.spoke = bool(_guard("announced nudge:", 140, _nudges.nudge_announced, *p.ids, evs))' in src
    cascade = src.split("def _push_finished_turn(p):", 1)[1].split("\ndef ", 1)[0]
    assert 'p.status == "finished" and p.fresh and not p.spoke' in cascade
    assert 'acted = bool(_guard("unfinished:", 120, _nudges.push_unfinished, *p.ids))' in cascade
    m = bridge.module
    m.tasks_of_last_tracker = lambda cid, with_stamp=False: ([("◻️", "write the test")], "2026-10-04T10:00:00")
    m.last_user_stamp = lambda cid: "2026-10-04T09:00:00"
    m.inject = lambda key, cid, text, via=None: True
    m.say = lambda *a, **kw: None
    assert m.push_unfinished("room:c", "c", None, None) is True
    m.inject = lambda key, cid, text, via=None: False
    m.STATE.pop("finish_pushes", None)
    assert m.push_unfinished("room:c", "c", None, None) is False


def test_loop_advice_commit_guard_and_silent_finish_go_through_the_one_door():
    src = _src("rigcore/supervise/stall.py") + _src("rigcore/supervise/nudges.py")
    for name in ("stuck_recover", "commit_progress_recover", "nudge_silent_finish"):
        body = src.split("def %s(" % name, 1)[1].split("\ndef ", 1)[0]
        assert "send_message(" not in body and "inject(" in body, name
    assert "inject(key, cid, _i18n.tr(\"silent_finish\"), via=ask_agent)" in src


def test_the_rewritten_model_texts_hold_no_ukrainian():
    for rel, names in CLEAN.items():
        found = model_cyrillic(_src(rel), only=set(names))
        # take_reviews keeps its person-facing panel lines ("Дозволено з панелі") in `text`; none reach the room
        if rel == "studio-bridge/bridge.py":
            found.pop("take_reviews", None)
        assert not found, (rel, found)


def test_ukrainian_model_text_does_not_grow_anywhere():
    """A ratchet over every function that sends to a room: its count of Cyrillic literals outside person-facing
    calls may only fall. The baseline is the state after this change."""
    with io.open(RATCHET, encoding="utf-8") as handle:
        baseline = json.load(handle)
    for rel in baseline:
        now = {fn: len(lits) for fn, lits in model_cyrillic(_src(rel)).items()}
        for fn, count in now.items():
            assert count <= baseline[rel].get(fn, 0), (rel, fn, count, baseline[rel].get(fn, 0))
