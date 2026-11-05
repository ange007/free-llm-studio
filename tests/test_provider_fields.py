"""A provider with several settings: one box per registry env name, an answer the owner can follow, and a
Cloudflare basket that is named by hand.

rig-panel-2026-09-30-a-provider-with-two-settings-has-one-box. Cloudflare needs a token (secret) and an
account id (not secret); the panel could store only the first, and after Save it said nothing for as long as
the file relay took. The panel side (`rigcore.panel.providers` through review-server) and the gateway side
(`provider-apply`, `provider-discover`) are exercised against the real source, with the
network and the key material stubbed.
"""
import importlib.machinery
import importlib.util
import json
import os

import carried_registry_fixture as carried
import sys
import time
import urllib.error

import pytest

import conftest

LITELLM = conftest.GATEWAY_DIR
REGISTRY = os.path.join(conftest.REPO_ROOT, "docs", "providers-registry.json")
BLOCK = 384


def _registry():
    return json.load(open(REGISTRY, encoding="utf-8"))


def _cloudflare():
    return next(item for item in _registry()["providers"] if item["id"] == "cloudflare")


def _script(name, tmp_path):
    """A gateway tool with no `.py` suffix, imported under a private name."""
    path = conftest.gateway_file(name)
    loader = importlib.machinery.SourceFileLoader("t_" + name.replace("-", "_"), path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    spec.loader.exec_module(module)
    return module


# ------------------------------------------------------------------ the registry

def test_registry_names_the_plain_setting_and_the_hand_named_models():
    item = _cloudflare()
    assert item["env"] == ["CLOUDFLARE_API_KEY", "CLOUDFLARE_ACCOUNT_ID"]
    assert item["env_plain"] == ["CLOUDFLARE_ACCOUNT_ID"]
    assert item["env_plain"][0] in item["env"]
    # tool-capable models only, every one with a context and both neuron rates
    assert len(item["models"]) == 18
    for row in item["models"]:
        assert row["id"].startswith("@cf/") and row["context"] and row["neurons_in"] and row["neurons_out"]
    gpt = next(row for row in item["models"] if row["id"] == "@cf/openai/gpt-oss-120b")
    assert (gpt["neurons_in"], gpt["neurons_out"]) == (31818, 68182)
    assert item["api_base"] == "os.environ/CLOUDFLARE_API_BASE"
    assert "{CLOUDFLARE_ACCOUNT_ID}" in item["env_derived"]["CLOUDFLARE_API_BASE"]


def test_the_two_registry_copies_are_identical():
    other = os.path.join(LITELLM, "providers-registry.json")
    assert open(REGISTRY, "rb").read() == open(other, "rb").read()


# ------------------------------------------------------------------ the panel

@pytest.fixture
def panel(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    rs.REGISTRY_FILE = carried.write(tmp_path / "registry.merged.json")
    rs.REQUEST_DIR = str(tmp_path / "requests")
    providers = sys.modules["rigcore.panel.providers"]
    providers.provider_key = lambda: ("DER", "")
    providers.provider_key_block = lambda published: BLOCK
    return rs, providers, tmp_path


def _cipher(size=BLOCK):
    import base64
    return base64.b64encode(b"x" * size).decode()


def _written(rs, answer):
    return json.load(open(os.path.join(rs.REQUEST_DIR, answer["request"]), encoding="utf-8"))


def test_plain_and_secret_travel_by_their_own_names(panel):
    rs, _providers, _tmp = panel
    body, status = rs.provider_request({
        "provider": "cloudflare", "action_kind": "apply",
        "plain": {"CLOUDFLARE_ACCOUNT_ID": "0123456789abcdef0123456789abcdef"},
        "secrets_enc": {"CLOUDFLARE_API_KEY": _cipher()}})
    assert status == 200 and body["encrypted"] is True
    request = _written(rs, body)
    assert request["plain"] == {"CLOUDFLARE_ACCOUNT_ID": "0123456789abcdef0123456789abcdef"}
    assert list(request["secrets"]) == ["CLOUDFLARE_API_KEY"]
    assert "secret" not in request


def test_the_old_single_box_still_works(panel):
    rs, _providers, _tmp = panel
    body, status = rs.provider_request({"provider": "cloudflare", "action_kind": "apply",
                                        "secret_enc": _cipher()})
    assert status == 200 and _written(rs, body)["secret"]


def test_a_plain_name_is_refused_for_a_secret_and_the_other_way_round(panel):
    rs, _providers, _tmp = panel
    body, status = rs.provider_request({"provider": "cloudflare", "plain": {"CLOUDFLARE_API_KEY": "abc"}})
    assert status == 400 and "not a plain setting" in body["error"]
    body, status = rs.provider_request({"provider": "cloudflare",
                                        "secrets_enc": {"CLOUDFLARE_ACCOUNT_ID": _cipher()}})
    assert status == 400 and "not a secret setting" in body["error"]


def test_a_plain_value_with_shell_syntax_is_refused(panel):
    rs, _providers, _tmp = panel
    for value in ("a;b", "a b", "$(x)", "x" * 201):
        body, status = rs.provider_request({"provider": "cloudflare",
                                            "plain": {"CLOUDFLARE_ACCOUNT_ID": value}})
        assert status == 400, value


def test_a_cipher_of_the_wrong_size_is_refused_per_name(panel):
    rs, _providers, _tmp = panel
    body, status = rs.provider_request({"provider": "cloudflare",
                                        "secrets_enc": {"CLOUDFLARE_API_KEY": _cipher(10)}})
    assert status == 400 and "RSA block" in body["error"]


def _account(secret=None, plain=None):
    return {"secrets_enc": {"CLOUDFLARE_API_KEY": _cipher() if secret is None else secret},
            "plain": {"CLOUDFLARE_ACCOUNT_ID": "0123456789abcdef" if plain is None else plain}}


def test_an_added_account_travels_whole_as_add_account_with_the_same_checks(panel):
    rs, _providers, _tmp = panel
    body, status = rs.provider_request({"provider": "cloudflare", "action_kind": "apply", "add_account": _account()})
    assert status == 200 and body["encrypted"] is True
    request = _written(rs, body)
    account = request["add_account"]
    assert set(account["secrets"]) == {"CLOUDFLARE_API_KEY"} and account["plain"] == {"CLOUDFLARE_ACCOUNT_ID": "0123456789abcdef"}
    assert "secret" not in request and "secrets" not in request and "plain" not in request and "add_key" not in request
    for bad, words in ((_account(_cipher(10)), "RSA block"), (_account("not base64!"), "base64"), (_account(plain="bad value;"), "may hold"),
                       ({"secrets_enc": {"CLOUDFLARE_API_KEY": _cipher()}}, "missing"), ({"secrets_enc": {}, "plain": {"CLOUDFLARE_ACCOUNT_ID": "abc"}}, "missing"),
                       ({"secrets_enc": {"CLOUDFLARE_ACCOUNT_ID": _cipher()}, "plain": {}}, "not a secret setting"),
                       (dict(_account(), plain={"CLOUDFLARE_ACCOUNT_ID": "abc", "PATH": "x"}), "not a plain setting")):
        body, status = rs.provider_request({"provider": "cloudflare", "action_kind": "apply", "add_account": bad})
        assert status == 400 and words in body["error"], (words, body)
    body, status = rs.provider_request({"provider": "cloudflare", "action_kind": "check", "add_account": _account()})
    assert status == 400 and "apply" in body["error"]


def test_remove_key_carries_a_slot_number_and_no_secret(panel):
    rs, _providers, _tmp = panel
    body, status = rs.provider_request({"provider": "cloudflare", "action_kind": "remove_key", "slot": 2})
    assert status == 200 and body["encrypted"] is False
    request = _written(rs, body)
    assert request["action"] == "remove_key" and request["slot"] == 2
    for bad in (None, "", "x", 0, 10):
        body, status = rs.provider_request({"provider": "cloudflare", "action_kind": "remove_key", "slot": bad})
        assert status == 400, bad


def test_the_newest_remove_key_answer_reaches_the_row_filter():
    source = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "panel", "providers.py"),
                  encoding="utf-8").read()
    assert '"remove", "remove_key")' in source and '"key_routes"' in source


