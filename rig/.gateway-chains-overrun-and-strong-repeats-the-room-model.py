#!/usr/bin/env python3
"""rig-model-2026-10-03-gateway-chains-overrun-and-strong-repeats-the-room-model, items 1 and 4: the two
gateway callback files (LXC 104, /etc/litellm).

  chain_deadline.py  the OpenAI SDK's own retries are switched off. Measured on the gateway (litellm 1.99.0)
                     against a server that never answers, a 5 s timeout cost three connections per attempt on
                     `nvidia_nim/` (0.3 s, 5.8 s, 11.6 s) and one on `openrouter/` and `mistral/`: LiteLLM drops
                     `max_retries` for the providers it routes through its OpenAI handler, so the SDK default of
                     2 retries ran inside ONE Router.make_call that the module neither counted nor clamped. A
                     `strong` row (`timeout: 120`) therefore took 362 s of a 240 s budget: 327 of the 1,059
                     chain_deadline stops of 10-01..10-03 read "362 s ... after 1 attempt(s)". After: 9
                     connections for 3 links x 3 router attempts at a 2 s timeout, 27 before.
  strip_thinking.py  an assistant message with neither content nor tool_calls is given content " " (and an
                     empty tool_calls list is dropped) before a Mistral deployment sees it. Mistral answers 400
                     "Assistant message must have either content or tool_calls, but not none." to "", null and
                     "" with tool_calls [] (measured against api.mistral.ai, 2026-10-03), and 200 to " ".
                     Room d5b300de died on it after 29 calls.

After this script: `/usr/local/bin/litellm-reload --why gateway-chains-overrun` (about 30 s of downtime, the
callbacks are imported at start), then check `journalctl -u litellm --since -2min | grep -E "chain_deadline:
loaded|could not switch off"`.

Usage:  python3 rig/.gateway-chains-overrun-and-strong-repeats-the-room-model.py [--root DIR] [--dry-run]
        --root prefixes every path (a rehearsal on a copy); --dry-run reads, matches and checks, writes nothing.

Idempotent: a target already at the shipped content prints "already installed"; a hunk whose new text is
already there is skipped. Exact anchors, each matching exactly once, or the target is left untouched and the
script exits 2. A file that is not the one the anchors were cut from (drift) is patched through its anchors
and said so; its md5 then differs from the repo's, which the install step must look at. The result is
syntax-checked (ast) before it is written, written through a temp file in the same directory with the same
mode and `os.replace`, with a `.bak-gateway-chains-overrun-and-strong-repeats-the-room-model` beside it, then read back.
"""
import argparse
import ast
import hashlib
import io
import os
import sys
import tempfile

SLUG = 'gateway-chains-overrun-and-strong-repeats-the-room-model'

