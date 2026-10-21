"""The headers an endpoint requires are decided in one place: `provider_map.serving_headers(url)`, keyed on the host
(rig-model-2026-10-04-provider-map-s05; live 2026-10-18 on LXC 104: `model-context-bench --tools-only opencode-go:space-bunny`
printed `direct: None HTTP 400 {"type":"error","error":{"type":"Miss...` because its direct call sent no `x-opencode-session`).

Every tool that calls a provider directly asks it; none reads the session file or tests a host itself. Tier 1: a recording
opener stands in for the network, the session id is a file in a scratch directory."""
import io
import json
import os
import re

import pytest

import conftest

LITELLM = conftest.GATEWAY_DIR
HEADER = "x-opencode-session"
HOST_URL = "https://opencode.ai/zen/go/v1/chat/completions"
OTHER_URL = "https://api.example.test/v1/chat/completions"


@pytest.fixture
def pm():
    return conftest.load_provider_map()


@pytest.fixture
def session(tmp_path, monkeypatch):
    """A gateway directory holding the session id the way the box has it."""
    (tmp_path / "opencode-session").write_text("sess-42\n", encoding="utf-8")
    monkeypatch.setenv("LITELLM_DIR", str(tmp_path))
    return tmp_path


# ---------------------------------------------------------------------------------------------- the table

def _rig_headers(pm, session_id):
    """What an OpenCode Go endpoint is sent: the session id of the file, and the rig's own user agent (registry `adapter.user_agent: true`)."""
    return {HEADER: session_id, "User-Agent": "%s/%s" % (pm.USER_AGENT_NAME, pm.USER_AGENT_VERSION)}


@pytest.mark.parametrize("url", [
    HOST_URL, "https://opencode.ai/zen/go/v1", "https://opencode.ai/inference/go/openai/v1/", "opencode.ai",
    "https://OpenCode.ai:443/x", "opencode.ai:443"])         # a capital and the scheme's default port are the same host (core C4: identity.Registry.endpoint)
def test_an_endpoint_on_the_listed_host_gets_its_header(pm, session, url):
    assert pm.serving_headers(url) == _rig_headers(pm, "sess-42")


@pytest.mark.xfail(strict=True, reason="a sub-domain is another host: it counts when the registry lists it (`hosts`), and the registry does not list api.opencode.ai")
@pytest.mark.parametrize("url", ["https://api.opencode.ai/v1"])
def test_an_endpoint_on_a_spelling_of_the_listed_host_gets_its_header(pm, session, url):
    assert pm.serving_headers(url) == _rig_headers(pm, "sess-42")


@pytest.mark.parametrize("url", [
    OTHER_URL, "https://notopencode.ai/v1", "https://example.test/opencode.ai", "https://example.test/?h=opencode.ai",
    "https://opencode.ai.example.test/v1", "http://127.0.0.1:11434/v1", "os.environ/OPENCODE_BASE", "", None])
def test_any_other_endpoint_gets_none(pm, session, url):
    assert pm.serving_headers(url) == {}


def test_the_session_id_comes_from_the_file_beside_the_gateway_config(pm, tmp_path, monkeypatch):
    monkeypatch.delenv("LITELLM_DIR", raising=False)
    (tmp_path / "opencode-session").write_text("beside-config", encoding="utf-8")
    monkeypatch.setenv("LITELLM_CONFIG", str(tmp_path / "config.yaml"))
    assert pm.serving_headers(HOST_URL) == _rig_headers(pm, "beside-config")
    monkeypatch.setenv("LITELLM_DIR", str(tmp_path / "elsewhere"))
    assert pm.serving_headers(HOST_URL) == _rig_headers(pm, pm.HEADER_FALLBACK), "LITELLM_DIR wins, and a missing file is the fallback id"


def test_a_missing_or_empty_session_file_is_the_fallback_id_not_a_missing_header(pm, tmp_path, monkeypatch):
    monkeypatch.setenv("LITELLM_DIR", str(tmp_path))
    assert pm.serving_headers(HOST_URL) == _rig_headers(pm, "rig")
    (tmp_path / "opencode-session").write_text("  \n", encoding="utf-8")
    assert pm.serving_headers(HOST_URL) == _rig_headers(pm, "rig")


