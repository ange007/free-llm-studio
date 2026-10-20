#!/usr/bin/env python3
"""Give every Ollama deployment one context window, the chat API, and a max_input_tokens that is true.

The measurement (2026-09-23, gateway 192.168.1.162, local model host 192.168.1.112):

  `/etc/litellm/config.yaml` held six Ollama rows. Three hand-written ones (`code-local`, `fast-local`,
  `agent`) asked for num_ctx 32768 / 32768 / 40960; three generated ones (`bulk-fb4`, `fast-fb4`,
  `plan-paid-fb1`) were `ollama/qwen3:4b` with no num_ctx at all - so Ollama's default 4096 - on the
  generate API (no native tool calls), while claiming `max_input_tokens: 262144`.

  Ollama reloads a model whenever num_ctx changes, so qwen3:4b flipped between 32768 and 4096 depending
  on which row called it: a `fast-local` call took 140-165 s of swapping where the same model answered a
  direct call in 3.9 s. qwen3:4b at 32768 carries a 4.5 GiB KV cache (7.5 GB resident) and on 2026-09-22
  it left the host 1 MB of swap.

  KV cache = 2 x layers x kv_heads x head_dim x ctx x 2 bytes, shapes from Ollama's /api/show:
      qwen3:4b          36 x 8 x 128 -> 144 KiB/token: 8192 = 1152 MiB, 32768 = 4608 MiB
      qwen3:8b          36 x 8 x 128 -> 144 KiB/token: 8192 = 1152 MiB, 40960 = 5760 MiB
      qwen2.5-coder:7b  28 x 4 x 128 ->  56 KiB/token: 8192 =  448 MiB, 32768 = 1792 MiB

  Every locally served request in three days was under 250 prompt tokens; real room prompts are p50
  38,887 / p90 66,360 tokens, which a local model reads at 60-200 tok/s - it can never serve one inside
  any timeout. So the window is 8192 for every local row (one value per model, so no row ever forces a
  reload of another), and `max_input_tokens` says 8192 - 2048 of it, so the router's pre-call check
  (`enable_pre_call_checks: true` is already set) skips a local row for an oversize prompt instead of
  sending it there to time out after 120-300 s.

What changes:
  model-plan      PREFIX["ollama"] is `ollama_chat/`; a new pass `ollama_local_window` runs beside
                  `ollama_endpoints` - the last point that sees every deployment, generated and
                  hand-written - and sets model prefix, num_ctx, think:false (if unset), max_input_tokens,
                  and a zero price (if unset). The price is not cosmetic: LiteLLM only registers a model
                  that has one, and for an unregistered model the pre-call check fails to resolve
                  max_input_tokens, swallows the error and keeps the row. Measured after the first version
                  of this patch: a 44,995-token call to `agent` (qwen3:8b, unpriced) reached Ollama and
                  sat out its 300 s timeout; the priced qwen3:4b rows refused the same call in 0.0 s.
                  The price alone was still not enough (measured again after it: `agent` timed out a
                  second time): LiteLLM writes the window under `ollama_chat/<model>` only when two
                  deployments share the model, so a single-row model (`agent`, `code-local`) stays
                  unreadable. `local_window_hooked` lists `local_window.handler` in
                  litellm_settings.callbacks whenever the module is installed. And a context-window
                  refusal only follows `context_window_fallbacks` (`[]` here), never `fallbacks`: with
                  the check working, a 45k call to `agent` answered 400 in 0.0 s instead of reaching
                  `bulk`. `local_context_fallbacks` mirrors each local group's ordinary chain there.
  local_window.py (installed into /etc/litellm from next to this script) registers the full key for
                  every `ollama_chat/` deployment the running router holds, before each request.
  model-bootstrap the same prefix and fields on the rows a fresh host starts with (optional: it is not
                  installed on every host).
  model-guard,
  model-refusals  `ollama_chat/` joins the prefixes stripped before a deny key is matched, or a failing
                  local row could no longer be denied once it is written as `ollama_chat/`.

Usage: python3 .the-local-model-has-one-window.py [DIR]   (default /usr/local/bin)
Idempotent: re-running makes no further change.
"""

import ast
import hashlib
import io
import os
import shutil
import sys

SLUG = "the-local-model-has-one-window"

