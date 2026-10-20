#!/usr/bin/env python3
"""The nightly bench measures the deployment it names: no router fallback, and an exact served check.

Measured on the gateway 2026-09-23:

* `model-bench-refresh` 2026-09-22 04:50 asked `opencode-go:kimi-k3` through `proxy:plan-paid-fb2`, and the
  answer came from `ollama/qwen3:4b`. The group named was kimi-k3's own, but the router's `fallbacks:`
  entry for `plan-paid-fb2` was free to hand the request on once opencode.ai refused it (its month is
  spent) - so a request meant for one paid deployment walked the chain and spent a local model's turn.
  The verdict was voided by the name check that time, but only because the two names share nothing.
* The name check is a substring test: `model in answered`. `opencode-go|glm-5.3` is on file as
  `tools_ok: true` via `proxy:plan-paid-fb1`, served by `nvidia_nim/z-ai/glm-5.3-flash` (2026-09-20 05:58):
  "glm-5.3" is a substring of "glm-5.3-flash", so another provider's other model's answer was filed under
  opencode-go's glm-5.3.

Fix:
* `tool_probe.proxy_attempt(..., no_fallbacks=True)` sends `disable_fallbacks: true`, which LiteLLM's
  router pops from the request (router.py `async_function_with_fallbacks`) and honours: a refusal comes
  back as a refusal. Default False, so `model-guard`, which walks a lane the way a room does, is unchanged.
* `model-context-bench` passes it, and owns a verdict only when the `x-litellm-model-name` that answered
  is the deployment's own litellm model string (`:free` and `ollama_chat/`=`ollama/` normalised) - not a
  substring of it.
* The one record on file that fails that test with a verdict is voided the same way the bench voids a
  fresh one (`tools_ok: None`, the old values kept under `tools_voided`), through `update_store`.

Idempotent; `.bak-the-bench-measures-the-deployment-it-names` first (only if absent); `ast.parse` before
install; temp file + fsync + `os.replace`, mode kept; asserted afterwards.
"""
import ast
import hashlib
import os
import sys
import tempfile

SLUG = "the-bench-measures-the-deployment-it-names"
PROBE = "/usr/local/lib/free-llm/tool_probe.py"
BENCH = "/usr/local/bin/model-context-bench"

P_SIG_OLD = '''def proxy_attempt(address, model_label=None, forced=False, system=SYSTEM_NUDGE, filler="",
                  max_tokens=None, timeout=120, token=None):
    """(ok, note, served) through the gateway. `ok is None` means we could not ask, which is not a verdict."""
'''
P_SIG_NEW = '''def proxy_attempt(address, model_label=None, forced=False, system=SYSTEM_NUDGE, filler="",
                  max_tokens=None, timeout=120, token=None, no_fallbacks=False):
    """(ok, note, served) through the gateway. `ok is None` means we could not ask, which is not a verdict.

    `no_fallbacks=True` is for a measurement of one deployment: the router must not hand the request down
    the group's `fallbacks:` chain. Measured 2026-09-22, the bench's `opencode-go:kimi-k3` request named
    `plan-paid-fb2` and was answered by ollama/qwen3:4b. A lane probe (`model-guard`) leaves it False,
    because a room's request does fall back and that is the path it is proving.
    """
'''
P_BODY_OLD = '''            "max_tokens": max_tokens or output_floor()}
    if forced:
        body["tool_choice"] = "required"
'''
P_BODY_NEW = '''            "max_tokens": max_tokens or output_floor()}
    if forced:
        body["tool_choice"] = "required"
    if no_fallbacks:
        # Popped by LiteLLM's router (`disable_fallbacks`), never sent to the provider.
        body["disable_fallbacks"] = True
'''

B_CALL_OLD = '''            verdict, why, who = tool_probe.proxy_attempt(address, model_label=model, forced=forced,
                                                         timeout=timeout)
'''
B_CALL_NEW = '''            verdict, why, who = tool_probe.proxy_attempt(address, model_label=model, forced=forced,
                                                         timeout=timeout, no_fallbacks=True)
'''
B_CHECK_OLD = '''        answered = served[-1] if served else ""
        if ok is not None and answered and model.replace(":free", "").lower() not in answered.lower():
'''
B_CHECK_NEW = '''        answered = served[-1] if served else ""
        if ok is not None and answered and not same_deployment(answered, litellm_model, model):
'''
B_DEF_OLD = '''def measure_tools(provider, model, url, keyvar, timeout):
'''
B_DEF_NEW = '''def same_deployment(answered, litellm_model, model):
    """Is the model that answered (`x-litellm-model-name`) the deployment we meant to measure?

    Equality of the litellm model strings, not a substring: `opencode-go|glm-5.3` was filed as a pass on
    2026-09-20 from an answer by `nvidia_nim/z-ai/glm-5.3-flash`, because "glm-5.3" is inside that name.
    `:free` and `ollama_chat/` vs `ollama/` are the two spellings LiteLLM itself varies.
    """
    def norm(text):
        text = str(text or "").strip().lower().replace(":free", "")
        return "ollama/" + text[len("ollama_chat/"):] if text.startswith("ollama_chat/") else text
    got = norm(answered)
    if "/" not in got:
        # A bare name (the body's `model`, when the header was missing) can only be compared by its tail.
        return got == norm(litellm_model).split("/")[-1] or got == norm(model).split("/")[-1]
    return got == norm(litellm_model)


def measure_tools(provider, model, url, keyvar, timeout):
'''

