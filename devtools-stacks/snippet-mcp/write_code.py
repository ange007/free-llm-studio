"""One bare chat completion to the `snippet` lane: a compact spec in, code out.

Why this exists (measured 2026-09-23, rig-model-2026-09-23-small-jobs-go-to-small-providers):
a room's request is p10 27,327 / p50 47,922 prompt tokens, and only 4% of 4,937 room calls fit 6,144.
So mistral, groq, llm7, most of google and the local granite4:tiny-h - providers whose per-request limit
is too small to carry a room - sit idle while nim and openrouter-free carry every lane. The existing
sub-agents do not change that: each is a full OpenHands agent with its own system prompt and tool
schemas, so even a one-line job starts at the size of a room's first step.

What goes out here is the opposite: no OpenHands system prompt, no tool list, one user message holding
only what the job needs. The worker's answer is never trusted - the caller runs the tests.

Pure functions plus one HTTP call, so `measurements/snippet-lane-bench.py` exercises exactly the prompt
the tool sends. Imported by `snippet-mcp/server.py`; it has no MCP dependency of its own.
"""
import json
import re
import time

import requests

LANE = "snippet"
# The whole request has to fit the smallest window in the chain: granite4:tiny-h runs at num_ctx 8192
# with `max_input_tokens: 6144` on its row (model-plan LOCAL_NUM_CTX 8192 - LOCAL_OUTPUT_RESERVE 2048).
# A prompt the local floor cannot take is a prompt the lane cannot promise to answer.
PROMPT_CAP = 6000
MAX_OUTPUT = 2048

SYSTEM = (
    "You write code to a specification. Answer with exactly one fenced code block in the requested "
    "language holding the complete code asked for, and nothing else: no explanation before or after, "
    "no example usage, no tests unless the specification asks for tests. Keep every name, signature "
    "and behaviour the specification states. Use only the language's standard library unless the "
    "specification or the context names a dependency. If the context shows existing code, match its "
    "style and conventions."
)

FENCE = {
    "python": "python", "py": "python", "php": "php", "javascript": "javascript", "js": "javascript",
    "typescript": "typescript", "ts": "typescript", "tsx": "tsx", "jsx": "jsx", "sql": "sql",
    "bash": "bash", "sh": "bash", "shell": "bash", "go": "go", "rust": "rust", "java": "java",
    "css": "css", "scss": "scss", "html": "html", "vue": "vue", "regex": "regex", "json": "json",
    "yaml": "yaml",
}


def fence_of(language):
    lang = str(language or "").strip().lower()
    return FENCE.get(lang, re.sub(r"[^a-z0-9+#-]", "", lang) or "text")