WINDOW_FUNCTION = '''

# rig-local-window-2026-09-23: one context window for every local deployment. Ollama reloads a model
# whenever num_ctx changes, so two rows asking for the same model with different windows evict each other:
# measured, `fast-local` (32768) and `bulk-fb4` (no num_ctx, Ollama's 4096) made qwen3:4b reload on every
# alternation and a call took 140-165 s against 3.9 s direct. 8192 holds every locally served request of
# three days (all under 250 prompt tokens) with a wide margin. KV cache = 2 x layers x kv_heads x head_dim
# x ctx x 2 bytes: qwen3:4b and qwen3:8b 1152 MiB at 8192 (4608 / 5760 MiB at 32768 / 40960),
# qwen2.5-coder:7b 448 MiB. The output reserve is what `max_input_tokens` leaves of the window, so the
# router's pre-call check sends a room prompt (p50 38,887 tokens) past the local rows instead of into them.
LOCAL_NUM_CTX = 8192
LOCAL_OUTPUT_RESERVE = 2048


def ollama_local_window(cfg):
    """Every Ollama deployment: `ollama_chat/`, num_ctx LOCAL_NUM_CTX, think off unless said, an honest
    max_input_tokens. Returns the model_names that changed.

    `ollama/` is the generate API - no native tool calls - and a generated fallback row claimed the
    catalogue's 262144 while Ollama served it at 4096. Hand-written rows are included on purpose: they are
    the other half of every reload.
    """
    changed = []
    for item in cfg.get("model_list") or []:
        params = item.get("litellm_params") or {}
        model = str(params.get("model") or "")
        if not model.startswith(("ollama/", "ollama_chat/")):
            continue
        before = repr((params, item.get("model_info")))
        if model.startswith("ollama/"):
            params["model"] = "ollama_chat/" + model[len("ollama/"):]
        params["num_ctx"] = LOCAL_NUM_CTX
        params.setdefault("think", False)
        # Priced at zero, which a local model is. Without a price LiteLLM never registers the model, the
        # pre-call check cannot resolve its max_input_tokens, swallows that, and keeps the row: measured
        # 2026-09-23, a 44,995-token call to `agent` (qwen3:8b, no price) went to Ollama and waited out its
        # 300 s timeout, while the priced qwen3:4b rows refused the same call in 0.0 s.
        params.setdefault("input_cost_per_token", 0)
        params.setdefault("output_cost_per_token", 0)
        info = item.get("model_info") or {}
        info["max_input_tokens"] = LOCAL_NUM_CTX - LOCAL_OUTPUT_RESERVE
        item["litellm_params"] = params
        item["model_info"] = info
        if repr((params, info)) != before:
            changed.append(str(item.get("model_name")))
    return changed
'''

PLAN_CALL_OLD = '''        print("   ollama: %d deployment(s) carry %s%s" % (ollama_rows, ollama_at,
              " (%d changed)" % ollama_moved if ollama_moved else ""))
'''
PLAN_CALL_NEW = PLAN_CALL_OLD + '''    local_changed = ollama_local_window(cfg)
    if local_changed:
        print("   ollama: %d deployment(s) set to ollama_chat/, num_ctx %d, max_input_tokens %d: %s"
              % (len(local_changed), LOCAL_NUM_CTX, LOCAL_NUM_CTX - LOCAL_OUTPUT_RESERVE,
                 ", ".join(local_changed)))
'''

# A model-plan patched by the first version of this script has the pass without the zero price.
PLAN_PRICE_OLD = '''        params.setdefault("think", False)
        info = item.get("model_info") or {}
'''
PLAN_PRICE_NEW = '''        params.setdefault("think", False)
        # Priced at zero, which a local model is. Without a price LiteLLM never registers the model, the
        # pre-call check cannot resolve its max_input_tokens, swallows that, and keeps the row: measured
        # 2026-09-23, a 44,995-token call to `agent` (qwen3:8b, no price) went to Ollama and waited out its
        # 300 s timeout, while the priced qwen3:4b rows refused the same call in 0.0 s.
        params.setdefault("input_cost_per_token", 0)
        params.setdefault("output_cost_per_token", 0)
        info = item.get("model_info") or {}
'''

