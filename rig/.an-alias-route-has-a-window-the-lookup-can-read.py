#!/usr/bin/env python3
"""Register `model_info` for an alias route LiteLLM's own price map cannot find, through the same
mechanism `local_window.py` already uses for a single-deployment local model (rig-model-2026-09-24-
openrouter-free-suffixed-deployments-hang-the-router-on-a-mapping-error.md - scope corrected: the "This
model isn't mapped yet. model=openrouter/free" error comes from the `openrouter/openrouter/free`
deployment alone, not from every `:free`-suffixed id, most of which map to a real price-map key already).

Measured on the live gateway (LXC 104, litellm 1.99.0), 2026-09-24: 624 "This model isn't mapped yet.
model=openrouter/free" tracebacks in 24 h, every one from `_pre_call_checks` -> `get_router_model_info`,
for the one deployment `openrouter/openrouter/free` (OpenRouter's free auto-router, head of `plan` and
`reasoning`). Restated from `router.py`/`utils.py` (1.99.0) and reproduced against a throwaway `Router`
built from the live model_list (see the synthetic proof below): `get_llm_provider("openrouter/openrouter/
free")` strips the recognised `openrouter/` prefix once and returns the bare id `openrouter/free`; because
that bare id already starts with the provider name, `get_router_model_info` does not re-add the prefix and
asks `litellm.get_model_info` for exactly `openrouter/free` - which is not in the price map (the built-in
entry is `openrouter/openrouter/free`, and the row's own registration at startup writes the different key
`openrouter/openrouter/openrouter/free`). The lookup raises before the row's own `model_info`
(`max_input_tokens: 200000`) is merged, so the context-window pre-call check was skipped on every call to
the lane head, and the caller sees a swallowed exception plus a long hang instead of a fast, correct
answer or refusal - the same failure mode `local_window.py` already fixes for a single-deployment Ollama
model, one level up: a lookup key the router computes but the map does not carry.

What this installs:

  1. `local_window.py` gets a second pass, `_aliases()`, run beside the existing Ollama one: for every
     non-Ollama deployment, it computes the exact lookup key `get_router_model_info` will ask for
     (`lookup_key()`, a restatement of the same prefix logic), and where that lookup currently fails,
     registers it with the row's own declared `max_input_tokens` (or the built-in entry's, whichever
     is known) and the built-in entry's non-price fields (mode, tool support) for the full model string,
     when one exists. A price is copied only when the route's own id says it is OpenRouter's zero-cost
     tier (`.../free` or `...:free`) *and* the built-in entry already prices it at zero; every other alias
     gets no price field at all - `openrouter/openrouter/auto` is priced at 0 in the built-in map and
     routes to paid models, so an unpriced alias must not read as free by default
     ([[llm-price-sources]]). This makes the lookup succeed for whatever alias routes exist now or are
     added later; it does not hand out a limit or a price this file did not already know.
  2. `model-plan` lists `local_window.handler` in `litellm_settings.callbacks` whenever the module is
     installed, dropping the previous condition that no deployment needs it unless an `ollama_chat/` row
     also exists - the alias-route pass runs for every router regardless of whether any local model is
     configured, so gating the callback on Ollama's presence alone left an alias-only gateway unpatched.

Proven synthetically against the real installed `litellm` (not a mock), on a throwaway `Router` built with
exactly the live deployment (`openrouter/openrouter/free`, `model_info.max_input_tokens: 200000`,
`api_key` a placeholder): before the patch, `router.get_router_model_info` raises the exact "isn't mapped
yet. model=openrouter/free" exception; after `local_window.ensure(router)`, `litellm.get_model_info(model=
"openrouter/free")` and `router.get_router_model_info` both succeed and return `max_input_tokens=200000,
input_cost_per_token=0, output_cost_per_token=0`. A second check, on `openrouter/openrouter/auto` (paid,
priced 0 in the built-in map), confirms no cost fields are copied - the registered entry carries
`max_input_tokens` and the non-price fields only. Not yet proven: the 624/24h error count actually
reaching ~0 and call latency not regressing, which needs a day of real traffic against the live gateway -
see the task file for what remains open.

Usage: .an-alias-route-has-a-window-the-lookup-can-read.py [LOCAL_WINDOW] [MODEL_PLAN]
  (defaults /etc/litellm/local_window.py, /usr/local/bin/model-plan)
Idempotent: exits 0 with "already installed" when both files carry the marker; exits 1 on any anchor miss
or partial install, writing nothing.
"""
import ast
import os
import shutil
import sys
import tempfile