def build_messages(spec, language, context_snippets=None, tests="", signature=""):
    """The two messages the worker sees. Sections that are empty are left out, not sent as headings."""
    fence = fence_of(language)
    parts = ["## Task\n" + str(spec or "").strip(), "## Language\n" + fence]
    if str(signature or "").strip():
        parts.append("## Signature / interface to implement exactly\n```%s\n%s\n```"
                     % (fence, str(signature).strip()))
    snippets = context_snippets
    if isinstance(snippets, str):
        snippets = [snippets] if snippets.strip() else []
    snippets = [str(s).strip() for s in (snippets or []) if str(s or "").strip()]
    if snippets:
        parts.append("## Context from the repository (read-only; do not repeat it back)\n"
                     + "\n\n".join("```\n%s\n```" % s for s in snippets))
    if str(tests or "").strip():
        parts.append("## Tests the code must pass\n```\n%s\n```" % str(tests).strip())
    parts.append("## Output\nOne ```%s code block with the complete code." % fence)
    return [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": "\n\n".join(parts)}]


def estimate_tokens(messages):
    """A deliberately pessimistic count for when the gateway cannot count: 3 characters a token."""
    return sum(len(m.get("content") or "") for m in messages) // 3 + 8 * len(messages)


def count_tokens(base_url, key, messages, timeout=20):
    """(tokens, how): the gateway's own counter for the lane, or the pessimistic estimate."""
    try:
        r = requests.post(base_url + "/utils/token_counter", timeout=timeout,
                          headers={"Authorization": "Bearer " + key},
                          json={"model": LANE, "messages": messages})
        if r.ok and isinstance(r.json().get("total_tokens"), int):
            return int(r.json()["total_tokens"]), "gateway"
    except Exception:                                        # noqa: BLE001 - fall back, never guess low
        pass
    return estimate_tokens(messages), "estimate"


def extract_code(text, language):
    """The first fenced block in the requested language, else the first block, else the bare text."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    blocks = re.findall(r"```([A-Za-z0-9_+#.-]*)[^\n]*\n(.*?)```", text, flags=re.S)
    if not blocks:
        return text, False
    want = fence_of(language)
    aliases = {k for k, v in FENCE.items() if v == want} | {want}
    for tag, body in blocks:
        if tag.lower() in aliases:
            return body.rstrip() + "\n", True
    return blocks[0][1].rstrip() + "\n", True


def write_code(base_url, key, spec, language, context_snippets=None, tests="", signature="",
               room="", model=LANE, timeout=150, cap=PROMPT_CAP):
    """Send one completion to the lane and return code, or refuse with the size. Never truncates."""
    if not str(spec or "").strip():
        return {"ok": False, "error": "`spec` is empty - say what the code must do"}
    if not str(language or "").strip():
        return {"ok": False, "error": "`language` is empty"}
    messages = build_messages(spec, language, context_snippets, tests, signature)
    tokens, how = count_tokens(base_url, key, messages)
    if tokens > cap:
        return {"ok": False, "refused": "too_large", "prompt_tokens": tokens, "counted_by": how,
                "cap": cap,
                "error": ("the assembled prompt is %d tokens (%s); the %s lane accepts at most %d. Nothing "
                          "was sent and nothing was cut. Paste less context (only the signatures the code "
                          "calls), or do this job yourself - a job that needs more context than this is "
                          "not a snippet." % (tokens, how, LANE, cap))}
    headers = {"Authorization": "Bearer " + key,
               # A name, not a credential: the proxy files it under `spend_logs_metadata`, which is how a
               # worker call is told apart from the room's own steps in LiteLLM_SpendLogs.
               "x-litellm-spend-logs-metadata": json.dumps(
                   {"caller": "mcp-write-code", "via": "header", "room": str(room or "")}, sort_keys=True)}
    body = {"model": model, "messages": messages, "max_tokens": MAX_OUTPUT, "temperature": 0.1}
    started = time.time()
    try:
        r = requests.post(base_url + "/chat/completions", headers=headers, json=body, timeout=timeout)
    except Exception as exc:                                 # noqa: BLE001 - reported to the model
        return {"ok": False, "error": "%s %s" % (type(exc).__name__, str(exc)[:160]),
                "prompt_tokens": tokens, "seconds": round(time.time() - started, 1)}
    seconds = round(time.time() - started, 1)
    if not r.ok:
        return {"ok": False, "status": r.status_code, "error": r.text[:300], "prompt_tokens": tokens,
                "seconds": seconds}
    data = r.json()
    choice = ((data.get("choices") or [{}])[0] or {})
    text = ((choice.get("message") or {}).get("content")) or ""
    code, fenced = extract_code(text, language)
    usage = data.get("usage") or {}
    return {"ok": bool(code.strip()), "code": code, "fenced": fenced,
            # The alias comes back as `model`; the deployment that answered is only in the headers.
            "served_by": str(r.headers.get("x-litellm-model-name") or data.get("model") or "?"),
            "fallbacks": r.headers.get("x-litellm-attempted-fallbacks"),
            "finish_reason": choice.get("finish_reason"),
            "prompt_tokens": usage.get("prompt_tokens") or tokens,
            "completion_tokens": usage.get("completion_tokens"),
            "seconds": seconds}
