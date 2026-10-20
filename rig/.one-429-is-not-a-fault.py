# -*- coding: utf-8 -*-
"""One 429 must not take a deployment out for three minutes. On a free tier that is how a lane dies.

Read out of the live `router_settings` tonight:

    allowed_fails_policy: {'RateLimitErrorAllowedFails': 1, ...}
    cooldown_time: 180
    retry_policy: {'RateLimitErrorRetries': 0, ...}

So: **one** rate-limit answer puts that deployment into a 180-second cooldown, and there are no retries for
rate limits. Every agent lane group holds exactly one deployment - the chain lives in `fallbacks` between
groups - so one 429 empties the group, and an empty group answers

    litellm.RateLimitError: No deployments available for selected model, Try again in 180 seconds.
    Passed model=reasoning. pre-call-checks=True, cooldown_list=['0...']

which is what the `kontrl-tariff-34` room recorded as a `ConversationErrorEvent` and stopped on, twice in
three minutes, after each resume.

A 429 is not a fault of the model. It is the meter: the window reopens in seconds, and on the free tiers we
route to it is the normal answer rather than the exceptional one - 6,556 of the fleet's failures in one day
carried a rate-limit class. Treating it like a broken deployment inverts the cost: we lose a working route
for three minutes to avoid one request that would have been answered by a fallback in one second.

    RateLimitErrorAllowedFails  1  -> 12     twelve refusals in a row is a spent allowance, not a meter
    cooldown_time             180  -> 60     a per-minute window reopens inside a minute
    routing_strategy         None  -> simple-shuffle   written down, because `weight` will matter next

What still protects the account: the pause mechanism (a spent *daily* allowance is parked with a date, and
that is measured from the log, not guessed from one answer), the per-deployment ceilings on by-name
deployments, and the chains themselves.
"""
import io
import os
import shutil
import subprocess
import tempfile

import yaml

CONFIG = "/etc/litellm/config.yaml"

text = io.open(CONFIG, encoding="utf-8").read()
config = yaml.safe_load(text) or {}
settings = config.setdefault("router_settings", {})
policy = settings.setdefault("allowed_fails_policy", {})

before = (policy.get("RateLimitErrorAllowedFails"), settings.get("cooldown_time"),
          settings.get("routing_strategy"))
policy["RateLimitErrorAllowedFails"] = 12
settings["cooldown_time"] = 60
settings.setdefault("routing_strategy", "simple-shuffle")
# A rate limit deserves one retry inside the same call: the window is often a second wide, and a retry
# there is cheaper than a fallback hop to a weaker model.
retry = settings.setdefault("retry_policy", {})
if not retry.get("RateLimitErrorRetries"):
    retry["RateLimitErrorRetries"] = 1

fresh = yaml.safe_dump(config, allow_unicode=True, sort_keys=False)
yaml.safe_load(fresh)

# The proxy re-reads this file on a timer, so it lands in one step.
folder = os.path.dirname(CONFIG)
handle, temporary = tempfile.mkstemp(dir=folder, prefix="config.yaml.", suffix=".new")
with io.open(handle, "w", encoding="utf-8", newline="\n") as fh:
    fh.write(fresh)
    fh.flush()
    os.fsync(fh.fileno())
os.chmod(temporary, 0o644)
shutil.copy2(CONFIG, CONFIG + ".bak-cooldown")
os.replace(temporary, CONFIG)

print("  RateLimitErrorAllowedFails %s -> 12" % before[0])
print("  cooldown_time              %s -> 60" % before[1])
print("  routing_strategy           %s -> %s" % (before[2], settings.get("routing_strategy")))
print("  RateLimitErrorRetries      -> %s" % retry.get("RateLimitErrorRetries"))
done = subprocess.run(["/usr/local/bin/litellm-reload", "--why", "cooldown policy"],
                      capture_output=True, text=True)
print("  " + (done.stdout or done.stderr or "").strip().split("\n")[-1][:120])
