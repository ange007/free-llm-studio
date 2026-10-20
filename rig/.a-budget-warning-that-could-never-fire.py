# -*- coding: utf-8 -*-
"""budget_watch() asked LiteLLM's admin-only `/spend/logs` with a plain virtual key, every
BUDGET_CHECK_SECONDS (600s), forever - 130 of those calls drew a 401 in the 24h this was measured
(`journalctl -u litellm` on 104: `Route=/spend/logs. Your role=unknown.`, one every 10 minutes, all
day). `requests` does not raise on 4xx and `bridge.py` never checked `r.ok`, so the 401's JSON-object
body was assigned to `rows` without error; `isinstance(rows, list)` was then False, the row loop ran
zero times, and `used` came out 0.0 for every capped tier on every check. `0.0 < cap * 0.8` is always
true, so the 80%-of-daily-cap warning has not been able to fire since this code was written (its own
`.bak-budgetwatch` on disk is dated 2026-08-04). Full measurement:
docs/TASKS/proposed/rig-bridge-2026-09-15-the-budget-warning-asks-an-admin-only-route-with-a-virtual-key-and-has-never-fired.md

Fix chosen, and why the other option was rejected
---------------------------------------------------
`route_checks.py` on the gateway (104) shows `/spend/logs` is reachable only by PROXY_ADMIN,
PROXY_ADMIN_VIEW_ONLY, or INTERNAL_USER_VIEW_ONLY - and the last of those is rewritten to the caller's
own `user_id` inside the endpoint itself, so it could not see proxy-wide spend across every tier even if
granted. That leaves only the two admin roles as routes that would actually answer with the numbers
this warning needs, and both see every team's and every user's spend, not just these four capped
tiers. The rig already has a standing rule that a key able to read that stays on the gateway
(`review-server:2370`: "that key stays on the gateway"; `model-usage-json`'s own header says the same
thing a second time) - a Telegram bot's `.env` is a bigger target for that key than the gateway host
is, and nothing about "read-only" changes what a leaked key could see. So this does not mint the
bridge's key any admin role.

Instead it reads `usage.json`, the file `litellm-usage-push` already carries off the gateway every 15
minutes for exactly this reason - a spend view built on the gateway, with the master key, and handed
down as data rather than as access (docs/contract.md; the same file review-server's `dash_usage()`
reads for the panel, for the same underlying reason, stated at review-server:2370). Its `day.rows[]` is
already keyed by the same `alias` `/model/info` gives `litellm_tiers()`, over a trailing 24h window
rather than the calendar day the old code asked `/spend/logs` for - the four budgeted tiers in
config.yaml all use `budget_duration: 1d`, a rolling window LiteLLM resets from its own start time
rather than at UTC midnight, so trailing-24h is at least as faithful to that as "today" ever was. The
600s cadence and the 80% threshold are unchanged - this is the data source, not the policy.

The bug compounded a silent read with a silent failure mode: a response whose shape was wrong read as
"nothing to warn about" instead of "we don't know". The rewritten `budget_state()` logs loudly - and
returns "no data" rather than "zero spend" - when `usage.json` is unreadable or its `day.rows` is not a
list, and `budget_watch()` now logs a one-line summary on every check it runs, warning or not, so a
silent-zero can never again look identical to a clean check from the outside.

Two files, both required for the fix to take effect
-----------------------------------------------------
1. `bridge.py`: rewrites `budget_state()`/`budget_watch()` to read `usage.json` instead of
   `/spend/logs`.
2. `compose.yaml`: the oh-telegram container does not mount `/mnt/mega` at all today (`docker inspect`
   on 109, 2026-09-15) - this adds a single read-only bind mount of the gateway's usage.json, the same
   pattern already used for `hooks.json` one line above it. `docker compose up -d` (not just a restart)
   is required to pick the new mount up.

Idempotent: run again after the fix is live and both halves report "already patched" and change nothing.
"""
import ast
import hashlib
import io
import os
import shutil

BRIDGE = "/opt/stacks/oh-telegram/bridge.py"
COMPOSE = "/opt/stacks/oh-telegram/compose.yaml"

# ---------------------------------------------------------------- bridge.py