# The priced rows were still not enough for a model with a single deployment (see local_window.py): the
# pass also makes sure the proxy loads the callback that lets the pre-call check read their window.
HOOK_FUNCTION_OLD = '''            changed.append(str(item.get("model_name")))
    return changed
'''
HOOK_FUNCTION_NEW = HOOK_FUNCTION_OLD + '''

LOCAL_WINDOW_MODULE = "/etc/litellm/local_window.py"
LOCAL_WINDOW_CALLBACK = "local_window.handler"


def local_window_hooked(cfg):
    """List `local_window.handler` in litellm_settings.callbacks when the module is installed and any
    `ollama_chat/` row exists. Returns True when it had to be added.

    LiteLLM registers a model's window under `ollama_chat/<model>` only when two deployments share the
    model; for a single one (`agent`, `code-local`) the pre-call check fails its lookup, swallows it and
    sends a 45k-token prompt to Ollama - measured 2026-09-23, 300 s timeouts on `agent`, twice.
    """
    if not os.path.exists(LOCAL_WINDOW_MODULE):
        return False
    if not any(str((item.get("litellm_params") or {}).get("model") or "").startswith("ollama_chat/")
               for item in cfg.get("model_list") or []):
        return False
    settings = cfg.setdefault("litellm_settings", {}) or {}
    cfg["litellm_settings"] = settings
    callbacks = settings.get("callbacks") or []
    if isinstance(callbacks, str):
        callbacks = [callbacks]
    if LOCAL_WINDOW_CALLBACK in callbacks:
        return False
    settings["callbacks"] = list(callbacks) + [LOCAL_WINDOW_CALLBACK]
    return True
'''
HOOK_CALL_OLD = '''                 ", ".join(local_changed)))
'''
HOOK_CALL_NEW = HOOK_CALL_OLD + '''    if local_window_hooked(cfg):
        print("   ollama: %s added to litellm_settings.callbacks, so the context check can read a "
              "single-deployment local model" % LOCAL_WINDOW_CALLBACK)
'''

# A context-window refusal does not take the ordinary `fallbacks`: LiteLLM 1.99 sends a
# ContextWindowExceededError only to `context_window_fallbacks`, which is `[]` here, so a 44,995-token call
# to `agent` (fallbacks: bulk) answered 400 in 0.0 s instead of reaching `bulk`. Mirrored for the local rows.
CWF_FUNCTION_OLD = '''    settings["callbacks"] = list(callbacks) + [LOCAL_WINDOW_CALLBACK]
    return True
'''
CWF_FUNCTION_NEW = CWF_FUNCTION_OLD + '''

def local_context_fallbacks(cfg):
    """Give each local model group that has ordinary fallbacks the same list under context_window_fallbacks.

    A ContextWindowExceededError - what the pre-call check raises once a local row declares its window -
    is routed only through `context_window_fallbacks`, never through `fallbacks`. Measured 2026-09-23: a
    44,995-token call to `agent` (fallbacks: bulk) answered 400 in 0.0 s instead of being served by
    `bulk`. Returns the groups whose entry was added or changed.
    """
    local = {str(item.get("model_name")) for item in cfg.get("model_list") or []
             if str((item.get("litellm_params") or {}).get("model") or "").startswith("ollama_chat/")}
    router = cfg.get("router_settings") or {}
    ordinary = {}
    for entry in router.get("fallbacks") or []:
        if isinstance(entry, dict):
            for name, chain in entry.items():
                if name in local and chain:
                    ordinary[name] = list(chain)
    if not ordinary:
        return []
    current = [e for e in (router.get("context_window_fallbacks") or []) if isinstance(e, dict)]
    changed = []
    for name, chain in sorted(ordinary.items()):
        have = [e for e in current if name in e]
        if have and have[0][name] == chain and len(have) == 1:
            continue
        current = [e for e in current if name not in e] + [{name: chain}]
        changed.append(name)
    if changed:
        router["context_window_fallbacks"] = current
        cfg["router_settings"] = router
    return changed
'''
CWF_CALL_OLD = '''              "single-deployment local model" % LOCAL_WINDOW_CALLBACK)
'''
CWF_CALL_NEW = CWF_CALL_OLD + '''    mirrored = local_context_fallbacks(cfg)
    if mirrored:
        print("   ollama: context_window_fallbacks mirror the ordinary chain for %s - an oversize prompt "
              "moves on instead of answering 400" % ", ".join(mirrored))
'''

BOOT_PRICE_OLD = '''        params["think"] = False
        return {"model_name": alias, "litellm_params": params, "model_info": {"max_input_tokens": 8192 - 2048}}
'''
BOOT_PRICE_NEW = '''        params["think"] = False
        params["input_cost_per_token"] = params["output_cost_per_token"] = 0   # or the context check cannot see it
        return {"model_name": alias, "litellm_params": params, "model_info": {"max_input_tokens": 8192 - 2048}}
'''