SLUG = "an-alias-route-has-a-window-the-lookup-can-read"
MARK = "an-alias-route-has-a-window-the-lookup-can-read"
LW_PATH = sys.argv[1] if len(sys.argv) > 1 else "/etc/litellm/local_window.py"
MP_PATH = sys.argv[2] if len(sys.argv) > 2 else "/usr/local/bin/model-plan"

# ---------------------------------------------------------------------------------------------------
# local_window.py: 1. the docstring gains the alias-route explanation
LW_DOC_ANCHOR = '''What this does: before each request, every `ollama_chat/` deployment the running router holds is
given a `litellm.model_cost` entry under its full key with the smallest `max_input_tokens` its rows
declare (and a zero price - it is local). It does nothing when the entries are already there, which is
every call after the first; it never touches a hosted model. The row's own `model_info` still wins in
`get_router_model_info`, so this only makes the lookup succeed - it does not choose the limit.
"""
import sys
'''
LW_DOC = '''What this does: before each request, every `ollama_chat/` deployment the running router holds is
given a `litellm.model_cost` entry under its full key with the smallest `max_input_tokens` its rows
declare (and a zero price - it is local). It does nothing when the entries are already there, which is
every call after the first; this first pass never touches a hosted model. The row's own `model_info` still wins in
`get_router_model_info`, so this only makes the lookup succeed - it does not choose the limit.

Alias routes (rig/.an-alias-route-has-a-window-the-lookup-can-read.py). Measured 2026-09-24 on the same
gateway: 624 "This model isn't mapped yet. model=openrouter/free" tracebacks in 24 h, every one from
`_pre_call_checks` -> `get_router_model_info`, for the one deployment `openrouter/openrouter/free`
(OpenRouter's free auto-router, then head of `plan`). `get_llm_provider` strips the prefix to
`openrouter/free`; because that already starts with `openrouter/`, the router looks up exactly
`openrouter/free`, which no price map carries - the built-in entry is `openrouter/openrouter/free`, and
the router's own registration writes `openrouter/openrouter/openrouter/free`. The row's `model_info`
(`max_input_tokens: 200000`) cannot help: the lookup raises before the row is merged, so the context check
was skipped on every call to the lane head. Tried on a throwaway `Router` with the live model_list: the
row's `model_info` alone, with a zero price, and with `base_model` all still fail; a `model_cost` entry
under the looked-up key is the one thing that makes it succeed.

So, second pass, for every other deployment: compute the key `get_router_model_info` will ask for, and when
that lookup fails, register it with the row's declared `max_input_tokens` (the smallest over its rows) and
the non-price fields of the built-in entry for the full model string when there is one (mode, tool
support). A price is copied only for a route that is free by its name (`.../free`, `...:free`) and whose
built-in entry says zero; any other alias gets no price at all, because an unpriced model must not read as
free (`openrouter/openrouter/auto` is listed at 0 in the built-in map and routes to paid models).
"""
import sys
'''

