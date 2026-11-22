"""A local runtime that answers its port but refuses every model load is not placed in any lane, on the log's own evidence
(rig-model-2026-10-05-a-local-model-the-host-cannot-load-is-still-placed).

Measured 2026-10-05: `provider-state` said `ollama: working, calls 18, failed 18`; the proxy journal held 24 `Ollama_chatException`s in 12 h,
every one the runtime's memory guard answering 503 ("loading <model> at num_ctx 8192 needs about 4645 MB ... would leave 1231 MB - below the
floor of 4096 MB") - the hypervisor had 3.5-8.6 GB free and swap full, the model needs 8.7 GB free to load at the window the gateway asks. The log
(LiteLLM_SpendLogs, 2 days) held 30 failures and no answer for both local models. Nothing in the planner read that: `model-health` halved the score,
and the local model stayed the floor of every chain.

Tier 1: the real `plan_limits.served` (pure), the real `model-plan` on fixtures under `tmp_path`, and the real `provider-state` classification.
"""
import json
import os
import time

import yaml

import conftest
from test_last_chance import _model, _policy, _world

NOW = 1_800_000_000.0
KEY, MODEL = "-", "granite4:tiny-h"


def _pl():
    return conftest.load_plan_limits()


def _store():
    return {"version": 1, "plans": {}, "models": {}}


# ------------------------------------------------------------------------------------------------------ the rule

def test_a_model_that_never_answered_is_refused_and_held_then_asked_again_and_refused_only_on_new_failures():
    pl, store = _pl(), _store()
    assert pl.served(store, KEY, MODEL, "ollama", 0, 4, NOW) == (False, False), "four failures are not evidence"
    assert pl.served(store, KEY, MODEL, "ollama", 0, 18, NOW, "why") == (True, True)
    row = store["models"]["-|granite4:tiny-h"]
    assert row["usable"] is False and pl.unusable(pl.row_for(store, KEY, MODEL, NOW)) and row["refused_why"] == "why"
    assert pl.served(store, KEY, MODEL, "ollama", 0, 18, NOW + 600) == (True, False), "held: the same verdict, nothing rewritten"
    after = NOW + pl.REFUSAL_HOLD + 1
    assert pl.served(store, KEY, MODEL, "ollama", 0, 18, after) == (False, True), "hold over, nothing new failed: placed again"
    assert not pl.unusable(pl.row_for(store, KEY, MODEL, after))
    assert pl.served(store, KEY, MODEL, "ollama", 0, 18, after + 60) == (False, False)
    assert pl.served(store, KEY, MODEL, "ollama", 0, 19, after + 120) == (True, True), "it failed again when asked: refused again"


def test_a_model_that_has_answered_is_never_refused_and_a_lifted_verdict_leaves_no_trace_of_it():
    pl, store = _pl(), _store()
    assert pl.served(store, KEY, MODEL, "ollama", 3, 40, NOW) == (False, False), "one answer in 24 h is a runtime that works"
    assert pl.served(store, KEY, MODEL, "ollama", 0, 9, NOW) == (True, True)
    assert pl.served(store, KEY, MODEL, "ollama", 2, 9, NOW + 60) == (False, True)
    assert not any(k.startswith("refused_") for k in store["models"]["-|granite4:tiny-h"])
    assert pl.row_for(store, KEY, MODEL, NOW + 60).get("usable") is not False


def test_the_thresholds_are_the_callers_data():
    pl, store = _pl(), _store()
    assert pl.served(store, KEY, MODEL, "ollama", 0, 2, NOW, minimum=2, hold=60) == (True, True)
    assert store["models"]["-|granite4:tiny-h"]["refused_until"] == NOW + 60


def test_a_429_learned_zero_is_not_lifted_by_a_runtime_that_answers():
    pl, store = _pl(), _store()
    pl.record(store, KEY, MODEL, "ollama", {"requests": {"day": 0}}, NOW)
    assert pl.served(store, KEY, MODEL, "ollama", 5, 0, NOW) == (False, False)
    assert pl.unusable(store["models"]["-|granite4:tiny-h"])


# ------------------------------------------------------------------------------------------------------ the planner

TIERS = {"bulk": {"want": "throughput", "request_tokens": 6000, "min_quality": 30}}