BRIDGE_START = 'BUDGET_WARN_AT = float(os.environ.get("BUDGET_WARN_AT", "0.8"))'
BRIDGE_END = "\n\ndef litellm_tiers():"
# sha256 of the live budget_state()/budget_watch() block, computed 2026-09-15 against the same
# /opt/stacks/oh-telegram/bridge.py this script targets (md5 f141026237acd2475a608a88d099b4bd for the
# whole file at that time - see the task file's own measurement, same md5).
BRIDGE_OLD_SHA256 = "9b8efba6fc74c60c418ef01ae6850b97378b93c257ac52b29954e8acf64484e5"

BRIDGE_NEW = '''BUDGET_WARN_AT = float(os.environ.get("BUDGET_WARN_AT", "0.8"))
BUDGET_CHECK_SECONDS = float(os.environ.get("BUDGET_CHECK_SECONDS", "600"))
_BUDGET_LAST = 0.0

# rig-bridge-2026-09-15: `/spend/logs` is an admin-only route in this LiteLLM version and this key is a
# plain virtual key - every call here drew a 401 (130 of them in the 24h this was measured, one every
# BUDGET_CHECK_SECONDS). The 401 body still parsed as JSON, `isinstance(rows, list)` was False, the row
# loop ran zero times, and `used` was structurally 0.0 forever - `0.0 < cap * 0.8` is always true, so
# this warning could not have fired since it was written. See rig/.a-budget-warning-that-could-never-fire.py
# for the full account of why `usage.json` was chosen over granting this key an admin role.
USAGE_JSON = os.environ.get("USAGE_JSON_PATH", "/usage.json")
# litellm-usage-push runs every 15 minutes; 35 gives it more than two misses before this says so.
USAGE_STALE_AFTER = 35 * 60


def budget_state():
    """[(alias, model, spent, cap)] for deployments that have a daily allowance."""
    tiers = [r for r in litellm_tiers() if r.get("budget")]
    if not tiers:
        return []
    try:
        with io.open(USAGE_JSON, encoding="utf-8") as fh:
            snap = json.load(fh)
        age_s = time.time() - os.path.getmtime(USAGE_JSON)
    except (OSError, ValueError) as e:
        # Loud on purpose: a file we cannot read is "no data", not "nothing to warn about" - the old
        # bug was exactly this distinction getting lost in a value that looked like a clean zero.
        log("budget: usage.json unreadable, treating as no data (not as zero spend):", str(e)[:140])
        return []
    if age_s > USAGE_STALE_AFTER:
        log("budget: usage.json is %.0f min old (litellm-usage-push runs every 15) - reading it anyway"
            % (age_s / 60.0))
    rows = (snap.get("day") or {}).get("rows")
    if not isinstance(rows, list):
        log("budget: usage.json day.rows is %r, not a list - treating as no data, not as zero spend"
            % type(rows).__name__)
        return []
    spent = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        alias = row.get("alias")
        if not alias:
            continue
        spent[alias] = spent.get(alias, 0.0) + float(row.get("spend") or 0)
    out = []
    for t in tiers:
        alias = t.get("alias")
        model = (t.get("model") or "").split("/", 1)[-1]
        out.append((alias, model, spent.get(alias, 0.0), float(t["budget"])))
    return out


def budget_watch(chat_id):
    """Say once a day, per model, when a paid allowance is nearly gone."""
    global _BUDGET_LAST
    if time.time() - _BUDGET_LAST < BUDGET_CHECK_SECONDS:
        return
    _BUDGET_LAST = time.time()
    today = time.strftime("%Y-%m-%d")
    with LOCK:
        warned = dict(STATE.get("budget_warned") or {})
    changed = False
    state = budget_state()
    # The proof this ran and read real numbers, not the old silent-zero: every check leaves one line
    # here, whether or not anything crossed the threshold.
    log("budget watch: %d capped tier(s) - %s"
        % (len(state),
           ", ".join("%s %.0f%%" % (a, (u / c * 100) if c else 0.0) for a, _, u, c in state) or "none"))
    for alias, model, used, cap in state:
        if not cap or used < cap * BUDGET_WARN_AT:
            continue
        if warned.get(alias) == today:
            continue
        share = used / cap
        say(chat_id,
            "\U0001f4b8 `%s` (%s) витратила %.0f%% своєї добової стелі: $%.3f з $%.2f.%s"
            "Коли стеля вичерпається, ця модель випаде з ланцюжка — решта працюватиме далі."
            % (alias, model, share * 100, used, cap, NL))
        warned[alias] = today
        changed = True
    if changed:
        with LOCK:
            STATE["budget_warned"] = warned
            save_state(STATE)
'''

