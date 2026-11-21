#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Bound the router's cooldown and give it a reader. Run on the gateway (LXC 104) as root.

Written for `rig-model-2026-09-22-a-nineteen-day-cooldown-is-not-ours-and-nothing-can-see-it`, and for
these measurements, taken on the live gateway on 2026-09-22 (litellm 1.99.0):

* The first router row carrying the long value is 02:09:46 UTC, `Try again in 1714455 seconds`,
  `cooldown_list=[4 deployments]`, alias `review`. 02:09:46 + 1,714,455 s = 2026-10-11 22:24:01 UTC;
  `opencode-usage.json` says the monthly window resets at 2026-10-11T22:23:59Z. The provider's
  retry-after is the exact time to its monthly reset - a correct duration, honoured as a cooldown.
* `Router.deployment_callback_on_failure` (router.py:7231-7250) takes a deployment's own `cooldown_time`,
  else the `retry-after` header, else `router_settings.cooldown_time` (60). Nothing caps the header.
* Seven days of spend log: Google's retry values max **59 s**; 89 of 90 `openai` (opencode.ai) values were
  over 300 s, 75 over an hour.
* No redis in `router_settings`, so the list is in-process only; no proxy endpoint exposes it (the only
  `cooldown` hits under `proxy/` are pre-call internals); no tool on the rig read it.
* Faithful capture, run on this host before installing: a litellm Router with the live `router_settings`
  in front of a local upstream answering `429 Go usage limit exceeded` with `retry-after: 1714459` held both
  deployments for **1714459 s** and answered `No deployments available ... Try again in 1714459 seconds`;
  with `cooldown_bound` loaded the same run held them for **900 s** and published both, clamped, with the
  asked value; with `retry-after: 59` the bound left **59 s** untouched.

What this installs:

1. `/etc/litellm/cooldown_bound.py` (new) - wraps `CooldownCache.add_deployment_to_cooldown` so a cooldown
   longer than 900 s is held for 900 s, logs every clamp, and publishes the router's own active list to
   `/run/litellm/cooldowns.json`.
2. `/etc/litellm/config.yaml` - `cooldown_bound.handler` appended to `litellm_settings.callbacks`. Every
   writer of this file round-trips it through `yaml.safe_load`/`safe_dump` and none names
   `litellm_settings`, which is how `rpm_gate.handler` has survived since 2026-09-13.
3. `/usr/local/bin/model-cooldowns` (new) - the reader: deployments cooled, lanes whose every deployment
   is cooled, chains that are cooled out; `--json` for machines.
4. `/usr/local/bin/rig-health` - reports the list, a cooled-out chain and every clamped (quota-shaped)
   cooldown under "needs attention".
5. `/usr/local/bin/model-usage-json` - `usage.json` gains `cooldowns` (additive, contract §2), which is
   what `rig-autodispatch` on the devtools host and `model-plan` (`load_usage`) read.

The proxy is not restarted here. Run `litellm-reload --why "..."` afterwards.

Usage: a-nineteen-day-cooldown-is-bounded-and-seen.py --source DIR
       (DIR holds `cooldown_bound.py` and `model-cooldowns` from devtools-stacks/litellm/)
