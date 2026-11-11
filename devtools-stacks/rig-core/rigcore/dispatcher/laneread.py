"""`rigcore.dispatcher.laneread` - which lane the next room would run on, which deployments that lane may reach, and whether the gateway holds
every one of them: the router config's chain, the usage snapshot's cooldowns and holds, the paid purse. Every unknown is a refusal.

The protocol is not the service. `openai/glm-5.3` at `https://opencode.ai/zen/go/v1` is opencode.ai, and `api.groq.com/openai/v1` is groq: any
substring test for "openai" misreads both, and this rig shipped that mistake twice. Which endpoint or prefix is which service is `provider_map`'s
answer (the script imports it; the gateway is not importable from here, its only inbound route is `rig-api`, owner decision 2026-09-14), the same
table `model-usage-json` names the usage snapshot's services with. Every name produced here is looked up in `allowances[].provider`, and a name
that is not there is reported as unreadable rather than assumed idle.
"""
import io
import json
import time
import urllib.parse

from rigcore import _legacy_dispatcher
from rigcore import gateway as _gateway
import rigcore.common.config as _config
import rigcore.common.ladder as _ladder
import rigcore.dispatcher.optional as _optional
import rigcore.dispatcher.explain as _explain
import rigcore.dispatcher.knobs as _knobs
import rigcore.dispatcher.panelio as _panelio


def room_lanes_collapse():
    """True when `code` and `strong` resolve to the same links in the router config (or `strong` to none): one retry on another model would be the same
    attempt (`ladder.links_collapsed`). Unreadable config is not a collapse."""
    own, _why = lane_chain(_ladder.DEFAULT_WORK_LANE)
    strong, _why = lane_chain(_ladder.STRONG_LANE)
    if not own and not strong:
        strong, _why = lane_chain(_ladder.LEGACY_STRONG)
    if not own:
        return False
    return _ladder.links_collapsed([service for _alias, service in own], [service for _alias, service in strong])


def dispatch_lane(project="", task=""):
    """(lane, why) - the alias the room this run would open will actually call, or ("", why).

    Read from the spec the panel will dispatch with, not guessed from the host: `GET /api/dash/lane` answers with what `dispatch_task`
    builds its room from - the task's first rung (a scout's routing, or `strong` for an evidently large task), else the lane of the
    agent profile the room would be built from. With a project and a task named it is that task's lane; with neither (the gate before a
    task is picked) it is the canvas's active profile's. Lanes used to be read from the active profile alone, on the premise that they are
    not chosen per task - which has been false since worker profiles and the first rung exist (63 "first rung" lines in `actions.log`, routed
    to `fast` and `strong`): the gate priced lane A while the room ran on lane B.

    An unknown lane is a refusal, and it costs nothing: a dispatch whose lane cannot be read would be refused by the canvas itself moments
    later ("no profile to start with"), and that refusal puts the project into a twelve-hour cool-off. Refusing here is strictly cheaper.
    """
    if _knobs.LANE_OVERRIDE:
        return _knobs.LANE_OVERRIDE, ("AUTODISPATCH_LANE names it - an override for verification; the panel "
                               "was not asked")
    try:
        got = _panelio.panel_get("/api/dash/lane?" + urllib.parse.urlencode({"project": project, "task": task}), timeout=60)
    except Exception as error:                                         # noqa: BLE001
        return "", ("the panel would not say which lane the next room would run on (%s) - the lane is unknown, and an "
                    "allowance this cannot price is not one it may spend" % str(error)[:120])
    lane = str(got.get("lane") or "").strip()
    return (lane, str(got.get("why") or "the panel's spec names it")) if lane else ("", str(got.get("why") or "the panel named no lane"))


def lane_chain(lane):
    """([(alias, service)] in router order, why) - every deployment `lane` may reach, or ([], why).

    The chain, not the alias. `review` alone is two deployments, and `router_settings.fallbacks` sends
    it on to `review-fb1..fb5` - seven deployments over three services in total. A gate that looked at
    the head alias only would refuse a lane that still had four working fallbacks underneath it, which
    is the same over-blocking 7fc99d3 had to undo.
    """
    entries, why = lane_entries(lane)
    links = []
    for alias, entry in entries:
        params = entry.get("litellm_params") or {}
        # the service is `provider_map`'s answer, never the route's first word (`openai/glm-5.3` at opencode.ai is opencode.ai): unknown is "?"
        links.append((alias, _legacy_dispatcher.provider_map.basket_of_params(params) or "?"))
    return links, why