def test_status_walks_saved_picked_up_answered(panel):
    rs, _providers, tmp = panel
    body, _status = rs.provider_request({"provider": "cloudflare", "action_kind": "apply",
                                         "plain": {"CLOUDFLARE_ACCOUNT_ID": "abc123"}})
    name = body["request"]
    answer, status = rs.provider_request_status(name)
    assert status == 200 and answer["stage"] == "saved" and answer["stalled"] is False
    os.remove(os.path.join(rs.REQUEST_DIR, name))                    # the carrier took it
    assert rs.provider_request_status(name)[0]["stage"] == "picked_up"
    result = {"ok": True, "did": ["set CLOUDFLARE_API_KEY"], "route": {"state": "missing",
              "missing": ["CLOUDFLARE_API_KEY"], "detail": "not set: CLOUDFLARE_API_KEY"}}
    with open(os.path.join(rs.REQUEST_DIR, name.replace(".json", ".result.json")), "w") as handle:
        json.dump(result, handle)
    done = rs.provider_request_status(name)[0]
    assert done["stage"] == "done" and done["result"]["route"]["missing"] == ["CLOUDFLARE_API_KEY"]


def test_status_says_stalled_after_ten_minutes(panel):
    rs, _providers, _tmp = panel
    name = "cloudflare-%d.json" % (int(time.time()) - 700)
    answer, _status = rs.provider_request_status(name)
    assert answer["stage"] == "picked_up" and answer["stalled"] is True