TARGETS = [
    {
        'path': '/etc/litellm/chain_deadline.py',
        'kind': 'py',
        'mode': '0644',
        'old_md5': '93bca7f72fe4f75c0ac81a7fc15e7b85',
        'new_md5': 'c506f2b3aeca409d015271589c2bdfc9',
        'hunks': [
            ('    return await _original_common(self, e, *args, **kwargs)\n\n\nif not getattr(_original_make_call, "_rig_chain_deadline", False):\n    for fn in (_make_call, _get_timeout, _time_to_sleep_before_retry, _common_utils):\n        fn._rig_chain_deadline = True\n',
             '    return await _original_common(self, e, *args, **kwargs)\n\n\n# The OpenAI SDK retries a timed-out call twice on its own (rig-model-2026-10-03-gateway-chains-overrun...).\n# Measured on LXC 104 against a server that never answers, a 5 s `timeout` took three connections per link on\n# `nvidia_nim/...` and one on `openrouter/...` and `mistral/...`: LiteLLM drops `max_retries` for the\n# providers it routes through its OpenAI handler (a row\'s `max_retries: 0` and a call\'s `max_retries=0` both\n# left the client at 2). So a 120 s NIM row cost 360 s inside ONE Router.make_call, which this module neither\n# counts nor clamps: 327 of the 1,059 chain_deadline stops of 10-01..10-03 read "362 s ... after 1 attempt".\n# The Router has num_retries and fallbacks for a failed attempt; the SDK\'s retries only hide time from them.\ntry:\n    from litellm.llms.openai.openai import OpenAIChatCompletion\n    _original_get_client = OpenAIChatCompletion._get_openai_client\n\n    def _get_openai_client(self, *args, **kwargs):\n        if len(args) > 5:                       # (is_async, api_key, api_base, api_version, timeout, max_retries)\n            args = args[:5] + (0,) + args[6:]\n        else:\n            kwargs["max_retries"] = 0\n        return _original_get_client(self, *args, **kwargs)\n\n    if not getattr(_original_get_client, "_rig_no_sdk_retries", False):\n        _get_openai_client._rig_no_sdk_retries = True\n        OpenAIChatCompletion._get_openai_client = _get_openai_client\nexcept Exception as _error:                                       # noqa: BLE001 - the clamp still works\n    _say("could not switch off the OpenAI SDK\'s own retries: %s" % _error)\n\nif not getattr(_original_make_call, "_rig_chain_deadline", False):\n    for fn in (_make_call, _get_timeout, _time_to_sleep_before_retry, _common_utils):\n        fn._rig_chain_deadline = True\n'),
        ],
    },
    {
        'path': '/etc/litellm/strip_thinking.py',
        'kind': 'py',
        'mode': '0644',
        'old_md5': '71ebeef1654c21134fba18352ec1a04d',
        'new_md5': 'b5a9b1f61accdd4048ddd82462528f11',
        'hunks': [
            ('        print("strip_thinking: %s - prompt_cache_key set (room)" % model)\n        return kwargs\n\n    async def async_pre_call_deployment_hook(self, kwargs, call_type):\n        """Деплойментний гачок: `kwargs["model"]` тут - вже обране розгортання\n        (`nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b`), не аліас лінії - саме те, що потрібно, щоб\n',
             '        print("strip_thinking: %s - prompt_cache_key set (room)" % model)\n        return kwargs\n\n    # rig-model-2026-10-03-gateway-chains-overrun-and-strong-repeats-the-room-model, item 4: room d5b300de died\n    # after 29 calls on Mistral 400 "Assistant message must have either content or tool_calls, but not none."\n    # A model\'s empty turn (no text, no tool call) is stored in the room\'s history and sent back on every\n    # later request; the other providers accept it, Mistral does not. Measured on LXC 104 against\n    # api.mistral.ai, 2026-10-03: content "" -> 400, content null -> 400, content "" with tool_calls [] -> 400,\n    # content " " -> 200, content "." -> 200, dropping the message -> 200.\n    EMPTY_TURN_PROVIDERS = ("mistral/",)\n    EMPTY_TURN_TEXT = " "\n\n    @staticmethod\n    def _is_empty_content(content):\n        if content is None:\n            return True\n        if isinstance(content, str):\n            return content == ""\n        if isinstance(content, list):\n            return len(content) == 0\n        return False\n\n    def _repair_empty_turns(self, kwargs, model):\n        """Give an assistant message with neither text nor tool calls a single space, and drop an empty\n        `tool_calls` list. Mistral deployments only; returns the same kwargs."""\n        if not str(model or "").startswith(self.EMPTY_TURN_PROVIDERS):\n            return kwargs\n        messages = (kwargs or {}).get("messages")\n        if not isinstance(messages, list):\n            return kwargs\n        fixed = 0\n        out = []\n        for message in messages:\n            if isinstance(message, dict) and message.get("role") == "assistant":\n                calls = message.get("tool_calls")\n                empty_calls = isinstance(calls, list) and len(calls) == 0\n                if (calls is None or empty_calls) and self._is_empty_content(message.get("content")):\n                    message = dict(message)\n                    message["content"] = self.EMPTY_TURN_TEXT\n                    message.pop("tool_calls", None)\n                    fixed += 1\n                elif empty_calls:\n                    message = dict(message)\n                    message.pop("tool_calls", None)\n                    fixed += 1\n            out.append(message)\n        if fixed:\n            kwargs["messages"] = out\n            print("strip_thinking: %s - %d empty assistant turn(s) repaired before the provider saw them"\n                  % (model, fixed))\n        return kwargs\n\n    async def async_pre_call_deployment_hook(self, kwargs, call_type):\n        """Деплойментний гачок: `kwargs["model"]` тут - вже обране розгортання\n        (`nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b`), не аліас лінії - саме те, що потрібно, щоб\n'),
            ('        try:\n            model = (kwargs or {}).get("model")\n            kwargs = self._with_cache_key(kwargs, model)\n            if not self._needs_thinking_off(model):\n                return kwargs\n            extra = dict((kwargs or {}).get("extra_body") or {})\n',
             '        try:\n            model = (kwargs or {}).get("model")\n            kwargs = self._with_cache_key(kwargs, model)\n            kwargs = self._repair_empty_turns(kwargs, model)\n            if not self._needs_thinking_off(model):\n                return kwargs\n            extra = dict((kwargs or {}).get("extra_body") or {})\n'),
        ],
    },
]