def router_lane_is_free(lane):
    """`(True, why)` only when the router config says POSITIVELY that every deployment `lane` can reach is `free` (`ladder.deployment_class` of each entry's
    `model_info`: the planner's `price_class` stamp, the same reading `gateway.litellm_tiers` makes); an entry that is included (a subscription's), priced, or says
    nothing makes the lane not free - zero cost fields alone prove nothing, an included row is written at zero too. The chain, not the alias: a fallback link that
    costs is a place a call can fall through to money. The name of a lane or of its provider proves nothing."""
    entries, why = lane_entries(lane)
    if not entries:
        return False, why
    paid = [str((entry.get("litellm_params") or {}).get("model") or alias) for alias, entry in entries if not _ladder.deployment_is_free(entry.get("model_info"))]
    if paid:
        return False, "lane %s reaches %d deployment(s) the router config does not say are free (%s)" % (lane, len(paid), ", ".join(paid[:3]))
    return True, "every one of the %d deployment(s) lane %s reaches is free" % (len(entries), lane)


def lane_entries(lane):
    """([(alias, entry)], why) - every deployment `lane` may reach, or ([], why): what the running gateway lists (`gateway.lane_deployments`, the
    one reader, also behind `ladder.lane_is_free`); the mirrored router config only when the gateway does not answer, and the why says so."""
    key = _optional.rig_split.read_key(_knobs.SPLIT_KEY_FILE) if _optional.rig_split else ""
    links, why = _gateway.lane_deployments(lane, _config.rig_setting("LITELLM_URL", "").rstrip("/"), key)
    if links is not None:
        return links, why
    links, offline = mirror_entries(lane)
    return links, "%s; read from the mirrored router config instead: %s" % (why, offline)


def mirror_entries(lane):
    """([(alias, config entry)] in router order, why) from the mirrored router config: the offline stand-in of `lane_entries`."""
    try:
        import yaml
    except ImportError:
        return [], ("python3-yaml is not installed here, so %s cannot be read and there is no way to "
                    "say which providers a lane reaches" % _knobs.ROUTER_CONFIG)
    try:
        with io.open(_knobs.ROUTER_CONFIG, encoding="utf-8") as fh:
            cfg = yaml.safe_load(fh) or {}
    except Exception as error:                                         # noqa: BLE001
        return [], ("the router config %s cannot be read (%s) - which providers lane %s reaches is "
                    "unknown" % (_knobs.ROUTER_CONFIG, str(error)[:80], lane))
    if not isinstance(cfg, dict):
        return [], "the router config %s did not parse as a mapping" % _knobs.ROUTER_CONFIG

    deployments = {}
    for entry in (cfg.get("model_list") or []):
        if not isinstance(entry, dict):
            continue
        deployments.setdefault(str(entry.get("model_name") or ""), []).append(entry)

    fallbacks = {}
    for row in ((cfg.get("router_settings") or {}).get("fallbacks") or []):
        if not isinstance(row, dict):
            continue
        for alias, onward in row.items():
            fallbacks.setdefault(str(alias), []).extend(list(onward or []))

    if lane not in deployments and lane not in fallbacks:
        return [], ("the router config knows no lane %r at all - a room on it would be refused with "
                    "\"Invalid model name\" before it did any work" % lane)

    seen, links, queue = set(), [], [lane]
    while queue:
        alias = str(queue.pop(0))
        if alias in seen:
            continue
        seen.add(alias)
        for entry in (deployments.get(alias) or []):
            links.append((alias, entry))
        queue.extend(fallbacks.get(alias) or [])
    if not links:
        return [], ("lane %r has no deployment behind it in the router config - every call on it would "
                    "be refused" % lane)
    return links, "%d deployment(s) over %d alias(es)" % (len(links), len(seen))