# 2. the alias-lookup helpers, right after _windows() and before the old _seen dict
LW_HELPERS_ANCHOR = '''        if model.startswith(PREFIX) and isinstance(limit, int) and limit > 0:
            out[model] = min(limit, out.get(model, limit))
    return out


_seen = {"router": None, "keys": ()}


def ensure(router=None):
    """Write the missing full keys. Returns how many were written."""
    router = router or _router()
    if router is None:
        return 0
    if _seen["router"] is not router:
        _seen["router"], _seen["keys"] = router, tuple(sorted(_windows(router).items()))
    missing = [(k, v) for k, v in _seen["keys"] if (litellm.model_cost.get(k) or {}).get("max_input_tokens") != v]
    if not missing:
        return 0
    for key, limit in missing:
        entry = litellm.model_cost.setdefault(key, {})
        entry.update({"max_input_tokens": limit, "litellm_provider": "ollama_chat", "mode": "chat"})
        entry.setdefault("input_cost_per_token", 0)
        entry.setdefault("output_cost_per_token", 0)
    try:
'''
LW_HELPERS = '''        if model.startswith(PREFIX) and isinstance(limit, int) and limit > 0:
            out[model] = min(limit, out.get(model, limit))
    return out


# an-alias-route-has-a-window-the-lookup-can-read >>
PRICE_WORDS = ("cost", "price")


def _free_by_name(model):
    """A route whose own id says it is OpenRouter's zero-cost tier: `.../free` or `...:free`."""
    return model.endswith("/free") or model.endswith(":free")


def lookup_key(item):
    """(key, provider) that `Router.get_router_model_info` hands to `litellm.get_model_info` for this
    deployment, or (None, None) where it does something else (azure, wildcards) or cannot be read.
    Restated from router.py (1.99.0): get_llm_provider strips the prefix, and the provider is put back
    only when the stripped id does not already start with it."""
    try:
        from litellm.types.router import LiteLLM_Params
        params = item.get("litellm_params") or {}
        if not isinstance(params, LiteLLM_Params):
            params = LiteLLM_Params(**params)
        bare, provider, _key, _base = litellm.get_llm_provider(model=params.model, litellm_params=params)
    except Exception:                                             # noqa: BLE001 - unreadable, leave it
        return None, None
    if not bare or not provider or provider == "azure" or "*" in bare:
        return None, None
    return (bare if bare.startswith(provider + "/") else "%s/%s" % (provider, bare)), provider


def _aliases(router):
    """{lookup key: entry to register} for every non-Ollama deployment whose pre-call lookup fails now."""
    windows, sources = {}, {}
    for item in getattr(router, "model_list", None) or []:
        try:
            params = item.get("litellm_params") or {}
            model = str(params.get("model") or "")
            limit = (item.get("model_info") or {}).get("max_input_tokens")
        except Exception:                                         # noqa: BLE001 - a typed entry, skip it
            continue
        if not model or model.startswith(PREFIX):
            continue
        key, provider = lookup_key(item)
        if key is None:
            continue
        try:
            litellm.get_model_info(model=key)
            continue                                              # the lookup already succeeds
        except Exception:                                         # noqa: BLE001 - this is the case we fix
            pass
        base = litellm.model_cost.get(model) or {}
        if not (isinstance(limit, int) and limit > 0):
            limit = base.get("max_input_tokens")
        if not (isinstance(limit, int) and limit > 0):
            continue                                              # no window anywhere: nothing true to say
        windows[key] = min(limit, windows.get(key, limit))
        sources.setdefault(key, (model, provider, base))
    out = {}
    for key, limit in windows.items():
        model, provider, base = sources[key]
        entry = {k: v for k, v in base.items() if not any(word in k for word in PRICE_WORDS)}
        entry.update({"max_input_tokens": limit, "litellm_provider": provider,
                      "mode": base.get("mode") or "chat"})
        if (_free_by_name(model) and base.get("input_cost_per_token") == 0
                and base.get("output_cost_per_token") == 0):
            entry.update({"input_cost_per_token": 0, "output_cost_per_token": 0})
        out[key] = entry
    return out
# << an-alias-route-has-a-window-the-lookup-can-read


_seen = {"router": None, "keys": (), "aliases": {}}   # an-alias-route-has-a-window-the-lookup-can-read: +aliases


def ensure(router=None):
    """Write the missing full keys. Returns how many were written."""
    router = router or _router()
    if router is None:
        return 0
    if _seen["router"] is not router:
        _seen["router"], _seen["keys"] = router, tuple(sorted(_windows(router).items()))
        _seen["aliases"] = _aliases(router)   # an-alias-route-has-a-window-the-lookup-can-read
    missing = [(k, v) for k, v in _seen["keys"] if (litellm.model_cost.get(k) or {}).get("max_input_tokens") != v]
    # an-alias-route-has-a-window-the-lookup-can-read >>
    stale = [(k, e) for k, e in sorted(_seen["aliases"].items())
             if (litellm.model_cost.get(k) or {}).get("max_input_tokens") != e["max_input_tokens"]]
    if not missing and not stale:
        return 0
    # << an-alias-route-has-a-window-the-lookup-can-read
    for key, limit in missing:
        entry = litellm.model_cost.setdefault(key, {})
        entry.update({"max_input_tokens": limit, "litellm_provider": "ollama_chat", "mode": "chat"})
        entry.setdefault("input_cost_per_token", 0)
        entry.setdefault("output_cost_per_token", 0)
    # an-alias-route-has-a-window-the-lookup-can-read >>
    for key, wanted in stale:
        litellm.model_cost.setdefault(key, {}).update(wanted)
    missing = missing + [(k, e["max_input_tokens"]) for k, e in stale]
    # << an-alias-route-has-a-window-the-lookup-can-read
    try:
'''