def test_status_refuses_a_path(panel):
    rs, _providers, _tmp = panel
    for bad in ("../x-1.json", "a/b-1.json", "cloudflare.json", ""):
        assert rs.provider_request_status(bad)[1] == 400


# ------------------------------------------------------------------ the gateway: provider-apply

@pytest.fixture
def apply_tool(tmp_path, monkeypatch):
    tool = _script("provider-apply", tmp_path)
    env = tmp_path / ".env"
    env.write_text("LITELLM_MASTER_KEY=sk-master-0123456789\nOTHER=keep\n")
    monkeypatch.setattr(tool, "ENV_FILE", str(env))
    monkeypatch.setattr(tool, "decrypt", lambda cipher: (cipher, "oaep-sha256"))
    return tool, env


def test_each_value_lands_on_its_own_name_with_one_backup(apply_tool):
    tool, env = apply_tool
    before = env.read_text()
    tool.env_set_many({"CLOUDFLARE_API_KEY": "tok-0123456789", "CLOUDFLARE_ACCOUNT_ID": "acc0123456789"})
    text = env.read_text()
    assert "CLOUDFLARE_API_KEY=tok-0123456789\n" in text and "CLOUDFLARE_ACCOUNT_ID=acc0123456789\n" in text
    assert "OTHER=keep" in text
    assert open(str(env) + ".bak-provider").read() == before
    assert oct(os.stat(str(env)).st_mode & 0o777) == "0o600"


def test_incoming_values_split_secret_from_plain(apply_tool):
    tool, _env = apply_tool
    item = _cloudflare()
    values, padding, refused = tool.incoming_values(
        {"secrets": {"CLOUDFLARE_API_KEY": "tok-0123456789"},
         "plain": {"CLOUDFLARE_ACCOUNT_ID": "acc0123456789"}}, item)
    assert refused == "" and padding
    assert values == {"CLOUDFLARE_API_KEY": "tok-0123456789", "CLOUDFLARE_ACCOUNT_ID": "acc0123456789"}


def test_the_old_secret_field_goes_to_the_first_secret_name(apply_tool):
    tool, _env = apply_tool
    values, _padding, refused = tool.incoming_values({"secret": "tok-0123456789"}, _cloudflare())
    assert refused == "" and list(values) == ["CLOUDFLARE_API_KEY"]