def paid_lane_on(data, service):
    """True when `limits.rows` says this paid service's lane is switched on. An absent row is not a yes."""
    for row in ((data.get("limits") or {}).get("rows") or []):
        if str(row.get("lane") or "") == service and row.get("lane_on"):
            return True
    return False


def cooled_out(data, lane, links):
    """A refusal line when the router holds every alias this lane reaches in cooldown, else "".

    rig-model-2026-09-22-the-allowance-counter-cannot-see-a-real-quota-refusal: three rooms on `review`
    died on `No deployments available ... Try again in 1710806 seconds` while this gate read 96% of the
    day left. `usage.json` `cooldowns.lanes_out` is the router's own list (`model-cooldowns`), with
    `back_in` measured at `cooldowns.checked`. Unknown or absent says nothing either way.
    """
    cooldowns = data.get("cooldowns") or {}
    if not cooldowns.get("known"):
        return ""
    out = cooldowns.get("lanes_out") or {}
    checked = float(cooldowns.get("checked") or data.get("written") or 0)
    aliases = []
    for alias, _service in links:
        if alias not in aliases:
            aliases.append(alias)
    if not aliases:
        return ""
    left = {}
    for alias in aliases:
        row = out.get(alias)
        if not row:
            return ""
        remaining = checked + float(row.get("back_in") or 0) - time.time()
        if remaining <= 0:
            return ""
        left[alias] = remaining
    return ("lane %s is cooled out: the router holds every deployment of all %d alias(es) it reaches in "
            "cooldown (%s) - a room started now dies on `No deployments available` at its first call"
            % (lane, len(aliases), ", ".join("%s back in %.0f min" % (alias, left[alias] / 60.0)
                                             for alias in aliases)))


def when(epoch):
    """`MM-DD HH:MM UTC` of an epoch, for a refusal line."""
    return time.strftime("%m-%d %H:%M UTC", time.gmtime(float(epoch)))


def lane_links_free(data, lane, links, spent_purse, now):
    """(free, blocked, unknown): which of `links` a room started now could use, from what the gateway says it holds.

    The question is not "how much of a provider's day is left" - nothing here can know that: a provider with no daily quota
    has none to count, and a declared figure is a guess (2026-10-04 a guessed `day_capacity` stopped the rig for 12 hours
    while the lane's links answered). It is "does this lane have a link that is not held or spent until later than a request
    would wait": `usage.json` `cooldowns.holds` is the gateway's own answer (`quota_gate`: every 429 held for as long as the
    provider said, a provider out until its reset), one row per deployment of each alias in the router's order. A link whose
    hold ends within SHORT_HOLD_S counts as free: `lane_wait` waits that out inside the room's call.

    A paid link also needs its lane switched on and the purse under PURSE_MAX_PCT - the purse logic is unchanged and is the
    only place a declared figure still matters (the owner's limits of the paid band, `limits`)."""
    holds = (data.get("cooldowns") or {}).get("holds") or {}
    listed = holds.get("aliases") or {}
    rows = {str(row.get("provider") or ""): row for row in (data.get("allowances") or [])}
    seen, free, blocked, unknown = {}, [], [], []
    for alias, service in links:
        index = seen[alias] = seen.get(alias, -1) + 1
        deployments = listed.get(alias) or []
        if index >= len(deployments):
            unknown.append("%s (behind %s: the gateway lists %d deployment(s) for it)" % (service, alias, len(deployments)))
            continue
        row = deployments[index]
        label = "%s (%s)" % (row.get("model"), service)
        wait = float(row.get("until") or 0) - now
        row_paid = service in rows and not rows[service].get("free")
        if row_paid and not paid_lane_on(data, service):
            blocked.append({"alias": alias, "model": row.get("model"), "kind": "paid_off", "until": 0,
                            "line": "%s: the paid link is not switched on in the policy" % label})
        elif row_paid and spent_purse:
            blocked.append({"alias": alias, "model": row.get("model"), "kind": "purse", "until": 0,
                            "line": "%s: %s" % (label, spent_purse)})
        elif wait > _knobs.SHORT_HOLD_S:
            blocked.append({"alias": alias, "model": row.get("model"), "kind": row.get("kind") or "held",
                            "until": float(row.get("until")),
                            "line": "%s is %s until %s (%s)" % (label, row.get("kind") or "held", when(row["until"]),
                                                               row.get("why") or "the gateway holds it")})
        else:
            free.append(label)
    return free, blocked, unknown


