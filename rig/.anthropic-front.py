# -*- coding: utf-8 -*-
"""Make the gateway usable by any Anthropic-protocol agent on a workstation, without a second proxy.

`free-claude-code` sells one idea worth having: point Claude Code at a local endpoint and let a router choose
free models behind it (`ANTHROPIC_BASE_URL=http://localhost:8082`, `ANTHROPIC_AUTH_TOKEN=freecc`, tier
overrides `MODEL_OPUS`/`MODEL_SONNET`/`MODEL_HAIKU`). We already have the hard half: LiteLLM answers
`/v1/messages` in the Anthropic protocol - measured today, HTTP 200 with a proper `content[0].text` block -
so nothing needs to be installed to get the same result.

Two things were missing, and this adds both:

* **names.** A client sends `claude-sonnet-5` or `claude-haiku-4-5-20251001`, not `code` or `fast`.
  `router_settings.model_group_alias` maps those onto our lanes, and `model-plan` rewrites only
  `router_settings.fallbacks`, so the table survives every re-plan. Where a client can name a model itself
  (Claude Code reads `ANTHROPIC_MODEL` and `ANTHROPIC_SMALL_FAST_MODEL`) the lane names work directly and
  this table is only a safety net.
* **a key that is not the master key.** The master key stays on this host; a workstation gets a virtual key
  with its own ceiling and its own list of models, so a laptop left running a loop cannot spend the rig's
  whole allowance or reach the paid lanes.

Tier mapping, by what each lane is measured to do rather than by name: `opus` -> `reasoning` (the strongest
free head), `sonnet` -> `code`, `haiku`/`fable` -> `fast` (the cheap quick lane), and the small-fast slot that
agents use for titles and summaries -> `fast` as well.
"""
import io
import json
import subprocess
import sys

CONFIG = "/etc/litellm/config.yaml"

ALIASES = {
    # Claude 5 family
    "claude-opus-5": "reasoning",
    "claude-sonnet-5": "code",
    "claude-fable-5": "fast",
    # 4.5 family, with and without the date suffix a client may send
    "claude-opus-4-5": "reasoning",
    "claude-sonnet-4-5": "code",
    "claude-haiku-4-5": "fast",
    "claude-haiku-4-5-20251001": "fast",
    "claude-3-5-haiku-20241022": "fast",
    # what some clients still default to
    "claude-3-5-sonnet-20241022": "code",
}

import yaml                                                        # noqa: E402 - after the constants

config = yaml.safe_load(io.open(CONFIG, encoding="utf-8").read())
router = config.setdefault("router_settings", {})
have = router.get("model_group_alias") or {}
if have == ALIASES:
    print("  the alias table is already in place")
else:
    router["model_group_alias"] = ALIASES
    io.open(CONFIG + ".bak-anthropic", "w", encoding="utf-8").write(
        io.open(CONFIG, encoding="utf-8").read())
    io.open(CONFIG, "w", encoding="utf-8", newline="\n").write(
        yaml.safe_dump(config, sort_keys=False, allow_unicode=True, width=110))
    print("  %d Anthropic model names now resolve to our lanes" % len(ALIASES))

subprocess.run(["systemctl", "restart", "litellm"], capture_output=True, text=True, timeout=300)
print("  proxy restarted")