def test_a_request_cannot_write_a_name_the_registry_does_not_list(apply_tool):
    tool, _env = apply_tool
    item = _cloudflare()
    assert "not a plain setting" in tool.incoming_values({"plain": {"LITELLM_MASTER_KEY": "abc"}}, item)[2]
    assert "not a secret setting" in tool.incoming_values(
        {"secrets": {"CLOUDFLARE_ACCOUNT_ID": "tok-0123456789"}}, item)[2]
    assert "letters, digits" in tool.incoming_values({"plain": {"CLOUDFLARE_ACCOUNT_ID": "a;b"}}, item)[2]


def test_the_base_url_is_derived_from_the_account_id(apply_tool):
    tool, env = apply_tool
    item = _cloudflare()
    assert "not derived" in tool.derive_env(item)[0]                  # no account id yet
    tool.env_set_many({"CLOUDFLARE_ACCOUNT_ID": "acc0123456789"})
    lines = tool.derive_env(item)
    assert "CLOUDFLARE_API_BASE=https://api.cloudflare.com/client/v4/accounts/acc0123456789/ai/v1" \
        in env.read_text()
    assert lines == ["set CLOUDFLARE_API_BASE (derived)"]
    assert tool.derive_env(item) == []                                # idempotent


def test_route_check_names_every_missing_setting(apply_tool):
    tool, _env = apply_tool
    result = tool.route_check(_cloudflare())
    assert result["state"] == "missing"
    assert result["missing"] == ["CLOUDFLARE_API_KEY", "CLOUDFLARE_ACCOUNT_ID"]


def test_route_check_names_only_the_one_that_is_missing(apply_tool):
    tool, _env = apply_tool
    tool.env_set_many({"CLOUDFLARE_API_KEY": "tok-0123456789"})
    result = tool.route_check(_cloudflare())
    assert result["missing"] == ["CLOUDFLARE_ACCOUNT_ID"] and "CLOUDFLARE_ACCOUNT_ID" in result["detail"]


def _ready(tool):
    tool.env_set_many({"CLOUDFLARE_API_KEY": "tok-0123456789", "CLOUDFLARE_ACCOUNT_ID": "acc0123456789"})
    tool.derive_env(_cloudflare())


def test_route_check_sends_one_small_chat_to_the_cheapest_model(apply_tool, monkeypatch):
    tool, _env = apply_tool
    _ready(tool)
    seen = {}

    class Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size=-1):
            return b"{}"

    def fake(request, timeout=0):
        seen["url"], seen["body"] = request.full_url, json.loads(request.data)
        seen["auth"] = request.get_header("Authorization")
        return Response()

    monkeypatch.setattr(tool.urllib.request, "urlopen", fake)
    result = tool.route_check(_cloudflare())
    assert result["state"] == "ok"
    assert seen["url"] == "https://api.cloudflare.com/client/v4/accounts/acc0123456789/ai/v1/chat/completions"
    assert seen["body"]["model"] == "@cf/ibm-granite/granite-4.0-h-micro" and seen["body"]["max_tokens"] == 4
    assert seen["auth"] == "Bearer tok-0123456789"


def test_the_providers_error_text_reaches_the_result_without_the_key(apply_tool, monkeypatch):
    tool, _env = apply_tool
    _ready(tool)

    def fail(request, timeout=0):
        import io
        raise urllib.error.HTTPError(request.full_url, 401, "no", {},
                                     io.BytesIO(b'{"errors":[{"message":"bad token tok-0123456789"}]}'))

    monkeypatch.setattr(tool.urllib.request, "urlopen", fail)
    result = tool.route_check(_cloudflare())
    assert result["state"] == "error" and "HTTP 401" in result["detail"] and "bad token" in result["detail"]
    assert "tok-0123456789" not in json.dumps(result) and "***" in result["detail"]


