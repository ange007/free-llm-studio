"""The running proxy lost three lanes overnight and nothing noticed for 12 hours (rig-model-2026-10-08).

Measured on 104: the proxy served 6 of 9 lanes while config.yaml had all 9; `litellm-reload` said "unchanged - no restart"
because it compared the file with its own record of what it last applied; `model-guard` got `400 Invalid model name` in
0.0 s on two lanes, called them dead and paused every room until midnight.

1. `gateway_store.write_config`: a writer cannot narrow the empty-lane refusal to its own plan (`lanes` only adds; `retire`
   is the explicit way out), and a lane that became an alias is still served.
2. `litellm-reload`: "unchanged" is decided against `/v1/models`; a name the file has and the router lacks restarts.
3. `tool_probe.lane_probe`: `400 Invalid model name` for a lane the file names reloads once and re-asks, and is a
   gateway verdict (never `dead`) when it persists; `model-guard` never pauses, denies or lowers a floor on it.
4. `model-guard` compares config.yaml with `/v1/models` every pass and tells the owner of a difference.
"""
import io
import json
import os
import sys
import urllib.error

import pytest
import yaml

import conftest

LITELLM = conftest.GATEWAY_DIR
sys.path.insert(0, LITELLM)
import tool_probe                                              # noqa: E402

STORE = os.path.join(LITELLM, "gateway_store.py")
GUARD = os.path.join(LITELLM, "model-guard")
PLAN = os.path.join(LITELLM, "model-plan")


def _row(name, model="prov/a"):
    return {"model_name": name, "litellm_params": {"model": model, "api_key": "os.environ/K"}}


def _config(*names, alias=None):
    cfg = {"model_list": [_row(n) for n in names], "router_settings": {"fallbacks": []}}
    if alias:
        cfg["router_settings"]["model_group_alias"] = alias
    return cfg


# ------------------------------------------------------------------------------------------------ 1. the store
@pytest.fixture
def store():
    return conftest._load_module_from_path(STORE, "gateway_store_lane_hole", {})


def _write_start(store, tmp_path, *names, alias=None):
    path = str(tmp_path / "config.yaml")
    store.write_config(_config(*names, alias=alias), "test", path=path, before={}, lanes=())
    return path


def test_a_writer_cannot_narrow_the_guard_to_its_own_plan(store, tmp_path):
    """The planner passed `lanes` = its plan + tiers; a served lane outside them (review) could vanish silently."""
    path = _write_start(store, tmp_path, "code", "review", "reasoning")
    with pytest.raises(store.Refused) as refusal:
        store.write_config(_config("code"), "model-plan", path=path, lanes={"code"}, preserve_order=False)
    assert "review" in refusal.value.args[0][0] and "reasoning" in refusal.value.args[0][0]
    assert len(yaml.safe_load(open(path, encoding="utf-8"))["model_list"]) == 3, "nothing was written"


def test_retire_is_the_one_way_to_remove_a_served_lane(store, tmp_path):
    path = _write_start(store, tmp_path, "code", "review", "queue")
    store.write_config(_config("code", "review"), "model-plan", path=path, lanes={"code"}, preserve_order=False,
                       retire={"queue"})
    assert [r["model_name"] for r in yaml.safe_load(open(path, encoding="utf-8"))["model_list"]] == ["code", "review"]


def test_every_writer_is_covered_not_only_the_planner(store, tmp_path):
    path = _write_start(store, tmp_path, "code", "review")
    with pytest.raises(store.Refused):
        store.update_config(lambda cfg: cfg.__setitem__("model_list", [r for r in cfg["model_list"]
                                                                       if r["model_name"] != "review"]),
                            "some-writer", path=path, lanes={"code"}, lock=False)


def test_a_lane_that_became_an_alias_is_still_served(store, tmp_path):
    path = _write_start(store, tmp_path, "code", "review")
    store.write_config(_config("code", alias={"review": "code"}), "test", path=path)
    assert "review" in store.served_names(yaml.safe_load(open(path, encoding="utf-8")))


def test_the_planner_hands_the_store_its_retired_lanes_and_asks_the_stores_question():
    source = conftest.model_plan_source()                  # the write path is `write.commit` now
    assert "retire={_settings.LAST_CHANCE_LANE, _settings.LEAD_LANE}" in source
    assert "gateway_store.guarded_lanes(before, lanes, {_settings.LAST_CHANCE_LANE, _settings.LEAD_LANE})" in source


