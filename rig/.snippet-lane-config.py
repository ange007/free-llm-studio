#!/usr/bin/env python3
"""Write the `snippet` lane into the live config: a chain of small-limit providers, granite4:tiny-h last.

Measurement (rig-model-2026-09-23-small-jobs-go-to-small-providers): room requests are p10 27,327 /
p50 47,922 prompt tokens (4,937 calls from devtools, 3 days) and only 4% fit 6,144, so only nim and
openrouter-free carry a lane. mistral (2,000 a day, 15 calls used today), groq (1,000, 16), llm7
(1,200, 2) and google's 1,000-a-day flash-lite models go unused, and the local granite4:tiny-h has no
role that needs it. A bare `write_code` request is ~0.5-6k tokens, which every one of them accepts.

Why hand-written, not a `tiers:` entry: the planner's gates are built for tool-calling agent steps -
`midchain_unsafe: google` strips google from every fallback position, the agentic/30k evidence and the
tool verdict decide heads, and codestral (7/7 on our tasks, no published rating) fails any floor >= 40
as "unranked". A one-shot completion with no tools needs none of that. The order below is the measured
code pass rate through the gateway (measurements/snippet-lane-bench-2026-09-23.md), not a rating.

The rows carry `model_info.hand_lane: snippet`, which `model-plan`'s `share_account_rates` reads
(rig/.snippet-lane-model-plan.py) so the chain is not rationed to `rpm 1 / tpm 1000` per name. The
chain is outside `plan`, so `model-plan` keeps it; a deny scoped to agent tiers does not touch it.

2026-09-23 (evening), rig-canvas-2026-09-24-a-subtask-with-a-fresh-context-and-its-own-test-loop: the
lane also serves the `implementer` sub-agent, which is a multi-step tool-calling loop, not one bare
completion. Two things change for it. The order puts the routes that took the 9.5k request ahead of
Groq: Groq's measured per-model ceiling (TPM 8,000 / ITPM 7,000) allows about one 8k step a minute,
so it is right for a single shot and wrong for step 3 of a loop - it moves behind both llm7 routes.
And every hosted row gets `model_info.max_input_tokens` (CONTEXT_CAP): with the router's
`enable_pre_call_checks` on, a request above it is refused before it is sent, so a sub-agent whose
context outgrew what a small provider takes stops with a context-window error ("did not fit") instead
of silently landing on a bigger provider or being condensed. granite keeps its own 6,144.

Usage: .snippet-lane-config.py [--order a,b,c] [--config PATH]. Idempotent. Does NOT reload LiteLLM -
the caller runs `litellm-reload --why ...`, as for every other config edit on this rig.
"""
import argparse
import copy
import os
import re
import sys
import tempfile

import yaml

SLUG = "snippet-lane"
LANE = "snippet"
FREE = {"input_cost_per_token": 0, "output_cost_per_token": 0}

CANDIDATES = {
    "codestral": {"model": "mistral/codestral-2508", "api_key": "os.environ/MISTRAL_API_KEY", "timeout": 60},
    "devstral": {"model": "mistral/devstral-medium-latest", "api_key": "os.environ/MISTRAL_API_KEY",
                 "timeout": 90},
    "flash-lite-31": {"model": "gemini/gemini-3.1-flash-lite", "api_key": "os.environ/GEMINI_API_KEY",
                      "timeout": 60},
    "gemma26": {"model": "gemini/gemma-4-26b-a4b-it", "api_key": "os.environ/GEMINI_API_KEY", "timeout": 60},
    "gpt-oss-120b": {"model": "groq/openai/gpt-oss-120b", "api_key": "os.environ/GROQ_API_KEY", "timeout": 60},
    "qwen3.8-27b": {"model": "groq/qwen/qwen3.8-27b", "api_key": "os.environ/GROQ_API_KEY", "timeout": 60},
    "llm7-codestral": {"model": "openai/codestral-latest", "api_base": "https://api.llm7.io/v1",
                       "api_key": "os.environ/LLM7_API_KEY", "drop_params": True, "timeout": 60},
    "llm7-glm": {"model": "openai/GLM-5.3-Flash", "api_base": "https://api.llm7.io/v1",
                 "api_key": "os.environ/LLM7_API_KEY", "drop_params": True, "timeout": 120},
    # The same row code-local carries (d62a5bc): num_ctx 8192, max_input_tokens 6144 = 8192 - 2048.
    "granite": {"model": "ollama_chat/granite4:tiny-h", "api_base": "http://192.168.1.112:11434",
                "api_key": "", "timeout": 300, "num_retries": 0, "think": False, "num_ctx": 8192},
}
INFO = {"granite": {"max_input_tokens": 6144}}
# The sub-agent's hard context cap, enforced by the router's pre-call check on every hosted row. Its
# first request is ~7-8k (system prompt + terminal + file_editor + the brief); ten targeted steps fit
# well under this, and a run that does not is the case the cap exists to surface.
CONTEXT_CAP = 20000