Each changed file is copied to `<name>.bak-a-nineteen-day-cooldown` first (only if absent), checked
(`ast.parse` / `yaml.safe_load`) before it is installed, installed via temp file + fsync + `os.replace` with
its mode kept, and asserted afterwards. Running it twice changes nothing the second time.
"""
import argparse
import ast
import hashlib
import io
import os
import shutil
import sys

SLUG = "a-nineteen-day-cooldown"
CONFIG = "/etc/litellm/config.yaml"
MODULE = "/etc/litellm/cooldown_bound.py"
READER = "/usr/local/bin/model-cooldowns"
HEALTH = "/usr/local/bin/rig-health"
USAGE = "/usr/local/bin/model-usage-json"

# --- config.yaml ------------------------------------------------------------------------------------
CONFIG_ANCHOR = "  callbacks:\n  - strip_thinking.handler\n  - rpm_gate.handler\n"
CONFIG_NEW = "  callbacks:\n  - strip_thinking.handler\n  - rpm_gate.handler\n  - cooldown_bound.handler\n"
CONFIG_MARK = "- cooldown_bound.handler"

# --- rig-health -------------------------------------------------------------------------------------
HEALTH_MARK = "def router_cooldowns():"
HEALTH_FN_ANCHOR = "def main():\n    routes, counts = routes_from_config()\n"
HEALTH_FN_NEW = '''def span(value):
    value = float(value or 0)
    if value >= 86400:
        return "%.1f d" % (value / 86400)
    if value >= 3600:
        return "%.1f h" % (value / 3600)
    if value >= 60:
        return "%.0f min" % (value / 60)
    return "%.0f s" % value


def router_cooldowns():
    """The router's own cooldown list, as `model-cooldowns --json` reads it from inside the proxy.

    rig-model-2026-09-22-a-nineteen-day-cooldown-is-not-ours-and-nothing-can-see-it: a cooled deployment
    makes no calls, so every check that reads the spend log sees a clean zero. On 2026-09-22 four `review`
    deployments sat in cooldown for 19.8 days and nothing on the rig said so.
    """
    try:
        done = subprocess.run(["/usr/local/bin/model-cooldowns", "--json"],
                              capture_output=True, text=True, timeout=30)
        return json.loads(done.stdout or "{}") or {"known": False, "why": "model-cooldowns printed nothing"}
    except Exception as e:                                   # noqa: BLE001
        return {"known": False, "why": "model-cooldowns could not run: %s" % str(e)[:100]}


def main():
    routes, counts = routes_from_config()
'''
HEALTH_USE_ANCHOR = '''    # A provider pause with an expired date should lift itself
    for name, rule in (policy.get("paused") or {}).items():
        if isinstance(rule, dict):
            notes.append("paused: %s until %s" % (name, rule.get("retry_after")))
'''
HEALTH_USE_NEW = HEALTH_USE_ANCHOR + '''
    # What the router is holding out right now. Two dead states are kept apart: a lane *missing* from the
    # router is "has no route" above; a lane *cooled out* is in the router with nothing eligible behind it.
    cooled = router_cooldowns()
    if not cooled.get("known"):
        problems.append("the router's cooldown list cannot be read: %s" % cooled.get("why"))
    else:
        rows = cooled.get("deployments") or []
        notes.append("router cooldowns: %s" % ("none" if not rows else "%d deployment(s) - %s" % (
            len(rows), ", ".join("%s %s %s" % (r.get("model_name"), str(r.get("model") or "").split("/")[-1],
                                               span(r.get("remaining"))) for r in rows[:6]))))
        for alias, chain in sorted((cooled.get("chains_out") or {}).items()):
            problems.append("lane %s is cooled out: its head and every fallback link are held in the router's "
                            "cooldown (%s), back in %s - a call on it answers `No deployments available`"
                            % (alias, ", ".join(chain.get("cooled") or []), span(chain.get("back_in"))))
        for r in rows:
            if r.get("clamped"):
                problems.append("%s (%s at %s): the provider asked for a %s cooldown, held %s - that is a quota, "
                                "not a throttle, and its owner should withdraw the route until the reset"
                                % (r.get("model_name"), r.get("model"), r.get("api_host"),
                                   span(r.get("asked")), span(r.get("held"))))
'''

# --- model-usage-json -------------------------------------------------------------------------------
USAGE_MARK = "def router_cooldowns():"
USAGE_FN_ANCHOR = "history = rows_of(HISTORY_SQL, (\"hour\", \"calls\", \"failed\", \"tok_in\"))\n"
USAGE_FN_NEW = '''def router_cooldowns():
    """usage.json `cooldowns`: the router's own cooldown list, from `model-cooldowns --json`.

    Additive (docs/contract.md section 2, no version bump). The allowances above count calls, and a
    deployment in cooldown makes none - on 2026-09-22 this file said `review`'s providers had 96% of the
    day left while the router held four of its deployments out for 19.8 days. `chains_out` is the field a
    dispatcher needs: a lane whose head and every fallback link are cooled.
    """
    try:
        done = subprocess.run(["/usr/local/bin/model-cooldowns", "--json"],
                              capture_output=True, text=True, timeout=30)
        return json.loads(done.stdout or "{}") or {"known": False, "why": "model-cooldowns printed nothing"}
    except Exception as error:                                    # noqa: BLE001 - unknown, not zero
        return {"known": False, "why": "model-cooldowns could not run: %s" % str(error)[:100]}


''' + USAGE_FN_ANCHOR
USAGE_USE_ANCHOR = '    "allowances": allowances(rules),\n'
USAGE_USE_NEW = '    "allowances": allowances(rules),\n    "cooldowns": router_cooldowns(),\n'


def die(why):
    print("NOT PATCHED: " + why)
    sys.exit(1)


def read(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


def md5(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def check_python(text):
    ast.parse(text)


def check_yaml(text):
    import yaml
    data = yaml.safe_load(text)
    callbacks = ((data or {}).get("litellm_settings") or {}).get("callbacks") or []
    if "cooldown_bound.handler" not in callbacks:
        raise ValueError("litellm_settings.callbacks does not carry cooldown_bound.handler")


def install(path, text, check, mode=None):
    """Write `text` to `path` atomically, keeping the mode; back up the old file once. True if changed."""
    old = read(path) if os.path.exists(path) else None
    if old == text:
        return False
    check(text)
    if old is not None:
        backup = "%s.bak-%s" % (path, SLUG)
        if not os.path.exists(backup):
            shutil.copy2(path, backup)
        mode = os.stat(path).st_mode & 0o7777
    temporary = "%s.tmp-%s" % (path, SLUG)
    with io.open(temporary, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(temporary, mode if mode is not None else 0o644)
    os.replace(temporary, path)
    return True


def swap(text, anchor, replacement, mark, what):
    if mark in text:
        return text
    if text.count(anchor) != 1:
        die("%s: the anchor was found %d times, expected once - the file changed shape, patch by hand"
            % (what, text.count(anchor)))
    return text.replace(anchor, replacement, 1)


def assert_installed(path, mark, check, backup_expected):
    text = read(path)
    if mark not in text:
        die("%s does not carry the change after install" % path)
    check(text)
    backup = "%s.bak-%s" % (path, SLUG)
    if backup_expected and os.path.exists(backup) and read(backup) == text:
        die("%s is identical to its backup" % path)
    print("  ok %s  md5 %s" % (path, md5(text)))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, help="directory holding cooldown_bound.py and model-cooldowns")
    args = parser.parse_args()

    changed = []
    module = read(os.path.join(args.source, "cooldown_bound.py"))
    reader = read(os.path.join(args.source, "model-cooldowns"))
    if install(MODULE, module, check_python, 0o644):
        changed.append(MODULE)
    if install(READER, reader, check_python, 0o755):
        changed.append(READER)

    health = read(HEALTH)
    health_new = swap(health, HEALTH_FN_ANCHOR, HEALTH_FN_NEW, HEALTH_MARK, "rig-health (function)")
    health_new = swap(health_new, HEALTH_USE_ANCHOR, HEALTH_USE_NEW, "cooled = router_cooldowns()",
                      "rig-health (use)")
    if install(HEALTH, health_new, check_python):
        changed.append(HEALTH)

    usage = read(USAGE)
    usage_new = swap(usage, USAGE_FN_ANCHOR, USAGE_FN_NEW, USAGE_MARK, "model-usage-json (function)")
    usage_new = swap(usage_new, USAGE_USE_ANCHOR, USAGE_USE_NEW, '"cooldowns": router_cooldowns(),',
                     "model-usage-json (use)")
    if install(USAGE, usage_new, check_python):
        changed.append(USAGE)

    # Last, and re-read immediately before the write: seven tools rewrite this file.
    config = read(CONFIG)
    config_new = swap(config, CONFIG_ANCHOR, CONFIG_NEW, CONFIG_MARK, "config.yaml")
    if install(CONFIG, config_new, check_yaml):
        changed.append(CONFIG)

    print("changed: %s" % (", ".join(changed) or "nothing (already installed)"))
    assert_installed(MODULE, "def _bounded(", check_python, False)
    assert_installed(READER, "def chains():", check_python, False)
    assert_installed(HEALTH, "cooled = router_cooldowns()", check_python, True)
    assert_installed(USAGE, '"cooldowns": router_cooldowns(),', check_python, True)
    assert_installed(CONFIG, CONFIG_MARK, check_yaml, True)
    if read(MODULE) != module or read(READER) != reader:
        die("an installed new file differs from its source")
    if changed:
        print("the proxy was not restarted: run litellm-reload --why \"cooldown_bound: bound and publish "
              "the router's cooldown list\"")
    return 0


if __name__ == "__main__":
    sys.exit(main())
