"""2026-10-20, room e13dab9e (pie-js-32 stage 3): the SDK's `/goal` judge rendered every event of the conversation into one prompt,
295,006 tokens (about 1.5M characters) against a lane whose links hold 262k. It failed 13 times (240 s each), the goal went
`interrupted` and the room, which had already said `done`, was treated as unfinished. `canvas_ui_tool._apply_goal_judge_bound`
keeps the judge's transcript inside a budget: a small one goes through the SDK untouched, a large one is judged on the
condensed view the agent itself sees, every turn clipped, the oldest middle turns left out. The SDK is not importable in the
test environment, so `judge.py` and `controller.py` are stand-ins with the SDK's control flow; the patch is the real source text.
"""
import logging
import os
import sys
import types

import conftest
import pytest

TOOL = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "canvas-workspace", "rig-tools", "canvas_ui_tool.py")
NAMES = ["GOAL_JUDGE_CHARS", "GOAL_JUDGE_TURN_CHARS", "GOAL_JUDGE_LAST_CHARS", "_goal_judge_budget", "_clip_turn",
         "_bound_turns", "_apply_goal_judge_bound"]
CHARS_PER_TOKEN = 5.1                      # measured on the e13dab9e prompt: 1.5M characters, 295k tokens

# What judge.py and controller.py do, in the SDK's own order (openhands-sdk 1.49.3).
JUDGE_SRC = '''
JUDGE_PROMPT = "AUDIT <objective>{objective}</objective> <transcript>{transcript}</transcript>"

def judge_goal(judge_llm, objective, events):
    convertible = [e for e in events if isinstance(e, LLMConvertibleEvent)]
    transcript = _render_transcript(convertible)
    prompt = JUDGE_PROMPT.format(objective=objective, transcript=transcript)
    judge_llm.prompts.append(prompt)
    return "verdict"

def _render_transcript(events):
    turns = [(msg.role, text) for msg in LLMConvertibleEvent.events_to_messages(list(events))
             if msg.role != "system" and (text := "\\n".join(content_to_str(msg.content)).strip())]
    return "\\n\\n".join(f"{role}: {text}" for role, text in turns)
'''
CONTROLLER_SRC = '''
class GoalController:
    def __init__(self, objective, judge_llm):
        self.objective, self.judge_llm = objective, judge_llm

    def on_run_finished(self, events):
        return judge_goal(self.judge_llm, self.objective, events)
'''


class Convertible:
    def __init__(self, role, text, forgotten=False):
        self.role, self.text, self.forgotten = role, text, forgotten

    @staticmethod
    def events_to_messages(events):
        return [types.SimpleNamespace(role=e.role, content=[e.text]) for e in events]


class Llm:
    def __init__(self):
        self.prompts = []


class View:
    """What the agent is shown: the forgotten events gone, one summary where they were."""
    calls = 0

    def __init__(self, events):
        self.events = events

    @staticmethod
    def from_events(events):
        View.calls += 1
        kept = [e for e in events if not e.forgotten]
        gone = len(events) - len(kept)
        return View(([Convertible("user", "SUMMARY of %d earlier events" % gone)] if gone else []) + kept)


def _install(monkeypatch):
    View.calls = 0
    modules = {n: types.ModuleType(n) for n in (
        "openhands", "openhands.sdk", "openhands.sdk.conversation", "openhands.sdk.conversation.goal",
        "openhands.sdk.conversation.goal.judge", "openhands.sdk.conversation.goal.controller", "openhands.sdk.event",
        "openhands.sdk.llm", "openhands.sdk.context", "openhands.sdk.context.view")}
    modules["openhands.sdk.event"].LLMConvertibleEvent = Convertible
    modules["openhands.sdk.llm"].content_to_str = lambda content: list(content)
    modules["openhands.sdk.context.view"].View = View
    judge, controller = modules["openhands.sdk.conversation.goal.judge"], modules["openhands.sdk.conversation.goal.controller"]
    return modules, judge, controller