# Measured order, 2026-09-23 (measurements/snippet-lane-bench-2026-09-23.md): pass rate on the five
# harness tasks x 2 through the gateway with write_code's own prompt, p50 latency, and whether the
# route takes a ~9.5k-token request.
#   codestral       10/10  0.9 s  takes 9.5k                 head
#   gpt-oss-120b    10/10  1.0 s  Groq TPM 8000: <= ~6k once a minute, then 429
#   llm7-codestral   8/10  1.3 s  takes 9.5k; renamed snake_to_camel -> snakeToCamel twice
#   qwen3.8-27b     10/10  0.3 s  Groq ITPM 7000; the same account as gpt-oss-120b, so not adjacent
#   llm7-glm         7/10 15.7 s  (max 109 s) takes 9.5k; slow, but better than the floor
#   granite          4/10  5.0 s  refused above max_input_tokens 6144 by the router, never truncated
# Left out, measured the same day: flash-lite-31 0/10 (Google 503 "high demand" on every call),
# devstral 0/10 (Mistral 429 on every call while codestral answered), gemma26 2/10 (503s, timeouts).
# granite is always last: it never rate-limits and it is the weakest.
# Reordered 2026-09-23 for the multi-step sub-agent (see the docstring): both llm7 routes before Groq.
# Tool-calling, same evening, two turns (file_editor create, then terminal) x 2 per link: llm7
# codestral-latest 2/2 and llm7 GLM-5.3-Flash 2/2; the mistral and groq rows answered "Invalid model
# name" from the running proxy (loaded before model-plan's 23:00 write) and were re-probed after the
# reload - measurements/subagent-lane-pilot-2026-09-23.md.
ORDER = ["codestral", "llm7-codestral", "llm7-glm", "gpt-oss-120b", "qwen3.8-27b", "granite"]

HEAD_WEIGHT, STANDBY_WEIGHT = 20, 1          # model-plan's own values for a lane head and its standby


def mine(name):
    return name == LANE or bool(re.match(r"^%s-fb\d+$" % LANE, name))


def row(alias, slug, weight=None):
    params = dict(CANDIDATES[slug])
    params.update(FREE)
    # The chain is the retry. A Groq TPM 429 was retried inside one link for 31-72 s before the
    # router moved on (measured with the ~9.5k probe); a snippet caller would rather have the next link.
    params["num_retries"] = 0
    if weight is not None:
        params["weight"] = weight
    info = {"hand_lane": LANE}
    if not params["model"].startswith("ollama"):
        info["max_input_tokens"] = CONTEXT_CAP
    info.update(INFO.get(slug, {}))
    return {"model_name": alias, "litellm_params": params, "model_info": info}


