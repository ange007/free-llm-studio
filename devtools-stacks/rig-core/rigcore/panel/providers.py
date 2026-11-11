"""`rigcore.panel.providers` - the gateway provider registry, key box and the `/providers` page's own
data (rig-core-2026-09-29 step 32, design section 2/8): `allowance_of`, the pinned-key
box (`provider_key`/`provider_key_block`), `dash_providers`/`provider_request`, and the two catalogue
readers `dash_catalogue`/`dash_accounts`. Moved out of `devtools-stacks/host-scripts/review-server` by
`rig/rigcore-move` - no constants moved (MIRROR, REGISTRY_FILE, REQUEST_DIR, PUBLIC_KEY,
PROVIDER_KEY_PIN, SIGNIN_AUTH_PROVIDER, _KEY_BLOCK all stay in review-server; every reference here is
inside a function body, resolved lazily through `_legacy_panel.*` - see `rigcore.panel.notices`'s own
docstring for why an eager, module-level move of one of these would break instead)."""
import base64
import hashlib
import io
import json
import os
import re
import subprocess
import time

from rigcore import _legacy_panel
import rigcore.common.filestore as _fs
import rigcore.common.scrub as _scrub
import rigcore.panel.stores as _stores
import rigcore.panel.provider_state as _view
import rigcore.panel.models as _models
import rigcore.panel.allmodels as _all
import rigcore.panel.lane_setting as _lanes
import rigcore.panel.allowance as _allowance
import rigcore.panel.carried_registry as _carried
import rigcore.panel.dash_tables as _dash_tables


_PLAIN_VALUE = re.compile(r"^[A-Za-z0-9._:@/-]{1,200}$")
_REQUEST_NAME = re.compile(r"^[a-z0-9_]+-\d+\.json$")
_NAME_SHAPE = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")


def provider_label(value):
    """A provider id or a setting name as it may be said back or logged: only if it has the shape of one. What a caller
    typed into the wrong field (a key into `provider`) is not repeated in an answer or in actions.log."""
    value = str(value if value is not None else "")
    return value if _NAME_SHAPE.match(value) and _scrub.scrub(value) == value else "<not a name: %d characters>" % len(value)


def secret_names(item):
    """The registry's env names that are secrets: every `env` name that `env_plain` does not list."""
    plain = set((item or {}).get("env_plain") or [])
    return [name for name in (item or {}).get("env") or [] if name not in plain]


def _plain_settings(plain, item, provider):
    """`({NAME: value}, refusal)` of the settings that are not secrets (an account id, a region): they travel in clear, by name, and
    which names those are comes from the registry's `env_plain`, never from how a name looks. An empty value is left out."""
    if not isinstance(plain, dict):
        return {}, "plain must be {NAME: value}"
    clean = {}
    for name, value in plain.items():
        if name not in ((item or {}).get("env_plain") or []):
            return {}, "`%s` is not a plain setting of %s" % (provider_label(name), provider)
        value = str(value).strip()
        if not value:
            continue
        if not _PLAIN_VALUE.match(value):
            return {}, "%s may hold letters, digits and . _ : @ / - only, up to 200 characters" % name
        clean[name] = value
    return clean, ""


def allowance_of(item):
    """The name the policy and the usage snapshot know a registry entry by.

    The registry calls the subscription lane `opencode` and everything else calls it `opencode-go`;
    `nvidia_nim` is `nim`. A few entries differ, and one of them is the paid lane, which is why the first
    card to key by `id` alone was also the first to print a working lane as off (rig-panel-81). Written once here so the two readers in this file cannot
    drift apart; the gateway's own tools each carry their own copy of this expression, which is a
    separate question this file cannot answer for them.
    """
    item = item or {}
    return item.get("allowance") or item.get("id") or ""
LEAD_KINDS = ("split", "review", "scout")


def lead_spend(snapshot, item):
    """What the lane `lead` spent through this provider, per caller kind: `{"day_usd", "week_usd", "kinds":
    {"split": {"calls", "usd"}, ...}}`, or None when the lane was not called through it.

    Read from the gateway's own snapshot (`usage.json` `lead`, written by `model-usage-json` from the spend log:
    one row per caller and provider), matched on any of the names the provider goes by. A caller that is none of
    the three kinds is shown as `other`, so the figures add up to the lane's total.
    """
    lead = (snapshot or {}).get("lead") or {}
    names = {str(item.get("id") or ""), str(item.get("allowance") or ""), *(str(a) for a in item.get("aliases") or ()),
             str(item.get("id") or "").replace("_", "")} - {""}
    day = [row for row in (lead.get("day") or []) if str(row.get("provider") or "") in names]
    week = [row for row in (lead.get("week") or []) if str(row.get("provider") or "") in names]
    if not day and not week:
        return None
    kinds = {}
    for row in day:
        kind = str(row.get("kind") or "other")
        slot = kinds.setdefault(kind, {"calls": 0, "usd": 0.0})
        slot["calls"] += int(row.get("calls") or 0)
        slot["usd"] = round(slot["usd"] + float(row.get("spend") or 0), 4)
    for kind in LEAD_KINDS:
        kinds.setdefault(kind, {"calls": 0, "usd": 0.0})
    return {"day_usd": round(sum(float(r.get("spend") or 0) for r in day), 4),
            "week_usd": round(sum(float(r.get("spend") or 0) for r in week), 4), "kinds": kinds}


def lead_place(snapshot, item):
    """The provider's place in the `lead` lane as the planner wrote it (usage.json `lead.queue`, `place` 1 = the head's provider), matched on any of
    its names; None when the snapshot lists it with nothing written, or not at all (the page then shows the policy's order)."""
    names = {str(item.get("id") or ""), str(item.get("allowance") or ""), *(str(a) for a in item.get("aliases") or ())} - {""}
    for row in (((snapshot or {}).get("lead") or {}).get("queue") or []):
        if isinstance(row, dict) and str(row.get("provider") or "") in names:
            place = row.get("place")
            return place if isinstance(place, int) and not isinstance(place, bool) else None
    return None


