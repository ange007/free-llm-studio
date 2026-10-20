"""A change `litellm-reload` holds is in config.yaml and not served: probes and checks must read what the proxy serves.

Held rows (a `-fbN` row, a head that waits) make config.yaml differ from config.running.yaml, the copy the proxy was started
with. model-guard's `served_now()` / `head_params()` named the head the file says (a head the proxy never loaded), so a held
head change was denied or called dead at a route nobody was calling; model-repair's `alias_routes()` did the same for the
route it marks `--urgent`; and model-guard's `[!!] config.yaml names N name(s) the running proxy does not serve` fired for every
held `-fbN` row. All of them now read `gateway_store.serving_path()`.
"""
import io
import os
import re

import conftest

LITELLM = conftest.GATEWAY_DIR


def _config(path, head):
    path.write_text("model_list:\n- model_name: code\n  litellm_params:\n    model: %s\n    api_key: os.environ/K\n" % head,
                    encoding="utf-8")


def _gateway_store():
    return conftest._load_module_from_path(LITELLM + "/gateway_store.py", "gateway_store_for_serving", {})


def test_serving_path_is_the_running_copy_when_there_is_one(tmp_path):
    store = _gateway_store()
    _config(tmp_path / "config.yaml", "p/new")
    assert store.serving_path(str(tmp_path / "config.yaml")) == str(tmp_path / "config.yaml")
    _config(tmp_path / "config.running.yaml", "p/old")
    assert store.serving_path(str(tmp_path / "config.yaml")) == str(tmp_path / "config.running.yaml")


def test_model_guard_names_the_head_the_proxy_serves(tmp_path):
    store = _gateway_store()
    _config(tmp_path / "config.yaml", "p/held-new")
    _config(tmp_path / "config.running.yaml", "p/served")
    ns = conftest.load_symbols_from_script(LITELLM + "/model-guard", names=["served_now", "head_params"], extra_globals={
        "io": io, "re": re, "gateway_store": store, "CONFIG": str(tmp_path / "config.yaml")})
    assert ns["served_now"]("code") == "p/served"
    assert ns["head_params"]("code")["model"] == "p/served"


def test_model_repair_marks_urgent_the_route_the_proxy_serves(tmp_path):
    store = _gateway_store()
    _config(tmp_path / "config.yaml", "p/held-new")
    _config(tmp_path / "config.running.yaml", "p/served")
    ns = conftest.load_symbols_from_script(LITELLM + "/model-repair", names=["alias_routes"], extra_globals={
        "io": io, "gateway_store": store, "CONFIG": str(tmp_path / "config.yaml")})
    assert ns["alias_routes"]() == {"code": "p/served"}


def test_the_names_check_compares_the_proxy_to_its_own_copy_so_a_held_row_is_not_drift(tmp_path):
    store = _gateway_store()
    asked, said = {}, []

    class Probe:
        @staticmethod
        def unserved_names(token, config=None, proxy=None):
            asked["config"] = config
            return []

    _config(tmp_path / "config.yaml", "p/new")
    _config(tmp_path / "config.running.yaml", "p/old")
    ns = conftest.load_symbols_from_script(LITELLM + "/model-guard", names=["check_served_lanes"], extra_globals={
        "tool_probe": Probe, "gateway_store": store, "CONFIG": str(tmp_path / "config.yaml"), "PROXY": "x",
        "say": said.append})
    assert ns["check_served_lanes"]("token") == []
    assert asked["config"] == str(tmp_path / "config.running.yaml")


def test_the_probes_are_given_the_running_copy(tmp_path):
    store = _gateway_store()
    asked = {}

    class Probe:
        @staticmethod
        def lane_probe(lane, token, size, config=None, policy=None, proxy=None):
            asked["config"] = config
            return ("ok", 1.0, "m", "")

    _config(tmp_path / "config.yaml", "p/new")
    _config(tmp_path / "config.running.yaml", "p/old")
    ns = conftest.load_symbols_from_script(LITELLM + "/model-guard", names=["probe"], extra_globals={
        "tool_probe": Probe, "gateway_store": store, "CONFIG": str(tmp_path / "config.yaml"), "POLICY": "p", "PROXY": "x",
        "PROBE_TOKENS": 10})
    ns["probe"]("code", "token")
    assert asked["config"] == str(tmp_path / "config.running.yaml")


def test_request_plan_carries_reload_urgent_to_the_planner(monkeypatch):
    store = _gateway_store()
    seen = []
    monkeypatch.setattr(store.subprocess, "run", lambda argv, **kw: seen.append(argv))
    store.request_plan(plan="/bin/model-plan")
    store.request_plan(plan="/bin/model-plan", reload_urgent=True)
    assert "RIG_RELOAD_URGENT" not in seen[0][2]
    assert "set +a; export RIG_RELOAD_URGENT=1; exec /bin/model-plan" in seen[1][2], "exec takes no VAR=1 prefix"


def test_the_callers_whose_reason_is_a_broken_spent_refusing_or_capped_route_ask_for_an_urgent_reload():
    for name in ("model-refusals", "model-daily-cap", "last-chance-scrub", "quota-watch"):
        text = open(conftest.gateway_file(name), encoding="utf-8").read()
        assert "reload_urgent=True" in text, name


def test_the_planner_hands_the_urgency_to_the_reload():
    text = open(os.path.join(LITELLM, "modelplan", "write.py"), encoding="utf-8").read()
    assert 'reload_gateway("model-plan", urgent=bool(_state.URGENT) or os.environ.get("RIG_RELOAD_URGENT") == "1")' in text


def test_the_memory_watch_reload_is_not_debounced():
    text = open(os.path.join(LITELLM, "litellm-memory-watch"), encoding="utf-8").read()
    assert '[RELOAD_BIN, "--now", "--force", "--why", why]' in text