# ------------------------------------------------------------------------------------------------ 2. litellm-reload
class _Result:
    def __init__(self, stdout=""):
        self.stdout, self.stderr, self.returncode = stdout, "", 0


def _reload_rig(litellm_reload, monkeypatch, tmp_path, served, state_extra=None):
    """A file naming code+review+reasoning, a state whose hash matches it, a router listing `served`."""
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(_config("code", "review", "reasoning")))
    hard, parts = litellm_reload.digest(), litellm_reload.digest_parts()
    state = {"hash": hard, "parts": parts, "digest_version": litellm_reload.DIGEST_VERSION, "restarted_at": 0}
    state.update(state_extra or {})
    litellm_reload.save(state)
    restarted = []

    def run(argv, **kwargs):
        if argv[:2] == ["systemctl", "restart"]:
            restarted.append(True)
        elif argv[:3] == ["systemctl", "show", "-p"]:
            return _Result("150s")
        return _Result()
    monkeypatch.setattr(litellm_reload.subprocess, "run", run)
    monkeypatch.setattr(litellm_reload, "names_served", lambda: set(served))
    monkeypatch.setattr(litellm_reload, "requests_in_flight", lambda: 0)
    monkeypatch.setattr(litellm_reload, "lanes_missing_from_router", lambda: [])
    monkeypatch.setattr(litellm_reload, "ready", lambda seconds: True)
    monkeypatch.setattr(sys, "argv", ["litellm-reload", "--why", "planner wrote the lanes back"])
    return restarted


def test_a_file_the_router_does_not_fully_serve_is_not_unchanged(litellm_reload, monkeypatch, tmp_path):
    restarted = _reload_rig(litellm_reload, monkeypatch, tmp_path, served={"code"})
    assert litellm_reload.main() == 0
    assert restarted, "the hash matched but the proxy lacks review and reasoning: that is a restart"
    assert litellm_reload.load()["unserved"] == ["reasoning", "review"], "what a restart did not fix is not drift next time"


def test_a_router_that_matches_the_file_is_not_restarted(litellm_reload, monkeypatch, tmp_path):
    restarted = _reload_rig(litellm_reload, monkeypatch, tmp_path, served={"code", "review", "reasoning", "extra"})
    assert litellm_reload.main() == 0
    assert not restarted, "no extra restarts when the proxy truly serves what the file names"


def test_a_name_the_proxy_never_lists_does_not_restart_in_a_loop(litellm_reload, monkeypatch, tmp_path):
    """It was still missing right after the last restart (`unserved` in the state): not drift."""
    restarted = _reload_rig(litellm_reload, monkeypatch, tmp_path, served={"code", "review"},
                            state_extra={"unserved": ["reasoning"]})
    assert litellm_reload.main() == 0
    assert not restarted


def test_an_unreachable_router_is_not_drift(litellm_reload, monkeypatch, tmp_path):
    restarted = _reload_rig(litellm_reload, monkeypatch, tmp_path, served=set())
    monkeypatch.setattr(litellm_reload, "names_served", lambda: None)
    assert litellm_reload.main() == 0
    assert not restarted


# ------------------------------------------------------------------------------------------------ 3. the probe
LANE_CONFIG = "model_list:\n- model_name: code\n  litellm_params:\n    model: prov/head\n    weight: 100\n"
INVALID = b'{"error": "/chat/completions: Invalid model name passed in model=code. Call `/v1/models`"}'


class _Reply:
    headers = {"x-litellm-model-name": "prov/head"}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, *a):
        message = {"tool_calls": [{"function": {"name": tool_probe.TOOL_NAME,
                                                "arguments": {f: "x" for f in tool_probe.required_fields()}}}]}
        return json.dumps({"choices": [{"message": message}]}).encode()


def _http(code, body):
    return urllib.error.HTTPError("http://proxy.test", code, "x", {}, io.BytesIO(body))


