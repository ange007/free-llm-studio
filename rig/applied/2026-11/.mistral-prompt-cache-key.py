#!/usr/bin/env python3
"""Mistral deployments get `prompt_cache_key` = the room id (gateway, /etc/litellm/strip_thinking.py).

Measurement (spend log, LXC 104, 3 days to 2026-10-03): Mistral served 31% of 28.6M prompt tokens from cache
(`metadata.usage_object.prompt_tokens_details.cached_tokens`); the one constant hit was 3 712 tokens, the
system prompt every room shares. NVIDIA NIM and OpenRouter, same room prefixes, hit 85%. A six-call,
10 000-token growing-prefix test on lane `fast-fb4` (mistral/ministral-14b-latest): 0-20% cached without the
key, 99% with it. Mistral's docs: `prompt_cache_key` in the request body "increases the chance of a cache
hit". LiteLLM drops it as a top-level param for Mistral (`get_supported_openai_params`), so it goes in
`extra_body`, which `llm_http_handler` merges into the body. Same change, same file, as the nemotron
thinking switch already living in `async_pre_call_deployment_hook`; `config.yaml` is untouched.

Run on LXC 104 as root: python3 this.py [/etc/litellm/strip_thinking.py]; then `litellm-reload`.
Verify: journal line `strip_thinking: mistral/... - prompt_cache_key set (room)` and, over the next hour,
Mistral's cached_tokens share in the spend log.
"""
import ast
import hashlib
import os
import sys
import tempfile

PATH = sys.argv[1] if len(sys.argv) > 1 else "/etc/litellm/strip_thinking.py"
SLUG = "mistral-prompt-cache-key"
BAK = PATH + ".bak-" + SLUG
MARK = "CACHE_KEY_PROVIDERS"

EDITS = [
    (
        '''    async def async_pre_call_deployment_hook(self, kwargs, call_type):
''',
        '''    # rig-model-2026-09-30-more-capacity... item 1: Mistral routes a request to the cache replica by
    # `prompt_cache_key`; without it a stable prefix hit 0-20% (10 000-token A/B on `fast-fb4`, 2026-10-03),
    # with the room id as the key 99%. LiteLLM drops the key as a top-level param for Mistral
    # (`get_supported_openai_params`), so it travels in `extra_body`, which the http handler merges.
    CACHE_KEY_PROVIDERS = ("mistral/",)
    CACHE_KEY_OK = re.compile(r"^[A-Za-z0-9_.-]{8,64}$")

    @staticmethod
    def _room_key(kwargs):
        """The room id a request carries (spend-log claim first, then the session id), else ""."""
        for holder in (kwargs.get("metadata"), kwargs.get("litellm_metadata"),
                       (kwargs.get("litellm_params") or {}).get("metadata")):
            said = holder.get("spend_logs_metadata") if isinstance(holder, dict) else None
            if isinstance(said, dict) and said.get("room"):
                return str(said["room"])
        if kwargs.get("litellm_session_id"):
            return str(kwargs["litellm_session_id"])
        for holder in (kwargs.get("metadata"), kwargs.get("litellm_metadata")):
            if isinstance(holder, dict) and holder.get("session_id"):
                return str(holder["session_id"])
        return ""

    def _with_cache_key(self, kwargs, model):
        """Add `prompt_cache_key` (the room id) to a Mistral deployment; never overrides a caller's own."""
        if not str(model or "").startswith(self.CACHE_KEY_PROVIDERS):
            return kwargs
        extra = dict(kwargs.get("extra_body") or {})
        if extra.get("prompt_cache_key"):
            return kwargs
        key = self._room_key(kwargs)
        if not self.CACHE_KEY_OK.match(key):
            return kwargs
        extra["prompt_cache_key"] = key
        kwargs["extra_body"] = extra
        print("strip_thinking: %s - prompt_cache_key set (room)" % model)
        return kwargs

    async def async_pre_call_deployment_hook(self, kwargs, call_type):
''',
    ),
    (
        '''            model = (kwargs or {}).get("model")
            if not self._needs_thinking_off(model):
''',
        '''            model = (kwargs or {}).get("model")
            kwargs = self._with_cache_key(kwargs, model)
            if not self._needs_thinking_off(model):
''',
    ),
]


def main():
    text = open(PATH, encoding="utf-8").read()
    if MARK in text:
        print("already installed, nothing to do (md5 %s)" % hashlib.md5(text.encode()).hexdigest()[:8])
        return
    for old, new in EDITS:
        if text.count(old) != 1:
            sys.exit("anchor miss (%d matches), drift on the host - stop: %r" % (text.count(old), old[:70]))
        text = text.replace(old, new, 1)
    ast.parse(text)
    if not os.path.exists(BAK):
        with open(PATH, encoding="utf-8") as src, open(BAK, "w", encoding="utf-8") as out:
            out.write(src.read())
    mode = os.stat(PATH).st_mode & 0o777
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(PATH), prefix=".strip_thinking.")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, PATH)
    check = open(PATH, encoding="utf-8").read()
    if check.count(MARK) < 2 or "self._with_cache_key(kwargs, model)" not in check:
        sys.exit("post-install assertion failed")
    ast.parse(check)
    print("installed, md5 %s; now run litellm-reload" % hashlib.md5(check.encode()).hexdigest()[:8])


if __name__ == "__main__":
    main()
