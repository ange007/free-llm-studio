"""`chain_deadline.py` enforces its wall clock (rig-model-2026-10-03-gateway-chains-overrun-and-strong-repeats-
the-room-model, item 1).

Measured on LXC 104, journal 10-01..10-03: 1,059 `chain_deadline` stops, 327 of them "362 s of this request's
240 s spent after 1 attempt(s)", the dominant case. A `strong` row has `timeout: 120`; 362 = three 120 s tries
inside ONE `Router.make_call`, which the module neither counted nor clamped. Cause, reproduced on the gateway
with the installed litellm 1.99.0 against a server that never answers (5 s timeout, one deployment): the
`nvidia_nim/` route opened three connections per attempt (0.3 s, 5.8 s, 11.6 s), `openrouter/` and `mistral/`
one. LiteLLM routes `nvidia_nim` through its OpenAI handler and drops `max_retries` there, so the OpenAI SDK's
own default (2 retries on a timeout) ran underneath the router: a call's `max_retries=0` and a row's
`max_retries: 0` both left the client at 2.

litellm is not installed where the suite runs, so the Router and the OpenAI handler are small stand-ins that
keep the two properties the module relies on: `make_call` is where an attempt starts, and the handler builds the
SDK client from keyword arguments. The live proof is the connection count against a hanging server, in the
task file's Outcome."""
import asyncio
import os
import sys
import time
import types

import conftest
import pytest

PATH = os.path.join(conftest.REPO_ROOT, "core", "litellm", "chain_deadline.py")


class Timeout(Exception):
    def __init__(self, message="", model="", llm_provider=""):
        super().__init__(message)
        self.message = message


def _stand_ins(monkeypatch):
    fake = types.ModuleType("litellm")
    fake.Timeout = Timeout
    integrations = types.ModuleType("litellm.integrations")
    custom = types.ModuleType("litellm.integrations.custom_logger")
    custom.CustomLogger = type("CustomLogger", (), {})
    router_mod = types.ModuleType("litellm.router")

    class Router:
        async def make_call(self, original_function, *args, **kwargs):
            return await original_function(*args, **kwargs)

        def _get_timeout(self, kwargs, data):
            return kwargs.get("row_timeout")

        def _time_to_sleep_before_retry(self, e, *args, **kwargs):
            return 0.0

        async def async_function_with_fallbacks_common_utils(self, e, *args, **kwargs):
            return None

    router_mod.Router = Router
    llms = types.ModuleType("litellm.llms")
    openai_pkg = types.ModuleType("litellm.llms.openai")
    openai_mod = types.ModuleType("litellm.llms.openai.openai")

    class OpenAIChatCompletion:
        built = []

        def _get_openai_client(self, is_async, api_key=None, api_base=None, api_version=None,
                               timeout=None, max_retries=2, organization=None, client=None, shared_session=None):
            OpenAIChatCompletion.built.append(max_retries)
            return object()

    openai_mod.OpenAIChatCompletion = OpenAIChatCompletion
    fake.integrations, fake.router, fake.llms = integrations, router_mod, llms
    for name, module in (("litellm", fake), ("litellm.integrations", integrations),
                         ("litellm.integrations.custom_logger", custom), ("litellm.router", router_mod),
                         ("litellm.llms", llms), ("litellm.llms.openai", openai_pkg),
                         ("litellm.llms.openai.openai", openai_mod)):
        monkeypatch.setitem(sys.modules, name, module)
    return Router, OpenAIChatCompletion


def _load(monkeypatch, **env):
    Router, Handler = _stand_ins(monkeypatch)
    module = conftest._load_module_from_path(PATH, "chain_deadline", env)
    return module, Router, Handler


def test_the_openai_sdk_is_not_left_to_retry_a_timed_out_attempt_on_its_own(monkeypatch):
    _module, _Router, Handler = _load(monkeypatch)
    handler = Handler()
    handler._get_openai_client(True, "k", "http://x", None, 120, 2)          # positional, as an old caller
    handler._get_openai_client(is_async=True, api_key="k", max_retries=2)    # keyword, as the handler does
    handler._get_openai_client(is_async=True, api_key="k")                   # left to the default of 2
    handler._get_openai_client(is_async=False, api_key="k", max_retries=5)   # even a caller that asks for more
    assert Handler.built == [0, 0, 0, 0]


