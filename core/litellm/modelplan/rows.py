"""`modelplan.rows` - what a written deployment must carry: the serving headers of its endpoint, the callbacks of the gateway (`ensure_callback`: one body for
every callback the planner lists), the refusal of a deployment with no key, and the context fallbacks of a capped local deployment. Level 2: it may
import `settings`, `state` and `stores`, and no module of its own level.

`callback_rows` and `hook_callbacks` are not here: the table names the last-chance and lead gates, which exist only when those modules load (`marked`, level 7).
They move to `write`, the phase that lists them.
"""

import copy
import json
import os

import provider_map
from gateway_store import prune_chain_links

from modelplan import settings as _settings
from modelplan import state as _state
from modelplan import stores as _stores


def deployments_missing_serving_headers(cfg, speak=print):
    """Give every deployment the headers its endpoint requires, whatever route it took into `cfg`.

    The companion of `deployments_without_a_key`, and there for the same reason: a chain the planner
    built, an entry kept from the live config and a head pinned in `providers.yaml` all arrive here, and
    only a pass over the finished `model_list` sees all three. `as_entry` can only serve the first, which
    is how one deployment on a shared endpoint went three days answering nothing but 400.

    A header already carrying a non-empty value is left alone: this fills gaps, it does not overrule.
    """
    fixed = []
    for entry in cfg.get("model_list") or []:
        params = entry.get("litellm_params") or {}
        wanted = provider_map.serving_headers(params.get("api_base"))
        if not wanted:
            continue
        carried = params.get("extra_headers")
        carried = dict(carried) if isinstance(carried, dict) else {}
        missing = sorted(name for name in wanted if not str(carried.get(name) or "").strip())
        if not missing:
            continue
        carried.update(wanted)
        params["extra_headers"] = carried
        entry["litellm_params"] = params
        fixed.append("%s (%s)" % (str(entry.get("model_name")), ", ".join(missing)))
    if fixed:
        speak("   %d deployment(s) given the header their endpoint requires: %s"
              % (len(fixed), ", ".join(sorted(fixed)[:6]) + (" ..." if len(fixed) > 6 else "")))
    return fixed


def ensure_callback(cfg, module_file, handler, replace=None, first=False):
    """List `handler` in `litellm_settings.callbacks` when its module is installed (`module_file` exists). True when the list changed.

    `replace`: a handler it takes the place of - never both, two mechanisms doing one job (`lane_wait` for `rpm_gate`). `first`: a gate
    that has to refuse a request before anything else looks at it goes at the head of the list, any other at the end. The seven callbacks
    this planner lists were seven copies of this body; the table is `callback_rows`."""
    if not os.path.exists(module_file):
        return False
    settings = cfg.setdefault("litellm_settings", {}) or {}
    cfg["litellm_settings"] = settings
    callbacks = settings.get("callbacks") or []
    if isinstance(callbacks, str):
        callbacks = [callbacks]
    callbacks = list(callbacks)
    if replace is not None and replace in callbacks:
        at = callbacks.index(replace)
        callbacks.pop(at)
        if handler not in callbacks:
            callbacks.insert(at, handler)
    elif handler in callbacks:
        return False
    else:
        callbacks.insert(0, handler) if first else callbacks.append(handler)
    settings["callbacks"] = callbacks
    return True