# ------------------------------------------------------------------------------------ the direct callers

class _Answer(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _reply(content="118"):
    return _Answer(json.dumps({"choices": [{"message": {"content": content}}], "usage": {"total_tokens": 7}}).encode())


def _sent(request):
    return {name.lower(): value for name, value in request.header_items()}


@pytest.fixture
def tool_probe(monkeypatch):
    monkeypatch.syspath_prepend(LITELLM)
    import tool_probe as module
    monkeypatch.setattr(module, "spent_note", lambda provider, model: "")
    monkeypatch.setattr(module, "record_probe_spend", lambda provider, tokens: None)
    monkeypatch.setattr(module, "env_value", lambda name: "k-" + name)
    return module


@pytest.fixture
def bench(tool_probe, monkeypatch):
    monkeypatch.syspath_prepend(LITELLM)
    module = conftest._load_module_from_path(os.path.join(LITELLM, "model-context-bench"), "model_context_bench", {})
    monkeypatch.setattr(module, "key", lambda name: "k-" + name)
    return module


def _recording_opener(monkeypatch, module, seen):
    def opener(request, timeout=None):
        seen.append(request)
        return _reply()
    monkeypatch.setattr(module.urllib.request, "urlopen", opener)


def test_direct_attempt_sends_the_header_the_endpoint_requires(tool_probe, session, monkeypatch):
    seen = []
    _recording_opener(monkeypatch, tool_probe, seen)
    tool_probe.direct_attempt(HOST_URL, "SOME_KEY", "m", provider="p")
    assert len(seen) == 1
    head = _sent(seen[0])
    assert head[HEADER] == "sess-42" and head["authorization"] == "Bearer k-SOME_KEY" and head["content-type"] == "application/json"


def test_direct_attempt_adds_nothing_for_an_endpoint_that_requires_nothing(tool_probe, session, monkeypatch):
    seen = []
    _recording_opener(monkeypatch, tool_probe, seen)
    tool_probe.direct_attempt(OTHER_URL, "SOME_KEY", "m", provider="p")
    assert HEADER not in _sent(seen[0])


def test_the_benchs_direct_ask_sends_the_header_the_endpoint_requires(bench, session, monkeypatch):
    seen = []
    _recording_opener(monkeypatch, bench, seen)
    text, _took, error = bench.ask(HOST_URL, "SOME_KEY", "m", "how many?", 30, provider="p")
    assert error is None and text == "118"
    head = _sent(seen[0])
    assert head[HEADER] == "sess-42" and head["authorization"] == "Bearer k-SOME_KEY"


def test_the_benchs_direct_ask_adds_nothing_for_an_endpoint_that_requires_nothing(bench, session, monkeypatch):
    seen = []
    _recording_opener(monkeypatch, bench, seen)
    bench.ask(OTHER_URL, "SOME_KEY", "m", "how many?", 30, provider="p")
    assert HEADER not in _sent(seen[0])


# ------------------------------------------------------------------------------ the other callers, in source

def test_the_provider_probes_ask_the_one_table_for_their_headers():
    """`model-probe`, `model-score` and `provider-state` build a request for a host picked at run time: the header goes in through
    `provider_map.serving_headers(<that url>)`, and the file is read nowhere else (no tool tests a host or opens the session file)."""
    for name in ("model-probe", "model-score", "provider-state", "model-catalog"):
        with open(conftest.gateway_file(name), encoding="utf-8") as handle:
            assert "provider_map.serving_headers(" in handle.read(), name


def test_only_the_one_table_names_the_session_header_or_file():
    found = []
    for rel, path in conftest.gateway_tree(skip_dirs=("__pycache__",)):
        name = rel.rsplit("/", 1)[-1]
        if name.startswith(".") or name.endswith((".json", ".md", ".yaml")):
            continue
        with open(path, encoding="utf-8", errors="replace") as handle:
            text = handle.read()
        if re.search(r"opencode-session|\"x-opencode-session\"|'x-opencode-session'", text):
            found.append(rel)
    assert found == ["provider_map.py", "session_header.py"], "the session header and file are named in provider_map.py (the fixed value) and session_header.py (the per-room one) only: %s" % found