def md5(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def read(path):
    with io.open(path, encoding="utf-8", newline="") as fh:
        return fh.read()


def write_atomically(path, text, mode):
    folder = os.path.dirname(path) or "."
    os.makedirs(folder, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=folder, prefix=os.path.basename(path) + ".", suffix=".new")
    try:
        with io.open(handle, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def backup(path):
    copy = path + ".bak-" + SLUG
    if os.path.exists(path) and not os.path.exists(copy):
        with io.open(path, "rb") as src, io.open(copy, "wb") as dst:
            dst.write(src.read())
        return copy
    return copy if os.path.exists(copy) else ""


def prepare(target, root):
    """(code, job): everything is checked in memory first; `job` is None when the target is already installed."""
    path = os.path.join(root, target["path"].lstrip("/")) if root else target["path"]
    exists = os.path.exists(path)
    mode = int(target["mode"], 8)
    if exists:
        mode = os.stat(path).st_mode & 0o7777
    if target["kind"] == "create":
        if exists and md5(read(path)) == target["new_md5"]:
            print("%s: already installed" % path)
            return 0, None
        text = target["content"]
        drift = exists
        if exists:
            print("%s: exists with other content - replaced (backup kept)" % path)
    else:
        if not exists:
            print("%s: missing - nothing to patch" % path, file=sys.stderr)
            return 2, None
        text = read(path)
        now = md5(text)
        if now == target["new_md5"]:
            print("%s: already installed" % path)
            return 0, None
        drift = now != target["old_md5"]
        if drift:
            print("%s: DRIFT - md5 %s is neither the base (%s) nor the shipped file (%s); patching through "
                  "the anchors only" % (path, now, target["old_md5"], target["new_md5"]))
        for number, (old, new) in enumerate(target["hunks"], 1):
            if text.count(new) == 1 and old != new and new not in old:
                print("%s: hunk %d already in place" % (path, number))
                continue
            found = text.count(old)
            if found != 1:
                print("%s: hunk %d anchor matches %d times, not once - refusing, nothing written anywhere"
                      % (path, number, found), file=sys.stderr)
                return 2, None
            text = text.replace(old, new, 1)
        if not drift and md5(text) != target["new_md5"]:
            print("%s: the patched text is not the shipped file (md5 %s) - refusing" % (path, md5(text)),
                  file=sys.stderr)
            return 2, None
    if target["kind"] in ("py", "create"):
        try:
            ast.parse(text, filename=path)
        except SyntaxError as error:
            print("%s: the patched text does not parse (%s) - refusing" % (path, error), file=sys.stderr)
            return 2, None
    return 0, {"path": path, "text": text, "mode": mode, "drift": drift, "new_md5": target["new_md5"]}


def install(job):
    path, text, drift = job["path"], job["text"], job["drift"]
    kept = backup(path)
    write_atomically(path, text, job["mode"])
    back = read(path)
    if back != text or (not drift and md5(back) != job["new_md5"]):
        print("%s: read-back differs from what was written" % path, file=sys.stderr)
        return 2
    print("%s: installed, md5 %s%s%s" % (path, md5(back), " (backup %s)" % kept if kept else "",
                                         " [drifted base: differs from the repo file]" if drift else ""))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default="")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    jobs = []
    for target in TARGETS:                       # all targets are matched before any is written
        code, job = prepare(target, args.root)
        if code:
            return code
        if job:
            jobs.append(job)
    worst = 0
    for job in jobs:
        if args.dry_run:
            print("%s: would install (md5 %s)%s" % (job["path"], md5(job["text"]),
                                                    " [drifted base]" if job["drift"] else ""))
        else:
            worst = max(worst, install(job))
    return worst


if __name__ == "__main__":
    sys.exit(main())