def last_chance_spend(snapshot, item):
    """What the queue spent through this provider: `{"day": {...}, "week": {...}, "rooms": [...]}` or None.

    Read from the gateway's own snapshot (`usage.json` `last_chance`, written by `model-usage-json` from the
    spend log), matched on any of the names the provider goes by. Each room row names the rung that put
    the room on the queue, so the card can say who spent it and why.
    """
    lc = (snapshot or {}).get("last_chance") or {}
    names = {str(item.get("id") or ""), str(item.get("allowance") or ""), *(str(a) for a in item.get("aliases") or ()),
             str(item.get("id") or "").replace("_", "")} - {""}
    rooms = [row for row in (lc.get("day") or []) if str(row.get("provider") or "") in names]
    week = [row for row in (lc.get("week") or []) if str(row.get("provider") or "") in names]
    if not rooms and not week:
        return None
    return {"day_usd": round(sum(float(r.get("spend") or 0) for r in rooms), 4),
            "day_calls": sum(int(r.get("calls") or 0) for r in rooms),
            "week_usd": round(sum(float(r.get("spend") or 0) for r in week), 4),
            "rooms": [{"room": str(r.get("room") or "?")[:8], "rung": str(r.get("rung") or ""),
                       "calls": int(r.get("calls") or 0), "usd": round(float(r.get("spend") or 0), 4)}
                      for r in rooms][:6]}


def _registry():
    """(the providers registry, "") or ({}, what is wrong with it)."""
    return _carried.read_carried(_legacy_panel.REGISTRY_FILE)


def _names(policy, key):
    """The names a policy list (`enabled`, `free_providers`) holds, as a set; empty when the
    policy has no such list or is not a mapping."""
    raw = (policy or {}).get(key) if isinstance(policy, dict) else None
    return {str(name) for name in raw} if isinstance(raw, list) else set()


def _money_ceiling(policy, names):
    """The owner's daily money ceiling for an account (`paid_daily_usd` of the policy), in dollars, else None: the figure the gateway holds the
    account at (`quota-watch` measures it against the spend log, the quota gate holds a spent one until the provider's own day resets: the
    gateway's `day_window`, published as `allowances[].resets_at` / `day_label`, which the page shows)."""
    raw = (policy or {}).get("paid_daily_usd") if isinstance(policy, dict) else None
    for name in names:
        value = raw.get(name) if isinstance(raw, dict) else None
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
            return float(value)
    return None


def provider_key():
    """The gateway's public key as base64 DER, or ("", why) - and never a key that is not the pinned one.

    A PEM body already is the base64 of the DER, so the armour is simply stripped and the page decodes
    what it gets. The hash is deliberately NOT returned: the page holds the pin from its own document,
    and a hash served alongside the key it describes would only ever agree with itself.
    """
    armoured = _fs.read_text(_legacy_panel.PUBLIC_KEY)
    if not armoured:
        return "", "the gateway has not published its public key yet"
    body = "".join(line.strip() for line in armoured.splitlines()
                   if line.strip() and not line.strip().startswith("-----"))
    try:
        der = base64.b64decode(body, validate=True)
    except Exception as error:                                     # noqa: BLE001
        return "", "the published public key is not valid base64: %s" % str(error)[:70]
    got = hashlib.sha256(der).hexdigest()
    if got != _legacy_panel.PROVIDER_KEY_PIN:
        # Refused rather than warned about. The only thing a key box can do with an unpinned key is
        # encrypt a provider key to it, which is the whole of the harm.
        return "", ("the published public key is not the pinned one (sha256 %s…, expected %s…) - a key "
                    "sent now would be readable by whoever substituted it, so the box is closed. Check "
                    "the mirror and re-run provider-request-carry."
                    % (got[:16], _legacy_panel.PROVIDER_KEY_PIN[:16]))
    return body, ""