def test_handle_saves_both_values_and_reports_the_route(apply_tool, monkeypatch, tmp_path):
    tool, env = apply_tool
    monkeypatch.setattr(tool, "register", lambda *a: None)
    monkeypatch.setattr(tool, "enable", lambda *a: None)
    monkeypatch.setattr(tool, "discover", lambda provider: "42 models")
    monkeypatch.setattr(tool, "plan_check", lambda: ([], 0))
    monkeypatch.setattr(tool, "record_provenance", lambda *a: None)
    monkeypatch.setattr(tool, "route_check", lambda item, unwritten=(): {"state": "ok", "detail": "HTTP 200"})
    request = tmp_path / "cloudflare-1.json"
    request.write_text(json.dumps({
        "provider": "cloudflare", "action": "apply", "written": int(time.time()),
        "secrets": {"CLOUDFLARE_API_KEY": "tok-0123456789"}, "plain": {"CLOUDFLARE_ACCOUNT_ID": "acc0123456789"}}))
    known = {item["id"]: item for item in _registry()["providers"]}
    out = tool.handle(str(request), known, _registry()["caps"], False)
    assert out["ok"] and out["route"] == {"state": "ok", "detail": "HTTP 200"}
    text = env.read_text()
    assert "CLOUDFLARE_API_KEY=tok-0123456789" in text and "CLOUDFLARE_ACCOUNT_ID=acc0123456789" in text
    assert "CLOUDFLARE_API_BASE=https://api.cloudflare.com/client/v4/accounts/acc0123456789/ai/v1" in text
    assert "tok-0123456789" not in json.dumps(out) and "acc0123456789" not in json.dumps(out)
    assert any(line.startswith("set CLOUDFLARE_API_KEY, CLOUDFLARE_ACCOUNT_ID") for line in out["did"])


def test_handle_says_which_name_is_missing(apply_tool, monkeypatch, tmp_path):
    tool, _env = apply_tool
    for name in ("register", "enable", "record_provenance"):
        monkeypatch.setattr(tool, name, lambda *a: None)
    monkeypatch.setattr(tool, "discover", lambda provider: "nothing")
    monkeypatch.setattr(tool, "plan_check", lambda: ([], 0))
    request = tmp_path / "cloudflare-2.json"
    request.write_text(json.dumps({"provider": "cloudflare", "action": "apply", "written": int(time.time()),
                                   "secrets": {"CLOUDFLARE_API_KEY": "tok-0123456789"}}))
    known = {item["id"]: item for item in _registry()["providers"]}
    out = tool.handle(str(request), known, _registry()["caps"], False)
    assert out["route"]["state"] == "missing" and out["route"]["missing"] == ["CLOUDFLARE_ACCOUNT_ID"]
    assert any("CLOUDFLARE_ACCOUNT_ID" in line for line in out["did"])


# ------------------------------------------------------------------ the gateway: hand-named catalogue

def test_a_native_provider_is_named_by_hand_from_the_registry(tmp_path, monkeypatch):
    tool = _script("provider-discover", tmp_path)
    catalogue = tmp_path / "model-catalog.json"
    catalogue.write_text(json.dumps({"models": {}}))
    monkeypatch.setattr(tool, "CATALOGUE", str(catalogue))
    monkeypatch.setattr(tool, "QUALITY_INDEX", str(tmp_path / "none.json"))
    monkeypatch.setattr(tool, "paid_is_on", lambda item, pol=None: False)
    registry = _registry()
    rows, error = tool.discover(_cloudflare(), registry["classes"], True)
    assert error is None and len(rows) == 18
    written = json.loads(catalogue.read_text())["models"]["cloudflare"]
    assert {row["id"] for row in written} == {row["id"] for row in _cloudflare()["models"]}
    assert all(row["tools_claimed"] is True and row["context"] and row.get("free") is None for row in written), "no price stated: no `free` - the account decides"


def test_a_native_provider_without_models_is_still_not_discoverable(tmp_path):
    tool = _script("provider-discover", tmp_path)
    item = dict(_cloudflare())
    item.pop("models")
    rows, error = tool.discover(item, _registry()["classes"], False)
    assert rows is None and "named by hand" in error


# ------------------------------------------------------------------ the budget

# (the neurons estimate and the reset at UTC midnight are `quota-watch`'s now: tests/test_quota_watch.py)


def _quota_rows(left):
    now = time.time()
    return {"cloudflare": {"basket": "cloudflare", "billing": "free", "read_at": now, "windows": [
        {"kind": "day", "unit": "neurons", "limit": 10000, "left": left, "used": 10000 - left, "percent": None,
         "reset": now + 3600, "floor_share": 0.1, "estimated": True}]}}