def budget_ok(lane, links):
    """(True, line) when a room may be started **on this lane**, else (False, why). Every unknown is a
    refusal.

    Reads the gateway's own usage snapshot as carried into the mirror by `litellm-usage-push`. See the
    module docstring for why it is not `budget_gate.gate()` itself.

    `lane` is what `dispatch_lane()` read from the canvas and `links` is what `lane_chain()` resolved
    from the router config: the ordered deployments that lane may reach, each named by the policy
    service that serves it. The version check, the age check, the unreadable-file refusal, the router's
    cooldowns and the purse are about the snapshot and the rig; the lane's own verdict is `lane_links_free`:
    at least one link that is not held or spent until later than a request waits. There is no day-capacity
    comparison any more (docs/TASKS/rig-autodispatch-2026-10-04-the-dispatch-gate-is-a-guess)."""
    try:
        with io.open(_knobs.USAGE_MIRROR, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as error:
        return False, ("the usage snapshot %s cannot be read (%s) - today's spend is unknown, not zero"
                       % (_knobs.USAGE_MIRROR, str(error)[:80]))
    if int(data.get("version") or 0) != 2:
        return False, ("the usage snapshot declares version %r, this reads version 2 - refusing rather "
                       "than guessing at a shape it does not know (docs/contract.md)" % data.get("version"))
    age_min = (time.time() - float(data.get("written") or 0)) / 60.0
    if age_min > _knobs.SNAPSHOT_MAX_MIN:
        return False, ("the usage snapshot is %.0f min old (limit %.0f; litellm-usage-push runs every 15) "
                       "- the day's spend is a guess, so no room starts on it" % (age_min, _knobs.SNAPSHOT_MAX_MIN))
    cooled = cooled_out(data, lane, links)
    if cooled:
        return False, cooled

    # Whatever the purse says, read it first - it is about the rig, not about this lane, and a lane
    # whose only remaining link is paid needs the answer below rather than beside it.
    purse = (data.get("limits") or {}).get("purse") or {}
    spent_purse = ""
    for window in ("rolling", "weekly", "monthly"):
        pct = (purse.get(window) or {}).get("percent")
        if pct is not None and float(pct) >= _knobs.PURSE_MAX_PCT:
            spent_purse = "the paid purse is %.0f%% through its %s window (limit %.0f%%)" % (
                float(pct), window, _knobs.PURSE_MAX_PCT)
            break

    holds = (data.get("cooldowns") or {}).get("holds") or {}
    if not holds.get("known"):
        return False, ("the gateway has not said which links it holds (%s) - a held link is not a free one, so no room "
                       "starts on a guess" % (str(holds.get("why") or "usage.json carries no cooldowns.holds")[:140]))
    free, blocked, unknown = lane_links_free(data, lane, links, spent_purse, time.time())
    order = []
    for _alias, service in links:
        if service not in order:
            order.append(service)
    where = "lane %s reaches %s" % (lane, ", ".join(order) if order else "nothing")
    if free:
        return True, ("budget: %s; %d of %d link(s) can take a room now (%s; a hold shorter than %.0f min is waited out "
                      "by the gateway), snapshot %.0f min old%s"
                      % (where, len(free), len(links), free[0], _knobs.SHORT_HOLD_S / 60.0, age_min,
                         (" (%s, but this lane still has a free link)" % spent_purse) if spent_purse else ""))
    _explain._LAST.update(lane=lane, links=blocked)
    why = ["lane %s has no link a room could start on: every one is held or spent for longer than the %.0f min a "
           "request waits" % (lane, _knobs.SHORT_HOLD_S / 60.0)]
    why.extend(row["line"] for row in blocked)
    if unknown:
        why.append("unreadable: %s" % "; ".join(unknown))
    return False, " - ".join(why)


__all__ = ['budget_ok', 'cooled_out', 'dispatch_lane', 'lane_chain', 'lane_entries', 'mirror_entries', 'router_lane_is_free', 'lane_links_free', 'paid_lane_on', 'room_lanes_collapse', 'when']