BOOT_ENTRY_OLD = '''    base = API_BASE.get(row["basket"])
    if base:
        params["api_base"] = base
    return {"model_name": alias, "litellm_params": params}
'''
BOOT_ENTRY_NEW = '''    base = API_BASE.get(row["basket"])
    if base:
        params["api_base"] = base
    if row["basket"] == "ollama":
        # The same window model-plan's `ollama_local_window` gives every local row (rig-local-window-2026-09-23):
        # one num_ctx per model, or two rows naming it evict each other from Ollama.
        params["num_ctx"] = 8192
        params["think"] = False
        params["input_cost_per_token"] = params["output_cost_per_token"] = 0   # or the context check cannot see it
        return {"model_name": alias, "litellm_params": params, "model_info": {"max_input_tokens": 8192 - 2048}}
    return {"model_name": alias, "litellm_params": params}
'''

# name -> (required, [(old, new, expected count[, text that means this edit already landed]), ...],
#          marker that means "the file is fully patched"). The per-edit text lets a file patched by the first
#          version of this script (no zero price) take only the edit it is missing.
SITES = {
    "model-plan": (True, [
        ('''    "ollama": "ollama/",
    "openrouter": "openrouter/",''',
         '''    # `ollama_chat/`, not `ollama/`: the generate API has no native tool calls (rig-local-window-2026-09-23).
    "ollama": "ollama_chat/",
    "openrouter": "openrouter/",''', 1),
        ('''            changed += 1
    return base, rows, changed
''', '''            changed += 1
    return base, rows, changed
''' + WINDOW_FUNCTION, 1, "def ollama_local_window("),
        (PLAN_CALL_OLD, PLAN_CALL_NEW, 1, "local_changed = ollama_local_window(cfg)"),
        (PLAN_PRICE_OLD, PLAN_PRICE_NEW, 1),
        (HOOK_FUNCTION_OLD, HOOK_FUNCTION_NEW, 1, "def local_window_hooked("),
        (HOOK_CALL_OLD, HOOK_CALL_NEW, 1, "if local_window_hooked(cfg):"),
        (CWF_FUNCTION_OLD, CWF_FUNCTION_NEW, 1, "def local_context_fallbacks("),
        (CWF_CALL_OLD, CWF_CALL_NEW, 1, "mirrored = local_context_fallbacks(cfg)"),
    ], "mirrored = local_context_fallbacks(cfg)"),
    "model-bootstrap": (False, [
        ('''"groq": "groq/", "ollama": "ollama/", "cerebras": "cerebras/",''',
         '''"groq": "groq/", "ollama": "ollama_chat/", "cerebras": "cerebras/",''', 1),
        (BOOT_ENTRY_OLD, BOOT_ENTRY_NEW, 1, 'params["num_ctx"] = 8192'),
        (BOOT_PRICE_OLD, BOOT_PRICE_NEW, 1),
    ], 'params["input_cost_per_token"] = params["output_cost_per_token"] = 0'),
    "model-guard": (True, [
        ('''    for prefix in ("openrouter/", "nvidia_nim/", "gemini/", "mistral/", "ollama/", "groq/", "openai/"):''',
         '''    for prefix in ("openrouter/", "nvidia_nim/", "gemini/", "mistral/", "ollama_chat/", "ollama/", "groq/",
                   "openai/"):''', 1),
    ], '"ollama_chat/", "ollama/", "groq/",'),
    "model-refusals": (True, [
        ('''ROUTER_PREFIXES = ("openrouter/", "nvidia_nim/", "gemini/", "mistral/", "ollama/", "groq/", "openai/")''',
         '''ROUTER_PREFIXES = ("openrouter/", "nvidia_nim/", "gemini/", "mistral/", "ollama_chat/", "ollama/", "groq/",
                   "openai/")''', 1),
    ], '"ollama_chat/", "ollama/", "groq/",'),
}