def test_the_planner_treats_a_spent_daily_allowance_as_spent(tmp_path, monkeypatch):
    plan = conftest.load_model_plan(tmp_path)
    for left, spent in ((9000, False), (1001, False), (1000, True), (0, True)):
        monkeypatch.setattr(plan, "quota_rows", lambda left=left: _quota_rows(left))
        assert ("cloudflare" in plan.spent_quotas()) is spent, left
    # a window with no counter says nothing
    monkeypatch.setattr(plan, "quota_rows", lambda: {"cloudflare": {"windows": [
        {"kind": "day", "unit": "neurons", "limit": 10000, "left": None, "reset": time.time() + 3600}]}})
    assert plan.spent_quotas() == {}


def test_usage_json_maps_the_cloudflare_host_to_its_basket():
    base = "https://api.cloudflare.com/client/v4/accounts/acc0123456789/ai/v1"       # what `env_derived` builds
    assert conftest.load_provider_map().basket_of(base) == "cloudflare"


def test_cloudflare_cannot_lead_a_room_lane_and_can_serve_a_small_one(tmp_path):
    """The policy numbers `rig/.cloudflare-basket-limits.py` writes, through the planner's own reader."""
    plan = conftest.load_model_plan(tmp_path)
    policy = {"provider_request_cap": {"cloudflare": 6000},
              "tiers": {"code": {"request_tokens": 70000}, "fast": {"request_tokens": 6000},
                        "bulk": {"request_tokens": 6000}, "review": {"request_tokens": 70000},
                        "plan": {"request_tokens": 70000}, "reasoning": {"request_tokens": 70000}}}
    item = {"provider": "cloudflare", "id": "@cf/openai/gpt-oss-120b"}
    over = {name: plan.over_request_cap(item, policy["tiers"][name], policy) for name in policy["tiers"]}
    assert over == {"code": True, "review": True, "plan": True, "reasoning": True, "fast": False, "bulk": False}


def test_the_money_ceiling_travels_as_a_float_an_emptied_box_as_null_and_nothing_as_nothing(panel):
    """`usd_day` is the owner's daily money ceiling, enforced by the gateway (core `quota-watch` + the quota gate): a number in the registry's
    range is written as a float, an explicit null takes the ceiling away, a box that was not touched sends no key at all."""
    rs, _providers, _tmp = panel
    if not os.path.abspath(_providers.__file__).startswith(os.path.join(conftest.REPO_ROOT, "devtools-stacks")):
        pytest.skip("rigcore.panel.providers is the HOST's installed copy in this worker (an earlier test put it first on sys.path): this checkout's "
                    "ceiling code is not what is being run; the file alone, or after the install, runs it")
    _providers._legacy_panel.REGISTRY_FILE = carried.write(_tmp / "registry.merged.json")          # the module the panel reads it through may be another test's: say which registry
    body, status = rs.provider_request({"provider": "cloudflare", "action_kind": "check", "usd_day": "0.5"})
    assert status == 200 and _written(rs, body)["usd_day"] == 0.5
    body, status = rs.provider_request({"provider": "cloudflare", "action_kind": "check", "usd_day": None})
    assert status == 200 and "usd_day" in _written(rs, body) and _written(rs, body)["usd_day"] is None
    body, status = rs.provider_request({"provider": "cloudflare", "action_kind": "check"})
    assert status == 200 and "usd_day" not in _written(rs, body)
    for bad in (0, 0.001, 101, "much"):
        assert rs.provider_request({"provider": "cloudflare", "action_kind": "check", "usd_day": bad})[1] == 400, bad


def test_the_spec_of_the_ceiling_says_it_is_enforced_and_starts_above_zero():
    spec = _registry()["caps"]["usd_day"]
    assert spec["min"] > 0 and spec["max"] == 100 and spec["paid_only"] is True
    assert "00:00 UTC" in spec["why"] and "not enforced" in spec["why"], "the box says what the gateway does and what the published figure is not"