def provider_key_block(published):
    """Bytes in one RSA block for the published key: a ciphertext must be exactly that long."""
    if published in _legacy_panel._KEY_BLOCK:
        return _legacy_panel._KEY_BLOCK[published]
    done = subprocess.run(["openssl", "pkey", "-pubin", "-noout", "-text"],
                          input=("-----BEGIN PUBLIC KEY-----\n%s\n-----END PUBLIC KEY-----\n"
                                 % published).encode(), capture_output=True, timeout=30)
    found = re.search(r"Public-Key: \((\d+) bit\)", (done.stdout or b"").decode("utf-8", "replace"))
    _legacy_panel._KEY_BLOCK[published] = ((int(found.group(1)) + 7) // 8) if found else 0
    return _legacy_panel._KEY_BLOCK[published]
def dash_providers():
    """Every provider the registry knows, with what the gateway's own snapshot says it did today."""
    def produce():
        # `can_write` used to mean "a file called provider-request.pub exists". It now means "the
        # published key is the one this panel pins", and the page prints the reason when it is not.
        published, why_not = provider_key()
        out = {"rows": [], "error": "", "can_write": bool(published), "can_write_why": why_not}
        registry, why = _registry()
        if why:
            out["error"] = "the registry could not be read: %s" % why
            return out
        out["registry_warning"] = _carried.registry_warning(registry, time.time())      # a copy no publisher has touched for a day
        out["caps"] = registry.get("caps") or {}
        # The class definitions travel too: their one-line explanations belong to the registry, so the page
        # shows what is true rather than what it was told once.
        out["classes"] = registry.get("classes") or {}
        out["tags"] = registry.get("tags") or {}
        out["access"] = registry.get("access") or {}
        # The policy the gateway actually uses: the lane setting (`rigcore.panel.lane_setting` reads `lanes:` first, the old blocks for a
        # provider it does not name) and the thresholds `provider_view` reads; empty means defaults.
        policy = _stores.mirror_yaml("providers.yaml", {})                # nothing shows as set when it is not there

        # What the gateway says about each provider: whether a key exists at all, and what happened
        # today. Traffic alone cannot tell "no key" from "key, nothing routed yet".
        state = _stores.mirror_json("providers-state.json", {}).get("providers") or {}      # else fall back to traffic
        # What the plan really did with each basket (model-plan's plan-membership.json, carried by litellm-usage-push); a missing
        # or unreadable file is None, which the card words as "the plan has not published its lanes".
        plan_doc = _stores.mirror_json("plan-membership.json", None)
        plan_doc = plan_doc if isinstance(plan_doc, dict) and isinstance(plan_doc.get("providers"), dict) else None
        # what each model's own 429s said its plan gives (quota_gate's one limits file, carried here by litellm-usage-push)
        limits_store = _stores.mirror_json("model-limits.json", {})                # nothing learned shows nothing
        # The sign-in half of that snapshot, asked live instead of waited for. `providers-state.json` is
        # written on the gateway and reaches this host on the carrier's own cycle, so a sign-in the
        # operator had just completed went on showing "not added" here for up to two minutes - and a
        # pending device code, whose whole life is fifteen minutes, was reported through a two-minute
        # pipe. One cheap call each, short timeout, and the file underneath as the fallback.
        signin_live, signin_via, signin_why = {}, {}, {}
        for signin_id in _carried.signin_providers(registry):
            code, body, why = _legacy_panel.rig_api("status", signin_id, timeout=8)
            if code == 200 and body.get("ok"):
                signin_live[signin_id] = {
                    key: value for key, value in body.items()
                    if key in ("state", "account", "age_s", "user_code", "verification_uri",
                               "expires_in", "elapsed_s", "detail")}
                signin_via[signin_id] = "rig-api"
            else:
                # Two fields, not one sentence: the card has room for the source and not for a urlopen
                # error, and the reason still has to be readable somewhere rather than dropped.
                signin_via[signin_id] = "providers-state.json"
                signin_why[signin_id] = why

        live = {}
        # Through `usage_snapshot()` like every other reader of this file: it is the one place that
        # checks the version and spells the fields one way, and a second private open here is exactly
        # the arrangement that let two cards answer one question differently.
        snapshot = _dash_tables.usage_snapshot()
        holds = _allowance.holds_of(snapshot, time.time())                       # models the gateway holds now, by allowance basket
        waiting = _mirror_json("quota-replan.json").get("waiting") or {}         # providers the replanner waits for
        for row in snapshot.get("allowances") or []:
            live.setdefault(str(row.get("provider") or ""), []).append(row)
        full_catalogue = _mirror_json("model-catalog.json").get("models") or {}      # with prices: the split of free and paid models

        # any result the gateway sent back - read before the rows, because a card needs to know whether discovery already ran for it
        results = []
        skipped = 0
        try:
            here = _fs.names(_legacy_panel.REQUEST_DIR, ".result.json")
            here.sort(key=lambda n: os.path.getmtime(os.path.join(_legacy_panel.REQUEST_DIR, n)))
            for name in here[-40:]:
                if not name.endswith(".result.json"):
                    continue
                path = os.path.join(_legacy_panel.REQUEST_DIR, name)
                try:
                    # A file that arrived mid-sync is empty; a note about something that already happened
                    # must never cost the page. Four of these answered nothing at all instead of the block.
                    if os.path.getsize(path) == 0:
                        skipped += 1
                        continue
                    row = _fs.read_json(path, None, dict)
                    if row is None:
                        skipped += 1
                    else:
                        results.append(row)
                except OSError:                                    # unreadable is not fatal
                    skipped += 1
        except OSError:
            pass
        # The newest answer for each provider goes on its own row: a refusal used to live only in the
        # list at the bottom of the page and in a toast, so it was gone by the time anyone looked.
        newest = {}
        for result in results:
            if result.get("action") in ("check", "apply", "set_base", "remove", "remove_key"):
                newest[str(result.get("provider") or "")] = result

        for item in registry.get("providers") or []:
            # The snapshot keys allowances by basket, not by LiteLLM id: `nim`, not `nvidia_nim`. Computed
            # once and carried on the row as `allowance`, rather than re-derived by each reader of this
            # row - the page's own services card used to key its paid-lane lookup by `id` alone and missed
            # `opencode` (allowance `opencode-go`), falling back to a signal answering a different
            # question, so a live-and-paid lane read as off. A few entries have `allowance != id`; the
            # others (`nvidia_nim`) are free lanes, which is why only this one was visible.
            alias = allowance_of(item)
            rows = live.get(alias) or []
            calls = sum(int(row.get("calls") or 0) for row in rows)
            failed = sum(int(row.get("failed") or 0) for row in rows)
            percent = max([float(row.get("percent") or 0) for row in rows] or [0])
            # A subscription (the registry's adapter, or the gateway's own quota reading): its models are prepaid and its paid switch is the
            # subscription's on/off. One answer here, carried on the row, for the split, the recommendation and the state rule.
            flat = _view.flat_billing(item, (state.get(item["id"]) or {}).get("quota"))
            # Discovery ran for it already (the last apply's own `discovery: ...` line) and the catalogue is still empty: Save cannot help.
            tried = any(str(line).startswith("discovery:") for line in (newest.get(item["id"]) or {}).get("did") or [])
            # What the rig recommends for its two price classes: the gateway's one recommender (`lane_policy.recommend_for`), published
            # per provider in providers-state.json - never worked out a second time here. None until the gateway has published it.
            recommended = (state.get(item["id"]) or {}).get("recommended")
            lane_view = _lanes.lane_view(policy, item, recommended)
            row = {
                "id": item["id"], "allowance": alias, "name": item.get("name") or item["id"],
                "env": item.get("env") or [], "env_plain": item.get("env_plain") or [], "free": bool(item.get("free")),
                "declared": bool(item.get("installed")),
                "seen": bool(rows), "models": len(rows),
                # How many of them are free to use and how many are priced or of unknown price (both paid): the card's lines about
                # its free models and its priced ones, and whether the paid switch gates the latter.
                "model_split": _models.price_split(full_catalogue.get(alias)),
                # Which lanes its free models and its priced ones should be offered to, from what the gateway knows about it (one rule, no
                # provider named: `lane_policy.recommend_for` on the gateway). Shown beside the setting and applied by its tap.
                "recommended": recommended,
                # From the gateway, not guessed: not_added | waiting | working | failing.
                "state": (state.get(item["id"]) or {}).get("state")
                         or ("working" if rows else "not_added"),
                "key_present": (state.get(item["id"]) or {}).get("key_present"),
                "in_catalogue": (state.get(item["id"]) or {}).get("in_catalogue", 0),
                # What the state rule needs to know whether "save" can change anything
                # (rigcore.panel.provider_state): is it in `enabled`, a flat-rate subscription kept off on
                # purpose, can discovery list its models at all, and - Copilot - its plan and what is left.
                "enabled": bool({alias, item["id"]} & _names(policy, "enabled")),
                # A flat-rate subscription is the registry's statement (the adapter's quota billing) or the gateway's quota reading, not a policy list.
                "flat_rate": flat, "discovery_tried": tried,
                # The policy's word for "free", not the registry's `free` (which disagrees with it on
                # providers the policy treats as free): a free provider that is off needs switching on, a
                # paid one is off because somebody chose it.
                "free_provider": bool({alias, item["id"]} & _names(policy, "free_providers")),
                # What the plan really did with it (plan-membership.json, keyed by basket): its lanes and why_none, or
                # None when the plan has not published the file, so the card never invents lanes.
                "plan": plan_doc.get("providers", {}).get(alias, {}) if plan_doc else None,
                "plan_written": plan_doc.get("written") if plan_doc else None,
                "listable": bool(((out.get("classes") or {}).get(item.get("class") or "") or {}).get("discoverable")
                                 or item.get("models") or ((item.get("adapter") or {}).get("signin") or {}).get("listing")),
                "quota": (state.get(item["id"]) or {}).get("quota") or None,
                # How its models stand on tool calling: measured, inherited from the same model elsewhere (not yet shown), refused.
                "tools": (state.get(item["id"]) or {}).get("tools") or None,
                "learned": _view.learned_for(limits_store, item),
                "last_error": (state.get(item["id"]) or {}).get("last_error") or "",
                "note": (state.get(item["id"]) or {}).get("note") or "",
                "api_base": item.get("api_base") or "",
                "calls": calls, "failed": failed, "percent": round(percent, 1),
                # When the provider's own day ends (the gateway's `day_window`, published as `allowances[].resets_at`): the card's reset estimate
                # for a daily refusal is this, not a UTC midnight the provider does not use.
                "day_resets_at": next((int(r["resets_at"]) for r in rows if isinstance(r.get("resets_at"), (int, float)) and r["resets_at"] > 0), None),
                "day_label": next((str(r["day_label"]) for r in rows if r.get("day_label")), ""),      # the same day in words (`allowances[].day_label`)
                "request_cap": max([int(row.get("request_cap") or 0) for row in rows] or [0]),
                "rpm": max([int(row.get("rpm") or 0) for row in rows] or [0]),
                "description": item.get("description") if isinstance(item.get("description"), dict) else None,   # {uk, en}: one line the owner reads
                "why": item.get("why") or "", "limits_doc": item.get("limits_doc") or "",
                # The registry's adapter keys (headers, body, quota, reset, signin, listing, ...) with each one's reason: what is special about how
                # the gateway talks to it, shown, never edited here (`provider_state.adapter_chips`).
                "adapter": _view.adapter_chips(item),
                # Where a person gets a key, what to do instead when there is no key to paste, and the
                # host upstream actually answers on. None of these reached the page, so adding a
                # provider meant looking its console up by hand.
                "key_url": item.get("key_url") or "",
                "credential": item.get("credential") or "",
                # How to obtain the credential where a text box makes no sense: a device-flow sign-in
                # (Copilot, Codex), a service-account file (Vertex) or two values plus a deployment name
                # (Azure, Bedrock). Five providers carry it; without it the card says "not added" and
                # leaves the reader with nowhere to go.
                "key_how": item.get("key_how") or "",
                "api_base_alt": item.get("api_base_alt") or "",
                "api_base_alt_note": item.get("api_base_alt_note") or "",
                # What it costs and what it speaks, which is the question a reader arrives with - the
                # class answers a different one, and the page no longer groups by it. `access` is one of
                # six values from the registry and replaces the `free` boolean, which was one answer to
                # six questions and disagreed with the registry on 22 of the 49; `tags` is the small
                # vocabulary the page turns into filter chips.
                "access": item.get("access") or "",
                "tags": item.get("tags") or [],
                # `klass`, not `class`: the page reads it as a property, and `class` is a JavaScript keyword
                # in that position often enough to be worth avoiding.
                "klass": item.get("class") or "other",
                # The documented limits for THIS provider - the page offers these as the defaults instead
                # of one generic number for all twenty.
                "limits": item.get("limits") or {},
                # What the OWNER set, apart from what the provider publishes (`limits`): the one figure that is enforced (None: no ceiling).
                "money_day": _money_ceiling(policy, (alias, item["id"])),
                # The lane setting: where its free models and its priced ones may be used, who chose it, and what the rig
                # recommends (`lane_setting.lane_view`). `paid_on`, `last_chance` and `lead` are the old views of it, derived.
                "lanes_setting": lane_view,
                "paid_on": lane_view["paid"]["value"] != "off",
                "last_chance": lane_view["last_chance"], "last_chance_order": lane_view["order"],
                "last_chance_spend": last_chance_spend(snapshot, item),
                "lead": lane_view["lead"], "lead_order": lane_view["order"],
                # where the provider stands in the lane as the planner WROTE it (usage.json `lead.queue[].place`, 1 = the head's provider; None: marked, nothing written)
                "lead_place": lead_place(snapshot, item),
                # the owner's money ceiling and the end of the provider's own day, as the core publishes it (providers-state `money_ceiling`)
                "money_ceiling": (state.get(item["id"]) or {}).get("money_ceiling") or None,
                "lead_spend": lead_spend(snapshot, item),
                # Spent until a reset, or some of its models held now (`rigcore.panel.allowance`, also the Now page's quota block).
                "allowance_state": _allowance.reading((state.get(item["id"]) or {}).get("quota"), holds.get(alias),
                                                waiting.get(alias), time.time()),
                "secret": item.get("secret") is not False,
                # rig-panel-75: pending | signed-in | no-plan | absent, account and age - straight off
                # providers-state.json, never a new round trip to ask for it. Only github_copilot and
                # openai_codex ever carry this (SIGNIN_PROVIDERS on the page gates on the same two ids);
                # `auth` travels too because the registry also marks `vertex` connected_account and the
                # page must not offer a sign-in button for a provider that is a file to place, not a flow.
                "auth": item.get("auth") or "",
                "signin": (state.get(item["id"]) or {}).get("signin") or None,
                # Only with 2+ keys: [{slot, name, invalid, code, error}] from the gateway's row - names, never values.
                "keys": (state.get(item["id"]) or {}).get("keys") or None,
            }
            # And the live answer over the top of it, where there is one. The state, the key and the note
            # are recomputed from it with the same mapping `provider-state` uses when it writes the file,
            # so the pill on the card cannot disagree with itself depending on which source answered.
            if item["id"] in _carried.signin_providers(registry):
                row["signin_via"] = signin_via.get(item["id"], "")
                row["signin_why"] = signin_why.get(item["id"], "")
            fresh = signin_live.get(item["id"])
            if fresh:
                row["signin"] = fresh
                row["key_present"] = fresh.get("state") == "signed-in"
                row["state"] = {"signed-in": "working", "pending": "waiting", "no-plan": "failing",
                                "absent": "not_added"}.get(fresh.get("state"), "not_added")
                if row["state"] == "working" and not calls:
                    # Signed in and nothing has routed through it yet: the same distinction
                    # `provider-state` draws, and the reason it is worth drawing is that "working" on a
                    # lane that has never carried a request is a claim nobody has tested.
                    row["state"] = "waiting"
                    # And the same second distinction `provider-state` now draws too (measured on
                    # `github_copilot`, 2026-09-15: signed in 22h+, `in_catalogue: 0`, permanently
                    # "waiting" with no way for a reader to tell that apart from a lane one probe away
                    # from `working`). This overwrites whatever note the file-based snapshot above set,
                    # because the live path answered and must not show a stale sentence next to a fresh
                    # state.
                    account_note = ("signed in as %s" % fresh.get("account")) if fresh.get("account") \
                                   else "signed in"
                    row["note"] = account_note + (
                        "; nothing has routed here yet" if row.get("in_catalogue")
                        else ("; not yet added to the model list - press Save to route it" if row["listable"]
                              else "; the rig cannot list its models yet"))
                if fresh.get("state") == "no-plan":
                    row["last_error"] = str(fresh.get("detail") or "no active plan on that account")[:120]
            # One state chip, one reason and the owner flag, from one rule (rigcore.panel.provider_state).
            row.update(_view.provider_view(row, policy))
            out["rows"].append(row)
        # the ones already carrying traffic first, then the ones worth adding
        out["rows"].sort(key=lambda row: (not row["seen"], not row["free"], row["name"].lower()))
        # For the dashboard: the ones actually carrying traffic. Fourteen rows of zeros took a screenful
        # and said nothing; the rest live on /providers, where they can be configured.
        out["in_use"] = [row for row in out["rows"]
                         if row.get("state") in ("working", "failing", "key_invalid") or row["seen"]]
        out["idle_count"] = len(out["rows"]) - len(out["in_use"])
        out["results_skipped"] = skipped
        out["results"] = results
        for row in out["rows"]:
            result = newest.get(row["id"])
            if result:
                row["last_result"] = {"ok": bool(result.get("ok")), "action": result.get("action"),
                                      "written": result.get("written"),
                                      "error": str(result.get("error") or "")[:240],
                                      "route": result.get("route") or None,
                                      # {NAME: {state, detail}} per extra key, when the provider holds several (names only)
                                      "key_routes": result.get("key_routes") or None,
                                      # What the gateway did, in its own words (the last-chance line is
                                      # the result of the save the owner just pressed).
                                      "did": [str(line)[:200] for line in (result.get("did") or [])][:8]}
        return out
    return _legacy_panel.cached("dash_providers", 60, produce)
def provider_request(data):
    """Write one request for the gateway to pull. Returns (payload, status)."""
    provider = str(data.get("provider") or "")
    # `action_kind` is what the page has always sent; `action` is what the request file is called and
    # what anybody writing one by hand will reach for. Accepting both costs one `or`.
    action = str(data.get("action_kind") or data.get("action") or "check")
    if action not in ("check", "apply", "remove", "remove_key", "set_base", "signin_start", "signin_forget"):
        return {"ok": False, "error": "action must be check, apply, remove, remove_key, set_base, signin_start "
                                      "or signin_forget"}, 400
    registry, why = _registry()
    if why:
        return {"ok": False, "error": "no registry: %s" % why}, 500
    known = {item["id"]: item for item in registry.get("providers") or []}
    if provider not in known:
        return {"ok": False, "error": "no provider `%s` in the registry" % provider_label(provider)}, 400

    # ── the two sign-in verbs go straight at the gateway (owner decision, 2026-09-14) ──
    #
    # Neither carries a secret inward and neither gets one back, so neither has any business on the
    # encrypted relay: a device code is public by design and arrives useless to anyone who cannot also
    # authorise it from the account holder's own browser. The relay stays as the fallback so that a
    # gateway which is not answering costs two minutes rather than the feature, and the answer always
    # says which of the two served it - a slow path that nobody can see is a slow path nobody fixes.
    api_error = ""
    if action in ("signin_start", "signin_forget"):
        code, body, why = _legacy_panel.rig_api("start" if action == "signin_start" else "forget", provider)
        if code == 200 and body.get("ok"):
            _legacy_panel._CACHE.pop("dash_providers", None)
            answer = {key: value for key, value in body.items() if key != "served_by"}
            answer.update({"ok": True, "provider": provider, "action": action, "via": "rig-api",
                           "note": "the gateway answered directly"})
            return answer, 200
        if code in (502, 504):
            # The API is there and the tool behind it failed or timed out. Queueing the same request onto
            # the relay reaches that same tool through `provider-apply` and would fail again two minutes
            # later - so this is reported now rather than made slower.
            return {"ok": False, "provider": provider, "action": action, "via": "rig-api",
                    "error": str(body.get("error") or why or "the gateway refused")[:200]}, 502
        # 0 (nothing answered), 401 (this panel's token is missing or stale), 404, 503: the relay can
        # still do this, so it does.
        api_error = why or "the gateway's API did not answer"

    request = {"provider": provider, "action": action, "written": int(time.time()),
               "from": "panel"}
    # The registry's `caps` block is the same spec the page rendered these fields from, so the min/max
    # refused here and the min/max offered there cannot drift apart.
    caps_spec = registry.get("caps") or {}

    def number(key, value, cast):
        """One limit, cast and range-checked against the registry. Returns (value, "") or (None, why)."""
        try:
            got = cast(value)
        except (TypeError, ValueError):
            return None, "%s is not a number" % key
        spec = caps_spec.get(key) or {}
        low, high = spec.get("min"), spec.get("max")
        if low is not None and got < low:
            return None, "%s must be at least %s" % (key, low)
        if high is not None and got > high:
            return None, "%s must be at most %s" % (key, high)
        return got, ""

    # Four limits, not three. `capacity` - what the provider itself gives - was rendered, filled in and
    # then dropped here, which is the whole of "the field does nothing".
    for key in ("provider_rpm", "provider_tpm", "provider_request_cap", "capacity"):
        if data.get(key) not in (None, ""):
            got, why = number(key, data[key], int)
            if why:
                return {"ok": False, "error": why}, 400
            request[key] = got
    # The owner's money ceiling for a day: the gateway measures it against the spend log and holds the account out of every lane once it is
    # reached. The registry spec gives the range (a float: half a dollar is a real answer); an explicit null takes the ceiling away - the
    # page sends it for a box the owner emptied, an untouched box sends nothing.
    if "usd_day" in data and data["usd_day"] in (None, ""):
        request["usd_day"] = None
    elif data.get("usd_day") not in (None, ""):
        got, why = number("usd_day", data["usd_day"], float)
        if why:
            return {"ok": False, "error": why}, 400
        request["usd_day"] = got
    # rig-panel-2026-10-06: ONE lane setting per price class replaces the paid switch, the last-chance mark and the lead mark. The gateway
    # (`provider-apply`) keys it by allowance basket and records a class as the owner's unless `lanes_owner` is false (the "apply the
    # recommendation" tap). A class may be left out; False is a value for `lanes_owner`, an absent order is not sent.
    old = [key for key in ("paid", "last_chance", "lead", "last_chance_order", "lead_order") if data.get(key) is not None]
    if old:
        return {"ok": False, "error": "`%s` is replaced by `lanes` ({free, paid}: all | strong_last | last | off)" % old[0]}, 400
    if data.get("lanes") is not None:
        lanes = data["lanes"]
        values = {kind: _lanes.norm(lanes.get(kind)) for kind in _lanes.KINDS if isinstance(lanes, dict) and kind in lanes}
        if not isinstance(lanes, dict) or not values or set(lanes) - set(_lanes.KINDS) or None in values.values():
            return {"ok": False, "error": "lanes must be {free, paid}, each one of %s" % ", ".join(_lanes.VALUES)}, 400
        request["lanes"] = values
        if data.get("lanes_owner") is not None:
            request["lanes_owner"] = bool(data["lanes_owner"])
        if data.get("lanes_order") not in (None, ""):
            try:
                place = int(data["lanes_order"])
            except (TypeError, ValueError):
                return {"ok": False, "error": "lanes_order is not a number"}, 400
            if not 1 <= place <= 99:
                return {"ok": False, "error": "lanes_order must be between 1 and 99"}, 400
            request["lanes_order"] = place
    if action == "remove_key":
        # One extra key of a provider that holds several (the gateway moves the later ones down and refuses the only
        # key - that is `remove`). The slot is a number, never a name: no secret name travels in this request.
        try:
            slot = int(data.get("slot"))
        except (TypeError, ValueError):
            return {"ok": False, "error": "remove_key needs `slot`, the number of the key (1-9)"}, 400
        if not 1 <= slot <= 9:
            return {"ok": False, "error": "slot must be between 1 and 9"}, 400
        request["slot"] = slot
    if data.get("checked_token"):
        request["checked_token"] = str(data["checked_token"])
    if action == "set_base":
        # The gateway is the authority on what a local provider may point at - it refuses a public
        # address and it tries the endpoint once. This only refuses what cannot be a URL at all, so a
        # typo does not cost a two-minute round trip to find out.
        base = str(data.get("api_base") or "").strip()
        if not base.startswith(("http://", "https://")) or len(base) < 12:
            return {"ok": False, "error": "an endpoint must start with http:// or https://"}, 400
        request["api_base"] = base

    # A plaintext key is refused outright. The page encrypts in the browser now, and accepting
    # `secret` "just in case" would keep the old path alive with no way to tell whether anything still
    # used it. Anyone driving this endpoint by hand gets a sentence saying what to send instead.
    if data.get("secret"):
        return {"ok": False, "error": "this panel does not encrypt keys any more: the page encrypts to "
                                      "the gateway's public key and sends `secret_enc`. A plaintext "
                                      "`secret` is refused - open /providers over https and use the box."}, 400

    # One ciphertext per secret name. `secret_enc` is the old single box (the gateway files it under the
    # provider's first secret name); `secrets_enc` is `{NAME: ciphertext}` for a provider with several.
    # Each is checked the same way, and a name the registry does not list as a secret is refused.
    secret = str(data.get("secret_enc") or "")
    named = data.get("secrets_enc") or {}
    if not isinstance(named, dict):
        return {"ok": False, "error": "secrets_enc must be {NAME: ciphertext}"}, 400
    for name in named:
        if name not in secret_names(known[provider]):
            return {"ok": False, "error": "`%s` is not a secret setting of %s" % (provider_label(name), provider)}, 400
    named = {name: str(cipher) for name, cipher in named.items() if cipher}
    # One more account: the provider's whole credential set - every setting its card asks for, the secrets encrypted exactly
    # like `secrets_enc` and the plain ones checked like `plain`, named as the first account's. The gateway files it whole in
    # the first free slot (every name with `_n`), so the panel never names a slot. It rides an `apply` request as `add_account`.
    account = data.get("add_account") or None
    account_secrets, account_plain = {}, {}
    if account is not None:
        if action != "apply":
            return {"ok": False, "error": "add_account goes with action apply"}, 400
        if not isinstance(account, dict) or not isinstance(account.get("secrets_enc") or {}, dict):
            return {"ok": False, "error": "add_account must be {secrets_enc: {NAME: ciphertext}, plain: {NAME: value}}"}, 400
        for name, cipher in (account.get("secrets_enc") or {}).items():
            if name not in secret_names(known[provider]):
                return {"ok": False, "error": "`%s` is not a secret setting of %s" % (provider_label(name), provider)}, 400
            if cipher:
                account_secrets[name] = str(cipher)
        account_plain, why = _plain_settings(account.get("plain") or {}, known[provider], provider)
        if why:
            return {"ok": False, "error": why}, 400
        missing = [name for name in known[provider].get("env") or [] if name not in account_secrets and name not in account_plain]
        if missing:
            return {"ok": False, "error": "a new account needs every setting of %s; missing: %s"
                                          % (provider, ", ".join(provider_label(name) for name in missing))}, 400
    if secret or named or account_secrets:
        published, why_not = provider_key()
        if why_not:
            # Refusing is the point: without a key this panel trusts, the only way to send a provider
            # key would be to a key nobody has checked.
            return {"ok": False, "error": why_not}, 409
        block = provider_key_block(published)
        for cipher in ([secret] if secret else []) + list(named.values()) + list(account_secrets.values()):
            try:
                raw = base64.b64decode(cipher, validate=True)
            except Exception:                                      # noqa: BLE001
                return {"ok": False, "error": "the encrypted key is not base64"}, 400
            # Exactly one RSA block for the published key - 384 bytes at 3072 bits. Anything else was not
            # produced by encrypting to this key, and is refused here rather than carried to the gateway to
            # fail there twenty minutes later.
            if block and len(raw) != block:
                return {"ok": False, "error": "the encrypted key is %d bytes, not the %d one RSA block for "
                                              "the published key" % (len(raw), block)}, 400
        # The field in the request file stays `secret`: it has always held the
        # ciphertext, and the carrier and the gateway read it by that name. Only the
        # browser -> panel field is new, because only there did the meaning change.
        if secret:
            request["secret"] = secret
        if named:
            request["secrets"] = named
    if account is not None:
        request["add_account"] = {"secrets": account_secrets, "plain": account_plain}

    clean, why = _plain_settings(data.get("plain") or {}, known[provider], provider)
    if why:
        return {"ok": False, "error": why}, 400
    if clean:
        request["plain"] = clean

    try:
        name = "%s-%d.json" % (provider, int(time.time()))
        _fs.write_json(os.path.join(_legacy_panel.REQUEST_DIR, name), request, ensure_ascii=False, indent=1)
    except OSError as error:
        return {"ok": False, "error": "the request was not written: %s" % error}, 500
    _legacy_panel._CACHE.pop("dash_providers", None)
    answer = {"ok": True, "request": name, "encrypted": bool(request.get("secret") or request.get("secrets") or account_secrets),
              "via": "relay",
              "note": "the gateway picks it up within two minutes and writes a result next to it"}
    if api_error:
        # Only a sign-in can arrive here with this set, and only because the direct API did not work.
        # Said out loud in the answer the page renders, so "this took two minutes" has a reason attached.
        answer["api_error"] = api_error
        answer["note"] = ("the gateway's control API could not be used (%s), so this went on the file "
                          "relay instead - it is picked up within about two minutes" % api_error)
    return answer, 200
def provider_request_status(name):
    """Where one saved request stands: saved -> picked up -> answered. Returns (payload, status).

    The file relay is the only thing that moves a request, and it moves it on a timer. Three facts are
    readable from this side alone: the request file is still here (not carried yet), it is gone and no
    answer exists (the gateway has it), or the answer file is here. `stalled` says so when none of that
    has changed for ten minutes, so a dead carrier is a sentence on the page and not silence.
    """
    name = str(name or "")
    if not _REQUEST_NAME.match(name):
        return {"ok": False, "error": "not a request name"}, 400
    folder = _legacy_panel.REQUEST_DIR
    now = int(time.time())
    written = int(name.rsplit("-", 1)[1][:-len(".json")])
    answer = {"ok": True, "request": name, "written": written, "now": now}
    result = None
    try:
        path = os.path.join(folder, name[:-len(".json")] + ".result.json")
        if os.path.getsize(path) > 0:
            result = _fs.read_json(path, None, dict)
    except OSError:
        result = None                                              # not arrived, or mid-sync
    if isinstance(result, dict):
        answer["stage"] = "done"
        answer["result"] = {
            "ok": bool(result.get("ok")), "error": str(result.get("error") or "")[:240],
            "did": [str(line)[:240] for line in (result.get("did") or [])][:12],
            "note": str(result.get("note") or "")[:240], "route": result.get("route") or None}
        return answer, 200
    answer["stage"] = "saved" if os.path.exists(os.path.join(folder, name)) else "picked_up"
    answer["stalled"] = now - written > 600
    return answer, 200


def dash_catalogue():
    """Model ids per basket, and nothing else: enough to say whose model a name is."""
    def produce():
        data = _stores.mirror_json("model-catalog.json", None)
        if data is None:
            return {"error": "the catalogue could not be read", "models": {}}
        out = {}
        for basket, items in (data.get("models") or {}).items():
            if not isinstance(items, list):
                continue
            out[basket] = [{"id": str(item.get("id"))} for item in items
                           if isinstance(item, dict) and item.get("id")]
        return {"models": out}
    return _legacy_panel.cached("dash_catalogue", 600, produce)
def dash_accounts():
    """Which of our accounts pays for a route, so a page never has to guess it from the string.

    A route is written `<prefix>/<model>` and neither half is an account name. `gemini/` is LiteLLM's
    prefix for the key in `GEMINI_API_KEY`; the account is the `google` basket. And a model id carries
    its own vendor namespace - `nvidia/nemotron-...`, `qwen/...`, `meta/...` - which is nobody's account:
    measured, 18 of 60 rows in the day table named one of those as the provider.

    Three maps travel, in the order the page must try them:

      `models`    an exact model id -> the one basket that serves it. Built from the catalogue AND from
                  health.json, keeping only the ids where both together name exactly one basket. This is
                  what answers a route with no prefix, and why `nvidia/nemotron-...` can say `nim`.
      `prefixes`  a LiteLLM prefix -> the basket it bills. From the registry's own `prefix` field, and
                  from `usage.json`'s `served_as`, which is what this rig measured rather than declared.
      `shared`    the prefixes that more than one registry entry uses. Twenty of the forty-nine share
                  `openai/`, so that prefix cannot name an account on its own and the page must fall
                  back to `models` for it.

    Whatever these cannot answer gets no provider named at all. A blank is honest; `nvidia` was not.
    """
    def produce():
        out = {"prefixes": {}, "models": {}, "baskets": [], "shared": {}, "error": ""}
        baskets = set()

        # ---- the registry: which prefix belongs to which basket, and which prefixes are shared
        by_prefix = {}
        registry, why = _registry()
        if why:
            out["error"] = "the registry could not be read: %s" % why
        for item in registry.get("providers") or []:
            basket = allowance_of(item)
            if basket:
                baskets.add(str(basket))
            prefix = str(item.get("prefix") or "").strip().strip("/")
            if prefix and basket:
                by_prefix.setdefault(prefix, set()).add(str(basket))
        for prefix, who in by_prefix.items():
            if len(who) == 1:
                out["prefixes"][prefix] = sorted(who)[0]
            else:
                # `openai/` is twenty entries. Recorded as shared so the page knows not to trust it.
                out["shared"][prefix] = sorted(who)

        # ---- what actually happened, which outranks what was declared: `served_as` is the prefix
        # LiteLLM answered under, and it is the only thing that can resolve a shared prefix at all.
        for row in _dash_tables.usage_snapshot().get("allowances") or []:       # the one door, as above
            basket = str(row.get("provider") or "")
            if not basket or basket == "unknown":
                continue
            baskets.add(basket)
            for name in row.get("served_as") or []:
                name = str(name).strip().strip("/")
                if name and name != "unknown":
                    out["prefixes"][name] = basket

        # ---- the basket names the gateway itself uses for its routes
        owners = {}
        health = _fs.read_json(_legacy_panel.HEALTH_FILE, {}, dict)
        for key, row in (health.get("routes") or {}).items():
            if not isinstance(row, dict):
                continue
            basket = str((row or {}).get("basket") or key.split("|")[0])
            model = str((row or {}).get("model") or key.split("|")[-1])
            if basket:
                baskets.add(basket)
            if basket and model:
                owners.setdefault(model, set()).add(basket)

        # ---- the catalogue: every model id each basket serves, vendor namespace and all
        catalogue = _stores.mirror_json("model-catalog.json", {})
        for basket, items in (catalogue.get("models") or {}).items():
            if not isinstance(items, list):
                continue
            baskets.add(str(basket))
            for item in items:
                if not isinstance(item, dict):
                    continue
                mid = str(item.get("id") or "").strip()
                if mid:
                    owners.setdefault(mid, set()).add(str(basket))

        # Only the unanimous ones travel. Where the catalogue and the health snapshot between them name
        # two baskets for the same id - `codestral-latest` is served by `llm7` and by `mistral` - the
        # page must not pick one for the reader.
        out["models"] = {mid: sorted(who)[0] for mid, who in owners.items() if len(who) == 1}
        out["baskets"] = sorted(baskets)
        return out
    # Ten minutes: the registry and the catalogue change when a provider is added, not between draws.
    return _legacy_panel.cached("dash_accounts", 600, produce)


def _mirror_json(name):
    """One file of the gateway's mirror as a dict (`{}` when it is missing or unreadable), cached for a minute: the models table asks for
    every provider in one pass and the files are shared by all of them."""
    def produce():
        return _stores.mirror_json(name, {})                          # a file not carried yet is "nothing known"
    return _legacy_panel.cached("mirror:" + name, 60, produce)


def _deployments():
    """The gateway's deployments (`models.deployments_of` of `stores.gateway_deployments`), cached for five minutes."""
    def produce():
        return _models.deployments_of(_stores.gateway_deployments())
    return _legacy_panel.cached("provider_models:deployments", 300, produce)


def _aliases():
    """The names the gateway exposes (`models.config_aliases` of `stores.gateway_deployments`), cached for five minutes."""
    def produce():
        return _models.config_aliases(_stores.gateway_deployments())
    return _legacy_panel.cached("all_models:aliases", 300, produce)


def _build_all_models():
    """The whole models table (`rigcore.panel.allmodels.build_table`): every provider the registry knows that has models in the catalogue,
    each one `models.provider_models` (the join of catalogue, learned limits, plan lanes, health and written config) plus the names, tool
    verdicts, latency, today's use and holds of the other mirrored files, merged into one row per model. Cached whole; a request only reads it."""
    registry, why = _registry()
    if why:
        return {"error": "no registry: %s" % why}
    cards = dash_providers()
    if cards.get("error"):
        return {"error": cards["error"]}
    cards = {row["id"]: row for row in cards.get("rows") or []}
    now = time.time()
    catalogue = _mirror_json("model-catalog.json")
    plan = _mirror_json("plan-membership.json").get("providers") or {}
    limits, health_file = _mirror_json("model-limits.json"), _mirror_json("health.json")
    health = health_file.get("routes")
    measured = _mirror_json("measured-rating.json").get("models")
    deployments = _deployments()
    generic = _carried.generic_words(registry)           # the prefix words that name no provider: the registry's answer, no literal here
    providers = []
    for item in registry.get("providers") or []:
        basket = allowance_of(item)
        catalog = (catalogue.get("models") or {}).get(basket)
        if not isinstance(catalog, list) or not catalog or item.get("id") not in cards:
            continue
        answer = _models.provider_models(item, catalog, limits, plan.get(basket), health, deployments, now, measured=measured, generic=generic)
        providers.append({"item": item, "prow": cards[item["id"]], "answer": answer, "catalog": catalog})
    usage = _dash_tables.usage_snapshot()
    gateway = str(_legacy_panel.rigconf.get("LITELLM_URL", "") or "").strip().rstrip("/")
    ctx = {"aliases": _aliases(), "bench": _mirror_json("bench-big.json"), "generic": generic,
           "latency": (_mirror_json("reliability.json").get("_latency") or {}).get("deployments") or {},
           "usage_rows": {str(row.get("provider") or ""): row for row in usage.get("allowances") or []},
           "holds": _allowance.holds_of(usage, now), "required": (catalogue.get("policy") or {}).get("require_tool_calls") or [],
           "index": _mirror_json("quality-index.json"), "roles": _mirror_json("guard.json").get("lane_roles"),
           # the gateway's own records of a refused route (`allmodels.refusal_of`): its probe, its health log and the verify in bench-big.json
           "probe": _mirror_json("probe.json"), "health": health if isinstance(health, dict) else {}, "health_at": health_file.get("written"),
           "base_url": gateway + "/v1" if gateway else ""}
    return _all.build_table(providers, ctx, now)


def dash_all_models(query=None):
    """`GET /api/dash/models`: every model as one compact row (the merged rows of every provider that lists it, one chip per provider; see
    `rigcore.panel.allmodels`), which the page's "Models" fold filters and sorts itself. With `?model=<k>` instead: that one model's
    rows at every provider (what a chip's popover shows), fetched when a chip is looked at. `query` is the request's `parse_qs`.
    Returns (payload, status). Built once a minute for all requests, fetched when the fold is opened."""
    built = _legacy_panel.cached("all_models", 60, _build_all_models)
    if built.get("error"):
        return {"ok": False, "error": built["error"]}, 500
    asked = ((query or {}).get("model") or [""])[0]
    if not asked:
        return _all.table(built), 200
    one = _all.detail_of(built, asked)
    return (one, 200) if one else ({"ok": False, "error": "no such model"}, 404)


__all__ = ['allowance_of', 'dash_accounts', 'dash_all_models', 'dash_catalogue', 'dash_providers', 'last_chance_spend', 'lead_spend', 'provider_key', 'provider_key_block', 'provider_label', 'provider_request', 'provider_request_status', 'secret_names']
