"""ai_command (2026-10-06): one call to a small model with no room and no sub-agent. One shared module
(`canvas-workspace/ai_command.py`), tasks as data (`ai-tasks.json`), three doors: the CLI `ai`, the room tool in conversation-mcp,
and `gen-image` as a thin alias of the `image` task. Nothing here touches the network: the one function that does is replaced.
"""
import importlib.machinery
import importlib.util
import io
import json
import os
import sys
import types

import pytest

import conftest

CANVAS = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "canvas-workspace")
sys.path.insert(0, CANVAS)
import ai_command as ai  # noqa: E402

TASKS_FILE = os.path.join(CANVAS, "ai-tasks.json")


class Gateway:
    """Stands in for `ai._http`: records every call, answers what it is told to."""

    def __init__(self, status=200, headers=None, payload=None):
        self.calls = []
        self.status, self.headers = status, headers or {}
        self.payload = payload if payload is not None else {"choices": [{"message": {"content": " the answer "}}],
                                                              "model": "served-by", "usage": {"total_tokens": 7}}

    def __call__(self, url, headers, body, timeout):
        self.calls.append({"url": url, "headers": headers, "body": body})
        return self.status, self.headers, self.payload


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """The gateway's /model/info is the only other thing the module reads over the network; no test goes there."""
    monkeypatch.setattr(ai, "_get", lambda url, headers, timeout=20: {"data": []})


@pytest.fixture
def env(tmp_path):
    settings = tmp_path / "settings.json"

    def write(**values):
        settings.write_text(json.dumps(values), encoding="utf-8")

    def run(task, text="some text", room="r00m1234", gateway=None, **more):
        gateway = gateway if gateway is not None else Gateway()
        result = ai.ai_command(task, text, room=room, base_url="http://gw:4000", key="sk-test", http=gateway,
                               usage_dir=str(tmp_path / "usage"), settings_files=[str(settings)], tasks_file=TASKS_FILE, **more)
        return result, gateway

    return types.SimpleNamespace(write=write, run=run, tmp=tmp_path, settings=settings)


# ----------------------------------------------------------------------------------------------------- routing

@pytest.mark.parametrize("task", ["condense", "summarize", "translate", "classify", "extract", "measure"])
def test_every_chat_task_routes_to_its_lane_with_its_own_system_prompt(env, task):
    defaults, tasks = ai.load_tasks(TASKS_FILE)
    result, gateway = env.run(task)
    assert result["ok"] and result["text"] == "the answer"
    (call,) = gateway.calls
    assert call["url"] == "http://gw:4000/v1/chat/completions"
    assert call["body"]["model"] == (tasks[task].get("lane") or defaults["lane"])
    assert call["body"]["messages"][0]["content"] == tasks[task]["system"]
    assert call["body"]["messages"][1] == {"role": "user", "content": "some text"}
    assert call["headers"]["Authorization"] == "Bearer sk-test"


def test_the_lane_is_data_and_is_not_the_condenser_the_room_uses(env):
    defaults, _tasks = ai.load_tasks(TASKS_FILE)
    assert defaults["lane"] != "condense", "the room condenser owns that lane"
    source = open(os.path.join(CANVAS, "ai_command.py"), encoding="utf-8").read().lower()
    for word in ("openrouter", "gemini", "groq", "mistral", "gpt", "claude", "qwen", "\"fast\"", "'fast'"):
        assert word not in source, "no provider, model or lane name in code: %s" % word


def test_a_ukrainian_alias_and_a_task_added_as_one_data_entry_both_work(env, tmp_path):
    result, gateway = env.run("Стиснути")
    assert result["ok"] and gateway.calls[0]["body"]["messages"][0]["content"] == ai.load_tasks(TASKS_FILE)[1]["condense"]["system"]
    mine = tmp_path / "mine.json"
    mine.write_text(json.dumps({"lane": "own-lane", "tasks": {"shout": {"aliases": ["кричи"], "system": "SHOUT", "max_input_chars": 50}}}))
    got = ai.ai_command("кричи", "hi", room="r", base_url="http://gw", key="k", http=(gw := Gateway()), tasks_file=str(mine),
                        usage_dir=str(tmp_path / "u"), settings_files=[])
    assert got["ok"] and gw.calls[0]["body"]["model"] == "own-lane" and gw.calls[0]["body"]["messages"][0]["content"] == "SHOUT"


def test_an_unknown_task_lists_the_known_ones_and_sends_nothing(env):
    result, gateway = env.run("poetry")
    assert result["code"] == "unknown_task" and "condense" in result["error"] and not gateway.calls


# ------------------------------------------------------------------------------------------------ spend metadata