def patch_bridge():
    text = io.open(BRIDGE, encoding="utf-8").read()
    if "usage.json unreadable, treating as no data" in text:
        print("  bridge.py: already patched")
        return False
    i = text.index(BRIDGE_START)
    j = text.index(BRIDGE_END, i)
    old_block = text[i:j]
    got = hashlib.sha256(old_block.encode("utf-8")).hexdigest()
    if got != BRIDGE_OLD_SHA256:
        raise SystemExit(
            "REFUSING bridge.py: live budget_state()/budget_watch() does not match the measured "
            "pre-change text (sha256 %s, expected %s) - re-derive the patch against the live file"
            % (got, BRIDGE_OLD_SHA256))
    new_text = text[:i] + BRIDGE_NEW + text[j:]
    ast.parse(new_text)
    if BRIDGE_NEW not in new_text or new_text == text:
        raise SystemExit("REFUSING bridge.py: staged content does not contain the change, or is a no-op")
    mode = os.stat(BRIDGE).st_mode
    bak = BRIDGE + ".bak-budget-usage-json"
    if not os.path.exists(bak):
        shutil.copyfile(BRIDGE, bak)
    tmp = BRIDGE + ".tmp-budget-usage-json"
    io.open(tmp, "w", encoding="utf-8", newline="\n").write(new_text)
    os.chmod(tmp, mode)
    os.replace(tmp, BRIDGE)
    print("  bridge.py: budget_state()/budget_watch() now read usage.json (backup %s)" % bak)
    return True


# ---------------------------------------------------------------- compose.yaml

COMPOSE_MARKER = "usage.json:/usage.json:ro"
COMPOSE_OLD = "      - /root/canvas-workspace/hooks.json:/hooks.json:ro\n"
COMPOSE_NEW = (
    COMPOSE_OLD +
    "      # rig-bridge-2026-09-15: read-only spend numbers litellm-usage-push already carries off\n"
    "      # the gateway every 15 minutes - budget_watch() reads this instead of the admin-only\n"
    "      # /spend/logs its virtual key was never allowed to call.\n"
    "      - /mnt/mega/free-llm/devtools-stacks/litellm/usage.json:/usage.json:ro\n"
)


def patch_compose():
    text = io.open(COMPOSE, encoding="utf-8").read()
    if COMPOSE_MARKER in text:
        print("  compose.yaml: already patched")
        return False
    if COMPOSE_OLD not in text:
        raise SystemExit("REFUSING compose.yaml: the hooks.json mount line is not where this patch expects")
    new_text = text.replace(COMPOSE_OLD, COMPOSE_NEW, 1)
    if COMPOSE_MARKER not in new_text or new_text == text:
        raise SystemExit("REFUSING compose.yaml: staged content does not contain the change, or is a no-op")

    import yaml
    before = yaml.safe_load(text)
    after = yaml.safe_load(new_text)
    before_vols = before["services"]["oh-telegram"]["volumes"]
    after_vols = after["services"]["oh-telegram"]["volumes"]
    expected = before_vols + ["/mnt/mega/free-llm/devtools-stacks/litellm/usage.json:/usage.json:ro"]
    if after_vols != expected:
        raise SystemExit("REFUSING compose.yaml: parsed volumes list is not exactly before + one new mount")

    mode = os.stat(COMPOSE).st_mode
    bak = COMPOSE + ".bak-budget-usage-json"
    if not os.path.exists(bak):
        shutil.copyfile(COMPOSE, bak)
    tmp = COMPOSE + ".tmp-budget-usage-json"
    io.open(tmp, "w", encoding="utf-8", newline="\n").write(new_text)
    os.chmod(tmp, mode)
    os.replace(tmp, COMPOSE)
    print("  compose.yaml: oh-telegram now mounts usage.json read-only (backup %s)" % bak)
    return True


if __name__ == "__main__":
    changed = False
    changed = patch_bridge() or changed
    changed = patch_compose() or changed
    if changed:
        print("  `cd /opt/stacks/oh-telegram && docker compose up -d` is required to pick this up")
    else:
        print("  nothing to do")