def md5(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def patch(folder, name):
    required, edits, marker = SITES[name]
    path = os.path.join(folder, name)
    if not os.path.isfile(path):
        if required:
            print("  %-16s MISSING - refusing to guess" % name)
            return False
        print("  %-16s not installed here - skipped" % name)
        return True

    source = io.open(path, encoding="utf-8", newline="").read()
    if marker in source:
        print("  %-16s already patched (%s)" % (name, md5(source)))
        return True

    out = source
    for edit in edits:
        old, new, expected = edit[:3]
        if (edit[3] if len(edit) > 3 else new) in out:
            continue                                               # this edit landed in an earlier run
        found = out.count(old)
        if found != expected:
            print("  %-16s FAILED: anchor found %d time(s), expected %d - refusing to guess:\n    %s"
                  % (name, found, expected, old.splitlines()[0].strip()))
            return False
        out = out.replace(old, new)
    ast.parse(out)                                                 # never install what will not parse

    mode = os.stat(path).st_mode & 0o7777
    backup = "%s.bak-%s" % (path, SLUG)
    if not os.path.exists(backup):
        shutil.copy2(path, backup)
    temporary = path + ".tmp-" + SLUG
    with io.open(temporary, "w", encoding="utf-8", newline="") as handle:
        handle.write(out)
    os.chmod(temporary, mode)
    os.replace(temporary, path)

    live = io.open(path, encoding="utf-8", newline="").read()
    ast.parse(live)
    assert marker in live, "the change is not live in %s" % path
    assert (os.stat(path).st_mode & 0o7777) == mode, "mode of %s changed" % path
    for edit in edits:
        assert edit[1] in live, "an edit is missing from %s: %s" % (path, edit[1].strip().splitlines()[0])
    print("  %-16s %s -> %s (backup %s)" % (name, md5(source), md5(live), os.path.basename(backup)))
    return True


def self_test(folder):
    """The pass itself, on the six rows measured live: one window, chat API, honest limit."""
    path = os.path.join(folder, "model-plan")
    source = io.open(path, encoding="utf-8").read()
    start = source.index("# rig-local-window-2026-09-23: one context window")
    end = source.index("    return changed\n", start) + len("    return changed\n")
    scope = {}
    exec(compile(source[start:end], path, "exec"), scope)
    rows = [
        {"model_name": "fast-local", "litellm_params": {"model": "ollama_chat/qwen3:4b", "num_ctx": 32768,
                                                        "think": False}},
        {"model_name": "agent", "litellm_params": {"model": "ollama_chat/qwen3:8b", "num_ctx": 40960}},
        {"model_name": "bulk-fb4", "litellm_params": {"model": "ollama/qwen3:4b"},
         "model_info": {"max_input_tokens": 262144}},
        {"model_name": "code", "litellm_params": {"model": "nvidia_nim/x"}, "model_info": {"max_input_tokens": 1}},
    ]
    cfg = {"model_list": rows}
    changed = scope["ollama_local_window"](cfg)
    assert changed == ["fast-local", "agent", "bulk-fb4"], changed
    for row in rows[:3]:
        assert row["litellm_params"]["model"].startswith("ollama_chat/"), row
        assert row["litellm_params"]["num_ctx"] == 8192, row
        assert row["litellm_params"]["think"] is False, row
        assert row["model_info"]["max_input_tokens"] == 6144, row
        assert row["litellm_params"]["input_cost_per_token"] == 0, row
    assert rows[3] == {"model_name": "code", "litellm_params": {"model": "nvidia_nim/x"},
                       "model_info": {"max_input_tokens": 1}}, rows[3]
    assert scope["ollama_local_window"](cfg) == [], "not idempotent"
    print("  self-test: 3 local rows normalised, the hosted one untouched, a second pass changes nothing")


def install_module(etc):
    """Put local_window.py (shipped next to this script) into `etc`, where PYTHONPATH finds it."""
    source = os.path.join(os.path.dirname(os.path.abspath(__file__)), "local_window.py")
    if not os.path.isfile(source):
        print("  %-16s not shipped next to this script - skipped" % "local_window.py")
        return True
    text = io.open(source, encoding="utf-8", newline="").read()
    ast.parse(text)
    target = os.path.join(etc, "local_window.py")
    if os.path.isfile(target) and io.open(target, encoding="utf-8", newline="").read() == text:
        print("  %-16s already installed (%s)" % ("local_window.py", md5(text)))
        return True
    if os.path.isfile(target):
        backup = "%s.bak-%s" % (target, SLUG)
        if not os.path.exists(backup):
            shutil.copy2(target, backup)
    temporary = target + ".tmp-" + SLUG
    with io.open(temporary, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    os.chmod(temporary, 0o644)
    os.replace(temporary, target)
    assert io.open(target, encoding="utf-8", newline="").read() == text
    print("  %-16s installed in %s (%s)" % ("local_window.py", etc, md5(text)))
    return True


def main():
    folder = sys.argv[1] if len(sys.argv) > 1 else "/usr/local/bin"
    etc = sys.argv[2] if len(sys.argv) > 2 else "/etc/litellm"
    print("one window for the local model (%s, %s):" % (folder, etc))
    ok = all([patch(folder, name) for name in sorted(SITES)]) and install_module(etc)
    if not ok:
        return 1
    self_test(folder)
    return 0


if __name__ == "__main__":
    sys.exit(main())
