"""Tier 1b: a thought signature survives two tool turns through the REAL litellm 1.99.0 Gemini adapter, and a history that lost it
is repaired once the deployment has said so (rig-model-2026-10-04-gemini-thought-signature-400).

The Gemini API is a local HTTP stub that behaves like the real one where it matters: a `functionCall` part of a model turn that
carries no `thoughtSignature` is answered 400 "Function call is missing a thought_signature in functionCall parts", and a model turn
is answered with a call that carries a signature of its own. The deployment is named `gemini/stub-thinker`: not a name LiteLLM's own
`_is_gemini_3_or_newer` knows, which is the case that killed rooms (an alias such as `-latest`, a preview model).

  * the signature a response carries comes back in the next request, untouched (the placeholder never replaces a real one);
  * a client that rewrote the history without the signatures gets the 400 once; the failure is the evidence, kept per deployment,
    and the same history then goes through with the placeholder.

Needs `litellm` (1.99.0, what runs on LXC 104): skipped where it is not installed. Run in a 109 slot:
`rig-test-env 1b --slot <name>` (rig/run-tests --tier 1b). Never on the operator's workstation.
"""
import asyncio
import importlib.util
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

litellm = pytest.importorskip("litellm")
pytest.importorskip("litellm.router")

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(os.path.dirname(HERE), "core", "litellm", "strip_thinking.py")
REAL = "UkVBTFNJRy0x"
ERROR = {"error": {"code": 400, "status": "INVALID_ARGUMENT",
                   "message": "Function call is missing a thought_signature in functionCall parts. This is required for tools "
                              "to work correctly."}}


def is_call(part):
    return "functionCall" in part or "function_call" in part                 # the adapter's body spells it either way


def signature_of(part):
    return part.get("thoughtSignature") or part.get("thought_signature")


class GeminiStub(object):
    def __init__(self):
        self.requests = []                  # the bodies it was sent
        self.refused = 0
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                stub.requests.append(body)
                contents = body.get("contents") or []
                unsigned = any(is_call(part) and not signature_of(part)
                               for turn in contents if turn.get("role") == "model" for part in turn.get("parts", [])[:1])
                if unsigned:
                    stub.refused += 1
                    status, payload = 400, ERROR
                else:
                    answered = sum(1 for turn in contents for part in turn.get("parts", []) if "functionResponse" in part or "function_response" in part)
                    part = ({"text": "done"} if answered >= 2 else
                            {"functionCall": {"name": "terminal", "args": {"command": "ls %d" % answered}},
                             "thoughtSignature": REAL + str(answered)})
                    status, payload = 200, {"candidates": [{"content": {"role": "model", "parts": [part]}, "finishReason": "STOP",
                                                            "index": 0}],
                                            "usageMetadata": {"promptTokenCount": 1, "candidatesTokenCount": 1, "totalTokenCount": 2}}
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def signatures(self):
        """Every thoughtSignature of every functionCall part the stub was sent, in request order."""
        return [[signature_of(part) for turn in body.get("contents", []) if turn.get("role") == "model"
                 for part in turn.get("parts", []) if is_call(part)] for body in self.requests]


_LOADED = {}


@pytest.fixture()
def gateway(tmp_path):
    """The callback is loaded and registered ONCE: litellm keeps the instances it was first given, so a second copy of the module would
    be registered beside the first and the first would write to the first test's directory."""
    if not _LOADED:
        spec = importlib.util.spec_from_file_location("strip_thinking_1b", SOURCE)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        litellm.callbacks = [module.StripThinking()]
        _LOADED["module"] = module
    module = _LOADED["module"]
    module.SIGNATURE_FILE = str(tmp_path / "continuation-signatures.json")
    stub = GeminiStub()
    yield module, stub
    stub.server.shutdown()


TOOLS = [{"type": "function", "function": {"name": "terminal", "description": "run",
                                           "parameters": {"type": "object", "properties": {"command": {"type": "string"}}}}}]


async def ask(stub, messages):
    return await litellm.acompletion(model="gemini/stub-thinker", api_key="stub", api_base=stub.url, messages=messages,
                                     tools=TOOLS, max_tokens=64)


def call_of(response):
    return response.choices[0].message.tool_calls[0]


def echo(call, result):
    """What a client sends back for a tool call it received: the call and its result."""
    return [{"role": "assistant", "content": None,
             "tool_calls": [{"id": call.id, "type": "function",
                             "function": {"name": call.function.name, "arguments": call.function.arguments}}]},
            {"role": "tool", "tool_call_id": call.id, "content": result}]


def test_the_signature_of_each_turn_comes_back_untouched_through_two_tool_turns(gateway):
    module, stub = gateway

    async def scenario():
        messages = [{"role": "user", "content": "list"}]
        first = call_of(await ask(stub, messages))
        messages += echo(first, "a")
        second = call_of(await ask(stub, messages))
        messages += echo(second, "b")
        return await ask(stub, messages)
    final = asyncio.run(scenario())
    assert final.choices[0].message.content == "done"
    assert stub.refused == 0
    assert stub.signatures()[1] == [REAL + "0"], "turn one's own signature, not the placeholder"
    assert stub.signatures()[2] == [REAL + "0", REAL + "1"]
    assert not os.path.exists(module.SIGNATURE_FILE), "nothing failed, so nothing was learned"


def test_a_history_that_lost_its_signatures_is_refused_once_then_repaired(gateway):
    module, stub = gateway
    lost = [{"role": "user", "content": "list"},
            {"role": "assistant", "content": None,
             "tool_calls": [{"id": "call_1", "type": "function", "function": {"name": "terminal", "arguments": "{\"command\": \"ls\"}"}}]},
            {"role": "tool", "tool_call_id": "call_1", "content": "a"}]

    async def scenario():
        with pytest.raises(Exception) as refused:
            await ask(stub, lost)
        assert "thought_signature" in str(refused.value)
        deadline = time.time() + 5
        while time.time() < deadline and not os.path.exists(module.SIGNATURE_FILE):
            await asyncio.sleep(0.1)                       # the failure is logged after the call has raised
        learned = json.load(open(module.SIGNATURE_FILE))["models"]
        assert list(learned) == ["stub-thinker"] and learned["stub-thinker"]["count"] == 1
        before = len(stub.requests)
        answer = await ask(stub, lost)
        assert answer.choices[0].message.tool_calls, "the same history goes through now"
        assert stub.signatures()[before] == [module.PLACEHOLDER_SIGNATURE]
    asyncio.run(scenario())
    assert stub.refused == 1, "only the first request was refused"