# `general_settings` the proxy process needs whatever the plan, each with why. A key the operator wrote stays as written.
#
# scheduled_job_stagger: LiteLLM shifts each scheduled job by a hash-derived offset (`_OffsetTrigger`), adding it to a zone-aware
# fire time in wall-clock arithmetic. In the repeated hour at the end of summer time that addition lands an hour early, every next
# fire time is again in the past, and the scheduler's catch-up loop (`Job._get_run_times`) never ends: it holds the event loop and
# grows a list until the kernel kills the proxy. Measured 2026-10-25 on the reference gateway: the running proxy went from about
# 1 GB to its 4.5 GB limit within two minutes of 01:00 UTC, the start of the repeated hour, and every restart in that hour did the
# same (3 OOM kills, readiness unanswered for minutes) until the hour ended. A stagger spreads replicas apart; one process gains
# nothing from it.
#
# maximum_spend_logs_retention_period: the proxy deletes spend-log rows older than this (every maximum_spend_logs_retention_interval,
# default a day) in bounded batches. Without it LiteLLM_SpendLogs grows for ever: 913 MB and 156,721 rows in a day on the reference
# gateway after a month, and every window query over it costs CPU on a small host. The longest window anything in the core reads is
# seven days (`model-usage`, `model-reliability`, `lane_demand`, `cache_share`, `identity-shadow`, the lift window of `model-daily-cap`),
# so 30 days keeps four times that. The table keeps its disk after the first purge until an operator runs `VACUUM (ANALYZE) "LiteLLM_SpendLogs"`.
PROXY_GENERAL_SETTINGS = {"scheduled_job_stagger": {"enabled": False}, "maximum_spend_logs_retention_period": "30d"}


def proxy_general_settings(cfg):
    """Put the PROXY_GENERAL_SETTINGS keys `general_settings` does not have into it. Returns the sentences to say, one per key added."""
    settings = cfg.get("general_settings")
    if not isinstance(settings, dict):
        settings = cfg["general_settings"] = {}
    said = []
    for key, value in PROXY_GENERAL_SETTINGS.items():
        if key not in settings:
            settings[key] = copy.deepcopy(value)
            said.append("   general_settings.%s set to %s (why: PROXY_GENERAL_SETTINGS in modelplan/rows.py)" % (key, json.dumps(value)))
    return said


def local_context_fallbacks(cfg):
    """Give each local model group that has ordinary fallbacks the same list under context_window_fallbacks.

    A ContextWindowExceededError - what the pre-call check raises once a local row declares its window -
    is routed only through `context_window_fallbacks`, never through `fallbacks`. Measured 2026-09-23: a
    44,995-token call to `agent` (fallbacks: bulk) answered 400 in 0.0 s instead of being served by
    `bulk`. Returns the groups whose entry was added or changed.
    """
    local = {str(item.get("model_name")) for item in cfg.get("model_list") or []
             if provider_map.is_local((item.get("litellm_params") or {}).get("model"), (item.get("litellm_params") or {}).get("api_base"))}
    # provider-limits >>
    local |= set(_state.REQUEST_CAPPED)            # a capped cloud row refuses the same way a local one does
    # << provider-limits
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


def deployments_without_a_key(cfg, speak=print):
    """Drop every deployment whose key name is absent, and say which one and why. Returns their names.

    The last gate before the file is written, and the only one that sees every route into `cfg`: a chain
    the planner built, an entry kept from the live config, and a head pinned in `providers.yaml`.
    """
    known = _stores.env_names()
    if known is None:
        speak("   [!] %s could not be read - the missing-key check does not apply this pass" % _settings.ENV_FILE)
        return []
    keep, gone = [], []
    for entry in cfg.get("model_list") or []:
        name = _stores.missing_key_name(entry.get("litellm_params") or {})
        if name:
            gone.append((str(entry.get("model_name")), str((entry.get("litellm_params") or {}).get("model")), name))
        else:
            keep.append(entry)
    if not gone:
        return []
    cfg["model_list"] = keep
    for alias, model, name in gone:
        speak("   skipped %-16s %-46s - %s is not in %s" % (alias, model[:46], name, _settings.ENV_FILE))
    # A chain must not lead to a deployment that is gone. `model_group_alias` is left alone on purpose:
    # a name it maps onto a live group still resolves, which is what keeps an older caller working.
    prune_chain_links(cfg)
    return [alias for alias, _model, _name in gone]

__all__ = ['deployments_missing_serving_headers', 'deployments_without_a_key', 'ensure_callback', 'local_context_fallbacks']