def _fresh(monkeypatch, patch=True):
    modules, judge, controller = _install(monkeypatch)
    judge.__dict__.update(LLMConvertibleEvent=Convertible, content_to_str=lambda content: list(content))
    exec(JUDGE_SRC, judge.__dict__)
    controller.judge_goal = judge.judge_goal                          # `from ...judge import judge_goal`: a name of its own
    exec(CONTROLLER_SRC, controller.__dict__)
    goal = modules["openhands.sdk.conversation.goal"]
    goal.judge, goal.controller, goal.judge_goal = judge, controller, judge.judge_goal
    modules["openhands.sdk.conversation"].goal = goal
    for name, module in modules.items():
        monkeypatch.setitem(sys.modules, name, module)
    ns = conftest.load_symbols_from_script(TOOL, NAMES, extra_globals={"_logger": logging.getLogger("rig-test"), "os": os})
    monkeypatch.delenv("RIG_GOAL_JUDGE_CHARS", raising=False)
    if patch:
        assert ns["_apply_goal_judge_bound"]().startswith("patched")
    return ns, controller


def _transcript(tokens, observation_chars=50000):
    """A room's conversation of about `tokens` tokens: the task, then actions and 50 KB observations, then the closing report."""
    events = [Convertible("user", "TASK pie-js-32: reuse the cache on scrub. DONE WHEN: run_unit_spec green")]
    total = 0
    index = 0
    while total < tokens * CHARS_PER_TOKEN:
        events.append(Convertible("assistant", "step %d: read the file" % index))
        out = ("line %d of output " % index) * (observation_chars // 20)
        events.append(Convertible("tool", out))
        total += len(out) + 30
        index += 1
    events.append(Convertible("assistant", "FINAL REPORT: reuse cache done, 5 passed"))
    return events


def test_the_judge_input_of_a_300k_token_transcript_stays_under_the_budget(monkeypatch):
    ns, controller = _fresh(monkeypatch)
    llm = Llm()
    events = _transcript(300_000)
    assert sum(len(e.text) for e in events) > 1_400_000                       # the measured size of the failing prompt
    assert controller.GoalController("the goal", llm).on_run_finished(events) == "verdict"
    (prompt,) = llm.prompts
    assert len(prompt) <= ns["GOAL_JUDGE_CHARS"] + 400                        # the budget plus the judge's own prompt frame
    assert len(prompt) / CHARS_PER_TOKEN < 45_000                             # under what the agent's own calls get through
    assert "TASK pie-js-32" in prompt and "FINAL REPORT: reuse cache done" in prompt     # the task and the closing report survive
    assert "earlier turns left out" in prompt and "characters cut" in prompt


def test_the_original_judge_function_is_replaced_in_every_place_that_holds_it(monkeypatch):
    ns, controller = _fresh(monkeypatch)
    goal = sys.modules["openhands.sdk.conversation.goal"]
    judge = sys.modules["openhands.sdk.conversation.goal.judge"]
    assert controller.judge_goal is judge.judge_goal is goal.judge_goal
    assert judge._rig_goal_judge_bound is True


def test_a_transcript_inside_the_budget_is_the_sdk_as_it_was(monkeypatch):
    ns, controller = _fresh(monkeypatch)
    plain, plain_controller = _fresh_unpatched(monkeypatch)
    events = [Convertible("user", "do it"), Convertible("assistant", "did it"), Convertible("tool", "x" * 3000)]
    llm, expected = Llm(), Llm()
    controller.GoalController("g", llm).on_run_finished(events)
    plain_controller.GoalController("g", expected).on_run_finished(events)
    assert llm.prompts == expected.prompts
    assert View.calls == 0                                                    # the whole conversation, not the condensed view


def _fresh_unpatched(monkeypatch):
    ns, controller = _fresh(monkeypatch, patch=False)
    return ns, controller


def test_a_large_transcript_is_judged_on_the_condensed_view_the_agent_sees(monkeypatch):
    ns, controller = _fresh(monkeypatch)
    old = [Convertible("assistant", "OLD FORGOTTEN " + "z" * 400, forgotten=True) for _ in range(300)]
    events = old + _transcript(40_000, observation_chars=20000)
    llm = Llm()
    controller.GoalController("g", llm).on_run_finished(events)
    assert View.calls == 1
    assert "SUMMARY of 300 earlier events" in llm.prompts[0] and "OLD FORGOTTEN" not in llm.prompts[0]


def test_a_view_that_fails_still_leaves_the_prompt_bounded(monkeypatch):
    ns, controller = _fresh(monkeypatch)
    monkeypatch.setattr(View, "from_events", staticmethod(lambda events: (_ for _ in ()).throw(RuntimeError("no view"))))
    llm = Llm()
    controller.GoalController("g", llm).on_run_finished(_transcript(300_000))
    assert len(llm.prompts[0]) <= ns["GOAL_JUDGE_CHARS"] + 400


def test_a_failing_per_turn_render_still_cuts_the_text_to_the_budget(monkeypatch):
    """The per-turn bound imports `content_to_str` itself; the SDK's own render (which runs first) keeps the one it has."""
    ns, controller = _fresh(monkeypatch)

    def broken(content):
        raise RuntimeError("no content")

    monkeypatch.setattr(sys.modules["openhands.sdk.llm"], "content_to_str", broken)
    llm = Llm()
    controller.GoalController("g", llm).on_run_finished(_transcript(300_000))
    assert len(llm.prompts[0]) <= ns["GOAL_JUDGE_CHARS"] + 400


def test_the_budget_is_a_setting_with_a_default(monkeypatch):
    ns, controller = _fresh(monkeypatch)
    assert ns["_goal_judge_budget"]() == ns["GOAL_JUDGE_CHARS"] == 120000
    monkeypatch.setenv("RIG_GOAL_JUDGE_CHARS", "30000")
    assert ns["_goal_judge_budget"]() == 30000
    llm = Llm()
    controller.GoalController("g", llm).on_run_finished(_transcript(40_000, observation_chars=8000))
    assert len(llm.prompts[0]) <= 30000 + 400
    for bad in ("", "0", "-5", "many"):
        monkeypatch.setenv("RIG_GOAL_JUDGE_CHARS", bad)
        assert ns["_goal_judge_budget"]() == 120000


def test_bound_turns_keeps_the_first_the_newest_and_says_what_it_left_out(monkeypatch):
    ns, _ = _fresh(monkeypatch)
    bound = ns["_bound_turns"]
    turns = [("user", "FIRST")] + [("tool", "m%d " % i + "x" * 3000) for i in range(100)] + [("assistant", "LAST")]
    text = bound(turns, 20000)
    assert len(text) <= 20000
    assert text.startswith("user: FIRST") and text.endswith("assistant: LAST")
    assert "earlier turns left out" in text and "m99 " in text and "m0 " not in text
    assert bound([], 100) == ""
    assert bound([("user", "short")], 100) == "user: short"
    one = bound([("user", "a"), ("assistant", "b" * 50_000)], 5000)           # the newest alone over the budget: still bounded
    assert len(one) <= 5000


def test_a_missing_sdk_or_a_second_apply_leaves_the_server_starting(monkeypatch):
    ns, _ = _fresh(monkeypatch)
    assert ns["_apply_goal_judge_bound"]() == "already applied"
    monkeypatch.setitem(sys.modules, "openhands.sdk.conversation.goal", types.ModuleType("openhands.sdk.conversation.goal"))
    monkeypatch.delitem(sys.modules, "openhands.sdk.conversation.goal.judge")
    assert "left unpatched" in ns["_apply_goal_judge_bound"]()


def test_the_patch_is_registered_at_startup_ahead_of_the_images_own_module():
    text = open(TOOL, encoding="utf-8").read()
    assert '_logger.warning("[rig] goal judge: %s", _apply_goal_judge_bound())' in text
    assert text.index("_apply_goal_judge_bound())") < text.index("exec(compile(_source")        # before the image's own module runs