def test_the_room_id_is_carried_in_the_spend_metadata(env):
    _result, gateway = env.run("summarize", room="r00m1234")
    said = json.loads(gateway.calls[0]["headers"]["x-litellm-spend-logs-metadata"])
    assert said["room"] == "r00m1234" and said["caller"] == "ai_command" and said["ai_task"] == "summarize"
    _result, gateway = env.run("summarize", room="")
    assert "room" not in json.loads(gateway.calls[0]["headers"]["x-litellm-spend-logs-metadata"])


# ---------------------------------------------------------------------------------------------------- caps

def test_input_over_the_cap_is_refused_with_the_cap(env):
    cap = ai.load_tasks(TASKS_FILE)[1]["measure"]["max_input_chars"]
    result, gateway = env.run("measure", text="x" * (cap + 1))
    assert result["code"] == "input_too_large" and str(cap) in result["error"] and result["cap"] == cap and not gateway.calls


def test_a_room_over_its_daily_cap_is_refused_and_another_room_is_not(env):
    env.write(**{"ai.room_daily_cap": 2})
    for _ in range(2):
        assert env.run("condense", room="aaaa")[0]["ok"]
    refused, gateway = env.run("condense", room="aaaa")
    assert refused["code"] == "room_cap" and refused["cap"] == 2 and "ai.room_daily_cap" in refused["error"] and not gateway.calls
    assert env.run("condense", room="bbbb")[0]["ok"], "the cap is per room"
    assert env.run("condense", room="")[0]["ok"], "a call with no room (the owner's CLI) is counted, not refused"


def test_a_cap_of_zero_forbids_the_tool_and_an_unset_cap_allows_some(env):
    assert env.run("condense")[0]["ok"], "no setting stored: the default stands"
    env.write(**{"ai.room_daily_cap": 0})
    assert env.run("condense")[0]["code"] == "room_cap"


def test_the_count_resets_each_utc_day(env):
    import datetime
    env.write(**{"ai.room_daily_cap": 1})
    day = datetime.datetime(2026, 10, 6, 12, tzinfo=datetime.timezone.utc)
    assert env.run("condense", room="aaaa", now=day)[0]["ok"]
    assert env.run("condense", room="aaaa", now=day)[0]["code"] == "room_cap"
    assert env.run("condense", room="aaaa", now=day + datetime.timedelta(days=1))[0]["ok"]


# ------------------------------------------------------------------------------------------------ paid refusal

def test_a_lane_that_only_has_priced_models_is_refused_while_paid_use_is_off(env, tmp_path):
    mine = tmp_path / "paid.json"
    mine.write_text(json.dumps({"lane": "dear", "paid_lanes": ["dear"], "tasks": {"t": {"system": "s"}}}))
    gateway = Gateway()
    kwargs = dict(room="r", base_url="http://gw", key="k", http=gateway, tasks_file=str(mine), usage_dir=str(tmp_path / "u"),
                  settings_files=[str(env.settings)])
    refused = ai.ai_command("t", "x", **kwargs)
    assert refused["code"] == "paid_off" and refused["paid"] and "ai.allow_paid" in refused["error"] and not gateway.calls
    env.write(**{"ai.allow_paid": True})
    assert ai.ai_command("t", "x", **kwargs)["ok"] and len(gateway.calls) == 1


def test_a_lane_is_priced_when_every_deployment_behind_it_reports_a_price(env, tmp_path):
    mine = tmp_path / "p.json"
    mine.write_text(json.dumps({"lane": "ln", "tasks": {"t": {"system": "s"}}}))

    def fetch(rows):
        return lambda url, headers: {"data": rows}
    priced = {"model_name": "ln", "model_info": {"input_cost_per_token": 0.000001}}
    free = {"model_name": "ln", "model_info": {"input_cost_per_token": 0}}
    other = {"model_name": "elsewhere", "model_info": {"input_cost_per_token": 1}}
    common = dict(room="r", base_url="http://gw", key="k", tasks_file=str(mine), usage_dir=str(tmp_path / "u"),
                  settings_files=[str(env.settings)])
    assert ai.ai_command("t", "x", http=Gateway(), fetch=fetch([priced, priced, other]), **common)["code"] == "paid_off"
    assert ai.ai_command("t", "x", http=Gateway(), fetch=fetch([priced, free]), **common)["ok"], "one free deployment: not paid-only"
    assert ai.ai_command("t", "x", http=Gateway(), fetch=fetch([]), **common)["ok"], "cannot tell is not paid"