def test_loading_the_module_twice_wraps_the_client_builder_once(monkeypatch):
    Router, Handler = _stand_ins(monkeypatch)
    conftest._load_module_from_path(PATH, "chain_deadline", {})
    first = Handler._get_openai_client
    conftest._load_module_from_path(PATH, "chain_deadline", {})
    assert Handler._get_openai_client is first and first._rig_no_sdk_retries is True
    Handler()._get_openai_client(True)
    assert Handler.built == [0]


def _walk(module, router, links, num_retries, row_timeout):
    """The router's walk, as `async_function_with_retries` plus the fallback chain do it: every attempt of
    every link starts at `make_call`. The deployment never answers, so each attempt lasts as long as the
    timeout it is given."""
    meta = {}
    opened = []

    async def deployment(**kw):
        timeout = router._get_timeout(kw, {})
        opened.append(round(timeout, 2))
        await asyncio.sleep(timeout)
        raise Timeout("Request timed out")

    async def run():
        for link in links:
            for _attempt in range(1 + num_retries):
                try:
                    await router.make_call(deployment, model=link, metadata=meta, row_timeout=row_timeout)
                except Exception as error:               # noqa: BLE001
                    if getattr(error, "_rig_chain_stop", False):
                        return "stopped", error
        return "exhausted", None

    started = time.time()
    outcome, error = asyncio.run(run())
    return outcome, error, time.time() - started, opened


def test_a_slow_deployment_cannot_run_a_chain_past_its_budget_plus_one_attempt(monkeypatch):
    module, Router, _Handler = _load(monkeypatch, CHAIN_DEADLINE_SECONDS="1.0", CHAIN_MIN_LINK_SECONDS="0.1")
    outcome, error, elapsed, opened = _walk(module, Router(), ["strong", "strong-fb1", "strong-fb2"], 2, 0.4)
    assert outcome == "stopped", (outcome, opened)
    assert "of this request's" in str(error) and "not opening" in str(error)
    assert elapsed < 1.0 + 0.4 + 0.15, "budget 1.0 s plus one attempt's timeout 0.4 s, got %.2f s" % elapsed
    assert max(opened) <= 0.4 + 0.001, "no attempt asks for more than its row's timeout"
    assert opened[-1] < 0.4, "the attempt opened near the deadline is clamped to what is left: %s" % opened


def test_an_unbounded_row_is_cut_to_the_time_left(monkeypatch):
    module, Router, _Handler = _load(monkeypatch, CHAIN_DEADLINE_SECONDS="0.5", CHAIN_MIN_LINK_SECONDS="0.05")
    outcome, _error, elapsed, opened = _walk(module, Router(), ["code"], 0, 30.0)
    assert opened[0] <= 0.5 + 0.01 and elapsed < 0.8, (opened, elapsed)


def test_a_request_that_finishes_inside_the_budget_is_not_touched(monkeypatch):
    module, Router, _Handler = _load(monkeypatch, CHAIN_DEADLINE_SECONDS="5", CHAIN_MIN_LINK_SECONDS="0.1")
    router = Router()

    async def answers(**kw):
        return "ok"
    assert asyncio.run(router.make_call(answers, model="code", metadata={}, row_timeout=0.2)) == "ok"
    # the first attempt is never refused, even with a budget already spent
    spent = {"rig_chain": {"id": "x", "start": time.time() - 100, "deadline": time.time() - 90, "attempts": 0}}
    assert asyncio.run(router.make_call(answers, model="code", metadata=spent, row_timeout=0.2)) == "ok"


def test_a_call_with_no_metadata_gets_no_clock_invented(monkeypatch):
    module, Router, _Handler = _load(monkeypatch, CHAIN_DEADLINE_SECONDS="0.2")
    router = Router()

    async def answers(**kw):
        return kw
    assert asyncio.run(router.make_call(answers, model="code", row_timeout=9)) == {"model": "code", "row_timeout": 9}
    assert router._get_timeout({"row_timeout": 9}, {}) == 9


