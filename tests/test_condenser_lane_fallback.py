"""2026-10-11: room 95f97f28 crossed its condenser limit right after a goal POST and produced nothing for 46 minutes.
Its 7.8-11.1k-token summary went to the `condense` lane, whose links are mostly 6k-window models or out of quota;
the SDK retried each summary 5 times over the gateway's 240 s chain and then ran a 5-attempt hard reset the same way,
with the agent blocked inside `acondense`. `canvas_ui_tool._apply_condenser_fallback` tries the lane once and then
asks the room's own model. The SDK is not importable in the test environment, so the condenser it patches is a
stand-in with the SDK's control flow; the patch itself is the real source text.
"""
import asyncio
import dataclasses
import logging
import os
import sys
import types

import pytest

import conftest

TOOL = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "canvas-workspace", "rig-tools", "canvas_ui_tool.py")
LANE = "litellm_proxy/condense"


class NoCondensationAvailableException(Exception):
    pass


@dataclasses.dataclass
class FakeLLM:
    model: str
    num_retries: int = 5
    stream: bool = False
    requires_streaming: bool = False
    usage_id: str = "agent"
    fails: bool = False

    def model_copy(self, update=None):
        return dataclasses.replace(self, **(update or {}))


class FakeCondenser:
    """The SDK's shape: the summary raises NoCondensationAvailableException `from` the LLM error; nothing to forget
    raises it with no cause; the hard reset loops and answers None when every attempt failed."""

    calls = []

    def __init__(self, llm, nothing_to_forget=False):
        self.llm, self.nothing_to_forget = llm, nothing_to_forget

    def model_copy(self, update=None):
        copy = FakeCondenser(self.llm, self.nothing_to_forget)
        copy.__dict__.update(update or {})
        return copy

    def _summary(self):
        FakeCondenser.calls.append((self.llm.model, self.llm.num_retries, self.llm.usage_id, self.llm.stream))
        if self.llm.fails:
            try:
                raise RuntimeError("429 No deployments available")
            except RuntimeError as error:
                raise NoCondensationAvailableException("Summarization LLM call failed: %s" % error) from error
        return "summary by " + self.llm.model

    def _get(self):
        if self.nothing_to_forget:
            raise NoCondensationAvailableException("Cannot condense 0 events.")
        return self._summary()

    def _reset(self):
        try:
            return self._summary()
        except NoCondensationAvailableException:
            return None

    # Each public method is its own path, as in the SDK (the async ones never call the sync ones).
    def get_condensation(self, view, agent_llm=None):
        return self._get()

    async def aget_condensation(self, view, agent_llm=None):
        return self._get()

    def hard_context_reset(self, view, agent_llm=None):
        return self._reset()

    async def ahard_context_reset(self, view, agent_llm=None):
        return self._reset()


@pytest.fixture
def patched(monkeypatch):
    class Condenser(FakeCondenser):
        pass

    Condenser.calls = FakeCondenser.calls = []
    ns = conftest.load_symbols_from_script(TOOL, ["CONDENSER_LANE_RETRIES", "_apply_condenser_fallback"],
                                           extra_globals={"_logger": logging.getLogger("rig-test")})
    condenser_pkg = types.ModuleType("openhands.sdk.context.condenser")
    condenser_pkg.LLMSummarizingCondenser = Condenser
    base = types.ModuleType("openhands.sdk.context.condenser.base")
    base.NoCondensationAvailableException = NoCondensationAvailableException
    for name, module in (("openhands", types.ModuleType("openhands")),
                         ("openhands.sdk", types.ModuleType("openhands.sdk")),
                         ("openhands.sdk.context", types.ModuleType("openhands.sdk.context")),
                         ("openhands.sdk.context.condenser", condenser_pkg),
                         ("openhands.sdk.context.condenser.base", base)):
        monkeypatch.setitem(sys.modules, name, module)
    assert "room's model" in ns["_apply_condenser_fallback"](LANE)
    return ns, Condenser


def _room():
    return FakeLLM(model="litellm_proxy/plan", stream=True, usage_id="agent")


def test_a_lane_that_cannot_summarise_is_tried_once_then_the_room_model_writes_it(patched):
    _, Condenser = patched
    condenser = Condenser(FakeLLM(model=LANE, usage_id="condenser", fails=True))
    assert asyncio.run(condenser.aget_condensation([], agent_llm=_room())) == "summary by litellm_proxy/plan"
    assert Condenser.calls == [(LANE, 0, "condenser", False),                     # one try on the lane, no SDK retries
                               ("litellm_proxy/plan", 5, "condenser", False)]     # room model, condenser's usage, no stream
    assert condenser.llm.num_retries == 5                                         # the stored condenser is not changed


def test_a_working_lane_is_used_once_and_the_room_model_is_not_asked(patched):
    _, Condenser = patched
    assert Condenser(FakeLLM(model=LANE)).get_condensation([], agent_llm=_room()) == "summary by " + LANE
    assert len(Condenser.calls) == 1


def test_nothing_to_forget_is_the_sdk_error_not_a_reason_to_spend_the_room_model(patched):
    _, Condenser = patched
    with pytest.raises(NoCondensationAvailableException, match="0 events"):
        asyncio.run(Condenser(FakeLLM(model=LANE), nothing_to_forget=True).aget_condensation([], agent_llm=_room()))
    assert Condenser.calls == []


def test_the_hard_reset_goes_straight_to_the_room_model(patched):
    _, Condenser = patched
    condenser = Condenser(FakeLLM(model=LANE, usage_id="condenser", fails=True))
    assert asyncio.run(condenser.ahard_context_reset([], agent_llm=_room())) == "summary by litellm_proxy/plan"
    assert condenser.hard_context_reset([], agent_llm=_room()) == "summary by litellm_proxy/plan"
    assert {call[0] for call in Condenser.calls} == {"litellm_proxy/plan"}


def test_a_condenser_on_the_room_model_or_without_an_agent_llm_is_the_sdk_as_it_was(patched):
    _, Condenser = patched
    with pytest.raises(NoCondensationAvailableException):
        Condenser(FakeLLM(model="litellm_proxy/plan", fails=True)).get_condensation([], agent_llm=_room())
    with pytest.raises(NoCondensationAvailableException):
        Condenser(FakeLLM(model=LANE, fails=True)).get_condensation([], agent_llm=None)
    assert Condenser.calls == [("litellm_proxy/plan", 5, "agent", False), (LANE, 0, "agent", False)]


def test_a_second_apply_does_not_stack_and_a_missing_sdk_leaves_the_server_starting(patched, monkeypatch):
    ns, _ = patched
    assert ns["_apply_condenser_fallback"](LANE) == "already applied"
    monkeypatch.delitem(sys.modules, "openhands.sdk.context.condenser.base")
    monkeypatch.setitem(sys.modules, "openhands.sdk.context.condenser", types.ModuleType("openhands.sdk.context.condenser"))
    assert "left unpatched" in ns["_apply_condenser_fallback"](LANE)