def test_the_image_task_is_paid_and_needs_the_setting_unless_the_caller_accepts_the_cost(env, tmp_path, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-test")
    out = str(tmp_path / "pic.png")
    gateway = Gateway()
    refused = ai.ai_command("image", "a teal icon", room="r", output=out, http=gateway, tasks_file=TASKS_FILE,
                            usage_dir=str(tmp_path / "u"), settings_files=[str(env.settings)])
    assert refused["code"] == "paid_off" and not gateway.calls and not os.path.exists(out)


# ---------------------------------------------------------------------------------------------- failure is explicit

@pytest.mark.parametrize("status", [429, 503])
def test_a_spent_or_held_lane_answers_when_it_comes_back_and_nothing_goes_to_another_lane(env, status):
    gateway = Gateway(status=status, headers={"Retry-After": "90"}, payload={"error": {"message": "held"}})
    result, _ = env.run("summarize", gateway=gateway)
    assert result["code"] == "lane_unavailable" and result["retry_after"] == 90 and "90 s" in result["error"]
    assert len(gateway.calls) == 1, "no retry on a room lane, no second request anywhere"


def test_an_empty_answer_and_a_server_error_are_refusals_not_text(env):
    assert env.run("summarize", gateway=Gateway(payload={"choices": []}))[0]["code"] == "lane_unavailable"
    assert env.run("summarize", gateway=Gateway(status=500, payload={"error": {"message": "boom"}}))[0]["code"] == "lane_unavailable"


# ------------------------------------------------------------------------------------- #8, measuring an unrated model

def test_measure_can_name_the_gateway_alias_to_ask_and_other_tasks_cannot(env):
    result, gateway = env.run("measure", model="some-catalogue-alias")
    assert result["ok"] and gateway.calls[0]["body"]["model"] == "some-catalogue-alias"
    assert env.run("summarize", model="some-catalogue-alias")[0]["code"] == "lane_fixed"
    assert env.run("summarize", lane="plan")[0]["code"] == "lane_fixed", "a task never wanders onto a room lane"


def test_the_cli_runs_measure_from_stdin_and_prints_json_with_seconds_and_usage(env, monkeypatch, capsys):
    gateway = Gateway()
    monkeypatch.setattr(ai, "_http", gateway)
    monkeypatch.setattr(ai, "USAGE_DIR", str(env.tmp / "cli-usage"))
    monkeypatch.setattr(ai, "SETTINGS_FILES", (str(env.settings),))
    monkeypatch.setenv("LITELLM_URL", "http://gw:4000")
    monkeypatch.setenv("LITELLM_KEY", "sk-test")
    monkeypatch.setattr(sys, "stdin", io.StringIO("Write a function that adds two numbers."))
    code = ai.cli(["measure", "--model", "unrated-alias", "-", "--json"])
    shown = json.loads(capsys.readouterr().out)
    assert code == 0 and shown["ok"] and shown["lane"] == "unrated-alias" and "seconds" in shown and shown["usage"]["total_tokens"] == 7
    assert gateway.calls[0]["body"]["messages"][1]["content"] == "Write a function that adds two numbers."


def test_the_cli_lists_the_tasks_and_a_refusal_exits_nonzero(env, monkeypatch, capsys):
    assert ai.cli(["--list"]) == 0
    listing = capsys.readouterr().out
    assert "condense" in listing and "measure" in listing and "image" in listing
    monkeypatch.setenv("LITELLM_URL", "")
    monkeypatch.setenv("LITELLM_KEY", "")
    monkeypatch.setattr(ai, "USAGE_DIR", str(env.tmp / "cli-usage"))
    assert ai.cli(["nonsense", "text"]) == 1
    assert "unknown_task" in capsys.readouterr().err


# ----------------------------------------------------------------------------------- gen-image, the thin alias

def _gen_image(monkeypatch, tmp_path, argv, key="or-test"):
    sys.modules.pop("ai_command", None)
    sys.path.insert(0, CANVAS)
    loader = importlib.machinery.SourceFileLoader("gen_image_t", os.path.join(CANVAS, "gen-image"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("gen_image_t", loader))
    loader.exec_module(module)
    shared = sys.modules["ai_command"]
    monkeypatch.setattr(shared, "USAGE_DIR", str(tmp_path / "usage"))
    monkeypatch.setattr(shared, "SETTINGS_FILES", (str(tmp_path / "none.json"),))
    if key:
        monkeypatch.setenv("OPENROUTER_API_KEY", key)
    else:
        monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr(sys, "argv", ["gen-image"] + argv)
    return module, shared


def test_gen_image_is_a_thin_alias_with_the_same_command_line_output_and_file(monkeypatch, tmp_path, capsys):
    module, shared = _gen_image(monkeypatch, tmp_path, ["--model", "pro", "a teal mug", str(tmp_path / "mug.png")])
    import base64
    sent = Gateway(payload={"model": "image-model", "usage": {"cost": 0.0341234},
                            "choices": [{"message": {"images": [{"image_url": {"url": "data:image/png;base64,"
                                                                                       + base64.b64encode(b"PNGDATA").decode()}}]}}]})
    monkeypatch.setattr(shared, "_http", sent)
    assert module.main() == 0
    assert capsys.readouterr().out.strip() == "%s — 7 B, model image-model, cost $0.0341" % (tmp_path / "mug.png")
    assert (tmp_path / "mug.png").read_bytes() == b"PNGDATA"
    body = sent.calls[0]["body"]
    assert body["model"] == ai.load_tasks(TASKS_FILE)[1]["image"]["models"]["pro"] and body["modalities"] == ["image", "text"]
    assert sent.calls[0]["headers"]["Authorization"] == "Bearer or-test"
    assert len(open(os.path.join(CANVAS, "gen-image"), encoding="utf-8").read().splitlines()) < 60, "thin: the work lives in ai_command"


def test_gen_image_keeps_its_exit_codes_and_choices(monkeypatch, tmp_path, capsys):
    module, shared = _gen_image(monkeypatch, tmp_path, ["a mug", str(tmp_path / "m.png")], key="")
    assert module.main() == 2 and "OPENROUTER_API_KEY is not set in the environment" in capsys.readouterr().err
    module, shared = _gen_image(monkeypatch, tmp_path, ["a mug", str(tmp_path / "m.png")])
    monkeypatch.setattr(shared, "_http", Gateway(status=402, payload={"error": "no credit"}))
    assert module.main() == 1 and "HTTP 402" in capsys.readouterr().err
    module, shared = _gen_image(monkeypatch, tmp_path, ["--model", "huge", "a mug", "m.png"])
    with pytest.raises(SystemExit) as stop:
        module.main()
    assert stop.value.code == 2, "argparse still rejects a model that is not default/flash/pro"


# --------------------------------------------------------------------------------------------------- the room tool

def _tool(monkeypatch, tmp_path, running="c0ffee00-1111"):
    class Mcp:
        @staticmethod
        def tool():
            return lambda fn: fn
    source = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "conversation-mcp", "server.py")
    sys.modules.pop("ai_command", None)
    monkeypatch.setattr(ai, "USAGE_DIR", str(tmp_path / "usage"))
    shared = ai
    ns = conftest.load_symbols_from_script(
        source, ["ai_command"],
        extra_globals={"mcp": Mcp, "_ai": shared, "LITELLM_URL": "http://gw:4000", "LITELLM_KEY": "sk-test",
                       "_running_conversation": lambda: (running, "") if running else (None, "2 conversations are running")})
    return ns["ai_command"], shared


def test_the_room_tool_counts_against_the_running_room_and_returns_the_text(monkeypatch, tmp_path):
    tool, shared = _tool(monkeypatch, tmp_path)
    gateway = Gateway()
    monkeypatch.setattr(shared, "_http", gateway)
    monkeypatch.setattr(shared, "SETTINGS_FILES", (str(tmp_path / "none.json"),))
    got = tool("summarize", "long text")
    assert got["ok"] and got["text"] == "the answer"
    assert json.loads(gateway.calls[0]["headers"]["x-litellm-spend-logs-metadata"])["room"] == "c0ffee00-1111"


def test_the_room_tool_does_not_let_an_unknown_caller_off_the_cap_and_sends_pictures_to_the_terminal(monkeypatch, tmp_path):
    tool, shared = _tool(monkeypatch, tmp_path, running=None)
    gateway = Gateway()
    monkeypatch.setattr(shared, "_http", gateway)
    (tmp_path / "s.json").write_text(json.dumps({"ai.room_daily_cap": 2, "ai.allow_paid": True}))
    monkeypatch.setattr(shared, "SETTINGS_FILES", (str(tmp_path / "s.json"),))
    assert tool("summarize", "a")["ok"]
    picture = tool("image", "a mug")
    assert picture["code"] == "no_output" and "gen-image" in picture["error"], "a picture needs a file in the room's own terminal"
    assert tool("summarize", "a")["ok"], "a refused picture was not counted"
    assert tool("summarize", "a")["code"] == "room_cap", "unattributed calls share one capped bucket"


def test_the_room_tool_is_a_new_name_and_listing_shows_only_chat_tasks(monkeypatch, tmp_path):
    source = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "conversation-mcp", "server.py"), encoding="utf-8").read()
    assert source.count("def ai_command(") == 1 and "def switch_model(tier: str, reason: str = \"\", allow_paid: bool = False)" in source, \
        "an existing tool's schema is untouched; the new capability is a new tool name"
    tool, _shared = _tool(monkeypatch, tmp_path)
    listed = tool("list", "")
    assert listed["ok"] and "condense" in listed["tasks"] and "image" not in listed["tasks"]


# ------------------------------------------------------------------------------------------------- the settings

def test_the_three_settings_exist_with_safe_defaults():
    by = conftest.registry().BY_KEY
    assert by["rooms.trim_terminal_output"].default is True
    assert by["ai.allow_paid"].default is False
    assert by["ai.room_daily_cap"].default == 30 == ai.DEFAULT_ROOM_CAP