def _health(module, ok, broken):
    attempts = ok + broken
    record = {"basket": "ollama_chat", "model": "qwen3:4b", "ok_24h": ok, "attempts_24h": attempts,
              "kinds_24h": {"broken": broken} if broken else {}, "ok_window": 0, "attempts_window": 0, "kinds_window": {}}
    with open(module.HEALTH_FILE, "w", encoding="utf-8") as handle:
        json.dump({"version": 2, "routes": {"ollama_chat|qwen3:4b": record}}, handle)


def _plan(tmp_path, monkeypatch, capsys, ok, broken, argv=("--apply", "--write", "--no-verify")):
    # every row states its output limit (`max_output`): a `<lane>-free` variant keeps only rows with a known card (core eligibility.states_card_limits),
    # and without one `--check` ends 1 on "lane(s) have no free model" - not the subject of this test
    catalogue = {"nim": [_model("nim", "nvidia/free-a", quality=80, max_output=8192), _model("nim", "nvidia/free-b", quality=75, max_output=8192)],
                 "ollama": [_model("ollama", "qwen3:4b", quality=60, context=8192, capacity=1000000, max_output=4096)]}
    pol = _policy(enabled=["nim", "ollama"], tiers=TIERS, local_floor="qwen3:4b", capacity={"nim": 5000})
    module, _run = _world(tmp_path, monkeypatch, capsys, catalogue, pol, argv=argv)
    _health(module, ok, broken)
    assert module.main() == 0, capsys.readouterr().out
    return module, capsys.readouterr().out


def _placed(module):
    cfg = yaml.safe_load(open(module.gateway_store.CONFIG, encoding="utf-8"))
    return {e["litellm_params"]["model"] for e in cfg["model_list"]}


def test_a_local_model_the_runtime_answered_none_of_is_placed_nowhere_and_the_plan_says_so(tmp_path, monkeypatch, capsys):
    module, out = _plan(tmp_path, monkeypatch, capsys, ok=0, broken=18)
    assert not any("qwen3:4b" in m for m in _placed(module)), _placed(module)
    line = next(l for l in out.splitlines() if "[!!]" in l and "ollama/qwen3:4b" in l)
    assert "not placed in any lane" in line and "answered 0 of 18 calls" in line and "asked again after" in line, line
    stored = json.load(open(module.plan_limits.FILE, encoding="utf-8"))["models"]["-|qwen3:4b"]
    assert stored["usable"] is False and stored["refused_broken"] == 18 and stored["provider"] == "ollama"


def test_a_local_model_that_answers_stays_the_floor_and_a_look_writes_no_verdict(tmp_path, monkeypatch, capsys):
    module, out = _plan(tmp_path, monkeypatch, capsys, ok=4, broken=18)
    # the fixture world is too small for the interactive lane (2 links on 1 provider, since 2026-10-25): its warning is not this test's subject
    assert any(m.endswith("qwen3:4b") for m in _placed(module)) and not [l for l in out.splitlines() if "[!!]" in l and "interactive" not in l]
    assert not os.path.exists(module.plan_limits.FILE)
    other = tmp_path / "look"
    other.mkdir()
    module, out = _plan(other, monkeypatch, capsys, ok=0, broken=18, argv=("--check", "--no-verify"))
    assert "[!!]" in out and "ollama/qwen3:4b" in out, "a look says it"
    assert not os.path.exists(module.plan_limits.FILE), "a look writes nothing"


def test_the_hold_comes_from_the_registrys_adapter_data(tmp_path, monkeypatch, capsys):
    registry = json.load(open(os.path.join(conftest.REPO_ROOT, "docs", "providers-registry.json"), encoding="utf-8"))
    adapter = next(p for p in registry["providers"] if p.get("access") == "local")["adapter"]
    assert adapter["refusal_hold"] > 0 and adapter["refusal_min_calls"] > 0
    assert registry == json.load(open(os.path.join(conftest.REPO_ROOT, "core", "litellm", "providers-registry.json"),
                                      encoding="utf-8")), "the two registry copies agree"


# ------------------------------------------------------------------------------------------------------ the report

def test_provider_state_calls_a_local_runtime_failing_when_it_answers_its_port_and_none_of_its_calls():
    source = open(os.path.join(conftest.REPO_ROOT, "core", "litellm", "provider-state"), encoding="utf-8").read()
    branch = source[source.index("elif local_state:"):source.index("elif not key_present:")]
    assert 'state == "working" and failed and failed >= calls' in branch and 'state = "failing"' in branch