PREFIX = {"nim": "nvidia_nim", "google": "gemini", "groq": "groq", "mistral": "mistral",
          "openrouter": "openrouter", "openrouter-free": "openrouter", "ollama": "ollama",
          "opencode-go": "openai", "llm7": "openai"}


def md5(data):
    return hashlib.md5(data.encode("utf-8")).hexdigest()


def edit(text, old, new, name):
    found = text.count(old)
    if found != 1:
        sys.exit("anchor miss in %s: expected 1, found %d" % (name, found))
    return text.replace(old, new)


def install(path, original, new):
    ast.parse(new)
    mode = os.stat(path).st_mode & 0o7777
    bak = path + ".bak-" + SLUG
    if not os.path.exists(bak):
        with open(bak, "w", encoding="utf-8") as out:
            out.write(original)
        os.chmod(bak, mode)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix="." + os.path.basename(path) + ".")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(new)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    print("installed %s md5 %s (mode %o)" % (path, md5(new), mode))


def void_misfiled():
    """Void a stored gateway verdict whose `tools_served` is not the record's own deployment."""
    sys.path.insert(0, os.path.dirname(PROBE))
    sys.dont_write_bytecode = True
    import tool_probe                                             # noqa: E402

    def norm(text):
        text = str(text or "").strip().lower().replace(":free", "")
        return "ollama/" + text[len("ollama_chat/"):] if text.startswith("ollama_chat/") else text

    def mutate(store):
        voided = []
        for key, rec in store.items():
            if not isinstance(rec, dict) or "|" not in key or rec.get("tools_ok") is None:
                continue
            served = rec.get("tools_served")
            if not served or "/" not in str(served):
                continue
            provider, model = key.split("|", 1)
            want = norm("%s/%s" % (PREFIX.get(provider, provider), model))
            if norm(served) == want:
                continue
            rec["tools_voided"] = {"tools_ok": rec.get("tools_ok"), "tools_rate": rec.get("tools_rate"),
                                   "tools_path": rec.get("tools_path"), "tools_served": served,
                                   "tools_when": rec.get("tools_when"),
                                   "why": "voided 2026-09-23 (%s): answered by %s, not %s" % (SLUG, served, want)}
            rec["tools_ok"] = None
            rec["tools_rate"] = None
            rec["tools_note"] = "not measured: %s answered instead of %s" % (str(served)[:60], model[:60])
            voided.append("%s (served by %s)" % (key, served))
        return voided

    return tool_probe.update_store(mutate)


def main():
    probe = open(PROBE, encoding="utf-8").read()
    if "no_fallbacks=False" in probe:
        print("tool_probe.py: already patched")
    else:
        new = edit(probe, P_SIG_OLD, P_SIG_NEW, "proxy_attempt signature")
        new = edit(new, P_BODY_OLD, P_BODY_NEW, "proxy_attempt body")
        install(PROBE, probe, new)

    bench = open(BENCH, encoding="utf-8").read()
    if "def same_deployment(" in bench:
        print("model-context-bench: already patched")
    else:
        new = edit(bench, B_DEF_OLD, B_DEF_NEW, "def measure_tools")
        new = edit(new, B_CALL_OLD, B_CALL_NEW, "proxy_attempt call")
        new = edit(new, B_CHECK_OLD, B_CHECK_NEW, "served check")
        install(BENCH, bench, new)

    voided = void_misfiled()
    print("records voided now: %d %s" % (len(voided), "; ".join(voided)))

    probe_disk = open(PROBE, encoding="utf-8").read()
    bench_disk = open(BENCH, encoding="utf-8").read()
    ast.parse(probe_disk)
    ast.parse(bench_disk)
    assert probe_disk.count('body["disable_fallbacks"] = True') == 1
    assert bench_disk.count("no_fallbacks=True") == 1 and bench_disk.count("not same_deployment(") == 1
    assert "not in answered.lower()" not in bench_disk
    assert os.access(BENCH, os.X_OK)
    # The check itself, on the two cases measured.
    namespace = {}
    exec(B_DEF_NEW.split("def measure_tools")[0], namespace)   # noqa: S102 - our own text, asserted above
    same = namespace["same_deployment"]
    assert not same("nvidia_nim/z-ai/glm-5.3-flash", "openai/glm-5.3", "glm-5.3")
    assert not same("ollama/qwen3:4b", "openai/kimi-k3", "kimi-k3")
    assert same("ollama/qwen3:4b", "ollama_chat/qwen3:4b", "qwen3:4b")
    assert same("openrouter/qwen/qwen3.8-27b:free", "openrouter/qwen/qwen3.8-27b:free", "qwen/qwen3.8-27b:free")
    print("assertions passed; md5 tool_probe.py %s model-context-bench %s" % (md5(probe_disk), md5(bench_disk)))


if __name__ == "__main__":
    main()