@pytest.fixture
def probe_rig(tmp_path, monkeypatch):
    for name in ("RELIABILITY_FILE", "ANSWER_SEEN_FILE", "PROBE_FILE"):
        monkeypatch.delenv(name, raising=False)
    config = tmp_path / "config.yaml"
    config.write_text(LANE_CONFIG)
    policy = tmp_path / "providers.yaml"
    policy.write_text("{}\n")
    reloads, answers = [], []

    def urlopen(request, timeout=None):
        item = answers.pop(0) if len(answers) > 1 else answers[0]
        if isinstance(item, BaseException):
            raise item
        return item
    monkeypatch.setattr(tool_probe.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(tool_probe, "reload_for_missing_lane", lambda lane: reloads.append(lane) or True)
    return {"config": str(config), "policy": str(policy), "reloads": reloads, "answers": answers}


def _ask(rig, lane="code"):
    return tool_probe.lane_probe(lane, "tok", 0, 5, config=rig["config"], policy=rig["policy"], proxy="http://proxy.test")


def test_invalid_model_name_for_a_named_lane_reloads_once_and_the_lane_then_answers(probe_rig):
    probe_rig["answers"][:] = [_http(400, INVALID), _Reply()]
    result = _ask(probe_rig)
    assert result[0] == "ok" and probe_rig["reloads"] == ["code"]


def test_invalid_model_name_that_persists_is_a_gateway_verdict_never_dead(probe_rig):
    probe_rig["answers"][:] = [_http(400, INVALID), _http(400, INVALID)]
    result = _ask(probe_rig)
    assert result[0] == "gateway" and not result.answers
    assert probe_rig["reloads"] == ["code"], "one reload, not one per probe"


def test_invalid_model_name_for_a_lane_the_file_does_not_name_is_left_alone(probe_rig):
    probe_rig["answers"][:] = [_http(400, INVALID)]
    result = _ask(probe_rig, lane="ghost")
    assert result[0] == "dead" and probe_rig["reloads"] == []


def test_an_ordinary_refusal_is_not_a_reload(probe_rig):
    probe_rig["answers"][:] = [_http(429, b"rate limited")]
    assert _ask(probe_rig)[0] == "dead" and probe_rig["reloads"] == []


# ------------------------------------------------------------------------------------------------ 3b/4. model-guard
def _guard(names, **extra):
    return conftest.load_symbols_from_script(GUARD, names=names, extra_globals=extra)


def test_the_guard_does_not_judge_lanes_on_a_gateway_verdict():
    said = []
    rows = {"code": {"verdict": "gateway", "detail": "gateway: Invalid model name"},
            "review": {"verdict": "gateway", "detail": "gateway: Invalid model name"}}
    ns = _guard(["measure_guarded"], LANES=("code", "review"), measure=lambda token: rows, say=said.append,
                proxy_ready=lambda: True, gateway_fault=lambda detail: False, confirm_gateway=lambda why: True)
    got, down = ns["measure_guarded"]("tok")
    assert down is True, "gateway_down: no deny, no floor change, no pause is written from these rows"
    assert any("[!!]" in line and "code" in line for line in said)


def test_the_guard_tells_the_owner_when_the_file_and_the_router_differ():
    said = []

    class Probe:
        @staticmethod
        def unserved_names(token, config=None, proxy=None):
            return ["code", "review"]
    ns = _guard(["check_served_lanes"], tool_probe=Probe, say=said.append, CONFIG="c", PROXY="p",
                gateway_store=conftest._load_module_from_path(STORE, "gateway_store_serving", {}))
    assert ns["check_served_lanes"]("tok") == ["code", "review"]
    assert said and said[0].startswith("[!!]"), "a [!!] line is what rig-notify carries at exit"


def test_the_guard_is_silent_when_they_match_or_the_router_cannot_be_asked():
    said = []

    class Probe:
        answer = []

        @classmethod
        def unserved_names(cls, token, config=None, proxy=None):
            return cls.answer
    ns = _guard(["check_served_lanes"], tool_probe=Probe, say=said.append, CONFIG="c", PROXY="p",
                gateway_store=conftest._load_module_from_path(STORE, "gateway_store_serving", {}))
    assert ns["check_served_lanes"]("tok") == []
    Probe.answer = None
    assert ns["check_served_lanes"]("tok") == []
    assert not said


def test_unserved_names_compares_the_file_with_models(tmp_path, monkeypatch):
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(_config("code", "review", alias={"claude-x": "code"})))

    class Listing:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, *a):
            return json.dumps({"data": [{"id": "code"}, {"id": "claude-x"}]}).encode()
    monkeypatch.setattr(tool_probe.urllib.request, "urlopen", lambda request, timeout=None: Listing())
    assert tool_probe.unserved_names("tok", config=str(tmp_path / "config.yaml"), proxy="http://p") == ["review"]
    monkeypatch.setattr(tool_probe.urllib.request, "urlopen", lambda request, timeout=None: (_ for _ in ()).throw(OSError()))
    assert tool_probe.unserved_names("tok", config=str(tmp_path / "config.yaml"), proxy="http://p") is None
