"""Repoint the four dead subscription deployments at the subscription.

`reasoning-paid`, `reasoning-paid-cheap`, `reasoning-paid-value` and `review-paid` carry the `openai/` prefix
the subscription needs, but lost the address and the key that go with it: they were being sent to
api.openai.com with an OpenRouter key, and answered 401. `plan-paid` — the top rung of the escalation ladder,
where stuck steps go — timed out because of it.

All four models exist on the subscription (checked against its own model list), so this is a stale config, not
a missing model. The fields written here are exactly what `model-plan` writes for the `opencode-go` provider:
the address, the key, the session header, and `drop_params` because the subscription fronts several upstreams
and some of them refuse parameters the others accept.
"""
import io
import json
import shutil
import subprocess
import sys
import time

CONFIG = "/etc/litellm/config.yaml"
BASE = "https://opencode.ai/zen/go/v1"
KEY = "os.environ/OPENCODE_API_KEY"
BROKEN = ("reasoning-paid", "reasoning-paid-cheap", "reasoning-paid-value", "review-paid")

try:
    session = io.open("/etc/litellm/opencode-session", encoding="utf-8").read().strip()
except OSError:
    session = ""

import yaml

shutil.copy2(CONFIG, CONFIG + ".bak-paidroute")
config = yaml.safe_load(io.open(CONFIG, encoding="utf-8"))

fixed = []
for entry in config["model_list"]:
    if entry["model_name"] not in BROKEN:
        continue
    params = entry["litellm_params"]
    if not str(params.get("model", "")).startswith("openai/"):
        continue
    if params.get("api_base") == BASE:
        continue
    params["api_base"] = BASE
    params["api_key"] = KEY
    params["drop_params"] = True
    if session:
        params["extra_headers"] = {"x-opencode-session": session}
    fixed.append("%s -> %s" % (entry["model_name"], params["model"]))

if not fixed:
    print("nothing to fix")
    sys.exit(0)

io.open(CONFIG, "w", encoding="utf-8", newline="\n").write(
    yaml.safe_dump(config, allow_unicode=True, sort_keys=False, width=120))
print("repointed at the subscription:\n  " + "\n  ".join(fixed))
print(subprocess.run(["systemctl", "restart", "litellm"], capture_output=True, text=True).returncode)
time.sleep(12)
print("litellm restarted")