LW_EDITS = [("docstring", LW_DOC_ANCHOR, LW_DOC), ("helpers+ensure", LW_HELPERS_ANCHOR, LW_HELPERS)]

# ---------------------------------------------------------------------------------------------------
# model-plan: local_window_hooked no longer requires an ollama_chat/ row to exist
MP_ANCHOR = '''def local_window_hooked(cfg):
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
'''
MP_NEW = '''def local_window_hooked(cfg):
    """List `local_window.handler` in litellm_settings.callbacks when the module is installed. Returns
    True when it had to be added.

    LiteLLM registers a model's window under `ollama_chat/<model>` only when two deployments share the
    model; for a single one (`agent`, `code-local`) the pre-call check fails its lookup, swallows it and
    sends a 45k-token prompt to Ollama - measured 2026-09-23, 300 s timeouts on `agent`, twice.
    """
    if not os.path.exists(LOCAL_WINDOW_MODULE):
        return False
    # an-alias-route-has-a-window-the-lookup-can-read: listed whenever installed, with or without a local
    # row - the module also registers the key an alias route (`openrouter/openrouter/free`, 624 "isn't
    # mapped yet" tracebacks in 24 h as the head of `plan`) is looked up under.
    settings = cfg.setdefault("litellm_settings", {}) or {}
'''
MP_EDITS = [("gate", MP_ANCHOR, MP_NEW)]


def install(path, edits, marker_count, post_asserts):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if text.count(MARK) >= marker_count:
        print("already installed in %s" % path)
        return True
    if MARK in text:
        print("a partial install of %s is in %s - restore %s.bak-%s first" % (SLUG, path, path, SLUG))
        return False
    for label, anchor, new in edits:
        if text.count(anchor) != 1:
            print("anchor miss (%s:%s): %d copies" % (path, label, text.count(anchor)))
            return False
        text = text.replace(anchor, new, 1)
    ast.parse(text)
    backup = path + ".bak-" + SLUG
    if not os.path.exists(backup):
        shutil.copy2(path, backup)
    mode = os.stat(path).st_mode & 0o7777
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)), prefix=".patch.")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    with open(path, encoding="utf-8") as fh:
        check = fh.read()
    ast.parse(check)
    assert check.count(MARK) >= marker_count, "post-install: marker count %d in %s" % (check.count(MARK), path)
    for note, needle in post_asserts:
        assert needle in check, "post-install (%s): %s" % (path, note)
    assert (os.stat(path).st_mode & 0o7777) == mode, "post-install: mode changed on %s" % path
    print("installed in %s (backup %s)" % (path, backup))
    return True


def main():
    ok_lw = install(LW_PATH, LW_EDITS, 8,
                     [("lookup_key", "def lookup_key(item):"),
                      ("aliases", "def _aliases(router):"),
                      ("free-by-name guard", "def _free_by_name(model):"),
                      ("no-price-by-default", "if (_free_by_name(model) and base.get(\"input_cost_per_token\") == 0")])
    ok_mp = install(MP_PATH, MP_EDITS, 1, [("gate removed", "def local_window_hooked(cfg):")])
    return 0 if (ok_lw and ok_mp) else 1


if __name__ == "__main__":
    sys.exit(main())