# --- the hang-cut line: the only evidence that a link was cut under its configured base (spend log has none) ---

def _hang_rows(tmp_path, monkeypatch, module):
    import yaml
    rows = [{"model_name": "strong-fb1", "litellm_params": {"model": "p/cut", "timeout": 0.2}, "model_info": {"adapt": {"base": 120}}},
            {"model_name": "strong-fb2", "litellm_params": {"model": "p/plain", "timeout": 0.2}},
            {"model_name": "strong-fb3", "litellm_params": {"model": "p/atbase", "timeout": 0.2}, "model_info": {"adapt": {"base": 0.2}}}]
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump({"model_list": rows}), encoding="utf-8")
    live = module.live_timeout
    monkeypatch.setattr(live, "CONFIG", str(path))
    monkeypatch.setattr(live, "_stamp", None)
    monkeypatch.setattr(live, "_checked", 0.0)


def _attempt(router, group, model, fail):
    async def deployment(**kw):
        value = router._get_timeout(kw, {"timeout": 0.2})
        await asyncio.sleep(0.01)
        if fail:
            raise Timeout("Request timed out")
        return value

    meta = {"deployment_model_name": group, "deployment": model}
    try:
        return asyncio.run(router.make_call(deployment, model=group, metadata=meta, row_timeout=0.2))
    except Timeout:
        return None


def test_a_timeout_under_a_hang_lowered_row_writes_one_hang_cut_line(monkeypatch, tmp_path, capsys):
    module, Router, _Handler = _load(monkeypatch, CHAIN_DEADLINE_SECONDS="5")
    _hang_rows(tmp_path, monkeypatch, module)
    _attempt(Router(), "strong-fb1", "p/cut", fail=True)
    lines = [line for line in capsys.readouterr().err.splitlines() if "hang-cut:" in line]
    assert lines == ["chain_deadline: hang-cut: group=strong-fb1 model=p/cut timeout=0.2 base=120"]


def test_no_hang_cut_line_for_a_success_a_row_without_a_lowered_timeout_or_a_row_at_its_base(monkeypatch, tmp_path, capsys):
    module, Router, _Handler = _load(monkeypatch, CHAIN_DEADLINE_SECONDS="5")
    _hang_rows(tmp_path, monkeypatch, module)
    router = Router()
    assert _attempt(router, "strong-fb1", "p/cut", fail=False) == 0.2          # answered inside its timeout
    _attempt(router, "strong-fb2", "p/plain", fail=True)                       # no recorded base
    _attempt(router, "strong-fb3", "p/atbase", fail=True)                      # timeout == base: not a hang cut
    assert "hang-cut:" not in capsys.readouterr().err
    _attempt(router, "strong-fb1", "p/cut", fail=True)                         # and a stale success left nothing pending
    assert capsys.readouterr().err.count("hang-cut:") == 1


# --- per-link latency: the spend-log row carries when the answering attempt began ---

def test_every_attempt_stamps_its_own_start_on_the_spend_log_tag(monkeypatch):
    module, Router, _Handler = _load(monkeypatch, CHAIN_DEADLINE_SECONDS="5", CHAIN_MIN_LINK_SECONDS="0.1")
    router, meta, seen = Router(), {"spend_logs_metadata": {"room": "r"}}, []

    async def answers(**kw):
        seen.append(dict(meta["spend_logs_metadata"]))
        await asyncio.sleep(0.05)
        return "ok"
    for link in ("strong", "strong-fb1"):
        asyncio.run(router.make_call(answers, model=link, metadata=meta))
    first, second = seen[0]["rig_link_start"], seen[1]["rig_link_start"]
    assert second >= first + 0.05 - 0.001, "the later attempt overwrites: the row belongs to the link that ended it"
    assert meta["spend_logs_metadata"]["room"] == "r"
    bare = {}
    asyncio.run(router.make_call(answers, model="strong", metadata=bare))
    assert "rig_link_start" in bare["spend_logs_metadata"]