def build(cfg, order):
    if not order or order[-1] != "granite":
        sys.exit("the chain must end on granite (the local floor): %s" % order)
    unknown = [s for s in order if s not in CANDIDATES]
    if unknown:
        sys.exit("unknown candidate(s): %s" % ", ".join(unknown))
    new = copy.deepcopy(cfg)
    # What `model-plan` writes onto these rows after us - the per-minute figures `share_account_rates`
    # hands a lane - is kept, or this script and the planner would rewrite each other's keys forever.
    planned = {}
    for e in new.get("model_list") or []:
        if mine(str(e.get("model_name") or "")):
            params = e.get("litellm_params") or {}
            key = (e["model_name"], params.get("model"))
            planned.setdefault(key, {k: params[k] for k in ("rpm", "tpm") if k in params})
    rows = [e for e in new.get("model_list") or [] if not mine(str(e.get("model_name") or ""))]
    links = ["%s-fb%d" % (LANE, n) for n in range(1, len(order))]
    ours = [row(LANE, order[0], HEAD_WEIGHT)]
    if len(order) > 1:
        # A group of one is emptied by a single cooldown, and an empty group is not a hop
        # (model-plan `add_standbys`): the head keeps its first link inside the group as a standby.
        ours.append(row(LANE, order[1], STANDBY_WEIGHT))
    for alias, slug in zip(links, order[1:]):
        ours.append(row(alias, slug))
    for e in ours:
        e["litellm_params"].update(planned.get((e["model_name"], e["litellm_params"]["model"]), {}))
    new["model_list"] = rows + ours
    settings = new.setdefault("router_settings", {})
    fallbacks = [f for f in settings.get("fallbacks") or []
                 if not (isinstance(f, dict) and any(mine(str(k)) for k in f))]
    heads = [LANE] + links
    for index, head in enumerate(heads[:-1]):
        fallbacks.append({head: heads[index + 1:]})
    settings["fallbacks"] = fallbacks
    return new


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--order", default=",".join(ORDER))
    ap.add_argument("--config", default="/etc/litellm/config.yaml")
    args = ap.parse_args()
    order = [s.strip() for s in args.order.split(",") if s.strip()]
    with open(args.config, encoding="utf-8") as fh:
        text = fh.read()
    cfg = yaml.safe_load(text)
    if not isinstance(cfg, dict) or not cfg.get("model_list"):
        sys.exit("anchor miss: %s has no model_list" % args.config)
    new = build(cfg, order)
    if new == cfg:
        print("already installed: %s -> %s" % (LANE, " -> ".join(order)))
        return 0
    backup = args.config + ".bak-" + SLUG
    if not os.path.exists(backup):
        with open(backup, "w", encoding="utf-8") as fh:
            fh.write(text)
    out = yaml.safe_dump(new, allow_unicode=True, sort_keys=False)
    yaml.safe_load(out)                     # refuse to write what the proxy cannot parse
    mode = os.stat(args.config).st_mode & 0o7777
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(args.config), prefix=".config.yaml.")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(out)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, args.config)
    with open(args.config, encoding="utf-8") as fh:
        check = yaml.safe_load(fh.read())
    got = [(e["model_name"], e["litellm_params"]["model"]) for e in check["model_list"]
           if mine(str(e.get("model_name") or ""))]
    want = [(LANE, CANDIDATES[order[0]]["model"])]
    if len(order) > 1:
        want.append((LANE, CANDIDATES[order[1]]["model"]))
    want += [("%s-fb%d" % (LANE, n), CANDIDATES[s]["model"]) for n, s in enumerate(order[1:], 1)]
    assert got == want, "post-install: rows %s != %s" % (got, want)
    assert all((e.get("model_info") or {}).get("hand_lane") == LANE for e in check["model_list"]
               if mine(str(e.get("model_name") or ""))), "post-install: a row lost hand_lane"
    chain = [f for f in check["router_settings"]["fallbacks"] if isinstance(f, dict) and LANE in f]
    assert len(chain) == 1 and chain[0][LANE] == ["%s-fb%d" % (LANE, n) for n in range(1, len(order))], \
        "post-install: fallback row %s" % chain
    assert (os.stat(args.config).st_mode & 0o7777) == mode, "post-install: mode changed"
    others = [e for e in cfg["model_list"] if not mine(str(e.get("model_name") or ""))]
    kept = [e for e in check["model_list"] if not mine(str(e.get("model_name") or ""))]
    assert others == kept, "post-install: a row outside the lane changed"
    print("installed %s -> %s (backup %s)" % (LANE, " -> ".join(order), backup))
    return 0


if __name__ == "__main__":
    sys.exit(main())
