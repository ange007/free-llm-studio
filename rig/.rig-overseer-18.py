#!/usr/bin/env python3
"""Once a day, read what the six watchdogs already wrote, and ask one question a threshold cannot ask.

The six watchdogs are the right shape for what they do - `model-health` (10 min), `model-refusals` (10 min),
`model-guard` (45 min), `model-repair` (2 h), `model-widen`/`model-bench-refresh` (nightly). Each answers one
narrow, mechanical question whose answer a threshold can decide. None of them reads *across* a day: two
"done" task files that now disagree with the live config, a stray artifact left behind, a notifier silent for
six days, a claim of "0 dangling links" that had quietly become false - all of those were found by hand, and
all of them are pattern-level rather than threshold-level.

So this is not a seventh measurement. It reads what already exists and spends exactly one LLM request a day
asking what a person would notice.

What it reads (every one of these is written by something else)
--------------------------------------------------------------
* `guard.json`   - `model-guard`'s lane verdicts, `usable_lanes`, `recommended_lane`, any pause;
* `health.json`  - `model-health`'s route table, its `client_faults`, and its `purposes` block, which is the
                   `LiteLLM_SpendLogs` 24 h breakdown by purpose (work / liveness / bench) with refusal
                   counts already computed. **This is the SpendLogs read.** The database is bound to
                   127.0.0.1 on the gateway (104) and there is no psql and no route to it from this host
                   (109) - measured, see the execution log - so re-deriving the query here would have meant
                   opening a new cross-host credential to recompute a number `model-health` already
                   publishes every ten minutes. Reading its answer is both cheaper and the design's own rule.
* `bench-big.json` - `model-bench-refresh`'s nightly big-context and tool-calling measurements;
* `/user/daily/activity` on the gateway - the per-model spend/request/refusal breakdown for today, which is
                   the one SpendLogs-derived cut `health.json` does not carry (it groups by purpose, not by
                   model). Read through the existing restricted `rig-room-keys` reader, whose allowed routes
                   already include it;
* the panel on this host - `/api/tasks`, `/api/dash/rooms`, `/api/dash/routes`;
* `docs/TASKS/` and `docs/TASKS/done/` mtimes against 24 h ago;
* the notifier state this host keeps (`lane-follow.json`, `room-audit.json` announce markers).

What it produces
----------------
1. a **factual digest** - plain numbers, no LLM involved in assembling any of it;
2. a **qualitative section** - one bounded chat completion against `smart-reserve`, handed the digest and
   asked for patterns, explicitly told not to re-derive the numbers it was given;
3. **draft** task files under `docs/TASKS/proposed/` when, and only when, that call names something
   concrete. Never `docs/TASKS/` itself - `_draft_path` refuses to return a path outside `proposed/`, so the
   confirmation gate is structural rather than remembered. Nothing on this rig reads `proposed/`.
4. a Telegram message carrying 1, 2, and the filenames from 3.

What it never does
------------------
Dispatch a room, pause or resume anything, patch a tool, touch `config.yaml`, or write anywhere in
`docs/TASKS/` outside `proposed/`. It has no management credential of its own: its key is scoped to
`/chat/completions` on one model group and is refused everything else (proven live - see the log).

Cost discipline
---------------
**One chat completion per calendar day**, and that is enforced here rather than left to the timer:
`state.json` records the day the qualitative pass last ran, and a second run reuses that answer instead of
paying for a new one. `--force` is the only way to buy a second call, and it says so when it does. The key
itself carries `max_budget` 0.25 USD per `24h` and `rpm_limit` 4 as the backstop.
"""
import argparse
import ast
import datetime
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, "/usr/local/lib/free-llm")
try:
    import room_keys
except Exception as _rk_error:                                     # noqa: BLE001
    room_keys = None
    ROOM_KEYS_WHY = str(_rk_error)[:200]
else:
    ROOM_KEYS_WHY = ""


def _install_user_agent():
    """One identity for every outbound request, the same reason every other tool on this rig does it:
    `Python-urllib/3.x` is answered with 403 by the CDN in front of at least one provider."""
    opener = urllib.request.build_opener()
    opener.addheaders = [("User-Agent", "free-llm/1.0 (+https://github.com/free-llm; model routing gateway)")]
    urllib.request.install_opener(opener)


_install_user_agent()

RIG = os.environ.get("RIG_ROOT", "/mnt/mega/free-llm")
LITELLM_DIR = os.path.join(RIG, "devtools-stacks", "litellm")
GUARD = os.path.join(LITELLM_DIR, "guard.json")
HEALTH = os.path.join(LITELLM_DIR, "health.json")
BENCH_BIG = os.path.join(LITELLM_DIR, "bench-big.json")

TASKS = os.path.join(RIG, "docs", "TASKS")
DONE = os.path.join(TASKS, "done")
# The confirmation gate. It is under the MEGA-synced tree on purpose: this is the same directory the owner
# sees on their own machine, so a draft is visible without anybody logging into this host. A host-local
# path would have made the drafts unreadable in practice and the review gate theatre.
PROPOSED = os.path.join(TASKS, "proposed")

PANEL = os.environ.get("PANEL_URL", "http://localhost:8099")
GATEWAY = os.environ.get("LITELLM_URL", "http://192.168.1.162:4000")

STATE_DIR = "/var/lib/rig-overseer"
STATE = os.path.join(STATE_DIR, "state.json")
KEY_FILE = os.path.join(STATE_DIR, "key")

# Its own key. `smart-reserve` and not `reasoning`: `reasoning` is one of the four lanes `guard.json` lists
# in `usable_lanes` and one of the lanes `canvas-lane-follow` points the agent profiles at, so a room can be
# on it at any moment. Nothing on this rig dispatches a room to `smart-reserve` - only `llm-verify` names it
# - and the key is additionally scoped to that one model group, so this pass structurally cannot take a
# request from a room even if the lane table changes under it.
KEY_ALIAS = "rig-overseer"
KEY_MODELS = ["smart-reserve"]
KEY_ROUTES = ["/chat/completions", "/v1/chat/completions"]
KEY_MAX_BUDGET = 0.25
KEY_BUDGET_DURATION = "24h"
KEY_RPM = 4

LANE = "smart-reserve"
MAX_TOKENS = 1400
WINDOW_HOURS = 24

# Ten minutes for one request, which looks absurd until you measure it: `smart-reserve` is
# nemotron-3-ultra-550b, it emits `reasoning_content` that `max_tokens` does not bound, and the first live
# run took 76.9 s for 2393 completion tokens. The gateway's own per-deployment `timeout: 150` with
# `num_retries` behind it can legitimately exceed four minutes, which is how the second run died at a 240 s
# client limit. There is deliberately NO retry here: the design buys one request a day, so a timeout loses
# the qualitative section for the day and the factual digest goes out regardless.
LLM_TIMEOUT = 600

# A ceiling on how many drafts one day may leave behind. The first live run wrote five, two of which came
# from comparing two digest blocks that cover different windows - so the prompt now says not to, and this
# says that even a correct pass does not get to leave a reading list. `major` findings are kept first.
MAX_DRAFTS = 3

TG_ENV = ("/opt/stacks/oh-telegram/.env", "/etc/litellm/.env")
TG_STATE = "/opt/stacks/oh-telegram/data/state.json"
TG_LIMIT = 3800                                                    # Telegram's own cap is 4096


def say(text=""):
    print(text)
    sys.stdout.flush()


# ---------------------------------------------------------------------------- small readers


def load_json(path, default=None):
    try:
        return json.load(io.open(path, encoding="utf-8"))
    except Exception:                                              # noqa: BLE001 - absence is an answer
        return {} if default is None else default


def save_state(data):
    os.makedirs(STATE_DIR, exist_ok=True)
    tmp = STATE + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, STATE)


def http(url, body=None, headers=None, method=None, timeout=90):
    """(status, text). Never raises: a digest missing one source is worth more than no digest."""
    data = json.dumps(body).encode() if body is not None else None
    head = {"Content-Type": "application/json"}
    head.update(headers or {})
    request = urllib.request.Request(url, data=data, method=method or ("POST" if data else "GET"),
                                     headers=head)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        try:
            return error.code, error.read().decode("utf-8", "replace")
        except Exception:                                          # noqa: BLE001
            return error.code, ""
    except Exception as error:                                      # noqa: BLE001
        return 0, str(error)[:200]


def panel(path):
    """One panel read. Returns the decoded body or None, and says so when it could not."""
    status, said = http(PANEL + path, timeout=120)
    if status != 200:
        say("  [!!] GET %s -> %s %s" % (path, status, said[:120]))
        return None
    try:
        return json.loads(said)
    except ValueError:
        say("  [!!] GET %s -> not JSON (%s)" % (path, said[:80]))
        return None


# ---------------------------------------------------------------------------- the key


def key_value(mint_if_missing=True):
    """This tool's own gateway key, minted once and then reused. Returns "" when it cannot be had.

    Idempotent in the way that matters: the stored value is used if the gateway still recognises it, and a
    stored value the gateway has forgotten (revoked by hand, or a gateway rebuilt) is replaced rather than
    used. The alias is unique on the gateway, so a mint attempt while the alias exists is refused - which is
    exactly why the stale case deletes the alias first, through the restricted reader, before minting.
    """
    stored = ""
    try:
        stored = io.open(KEY_FILE, encoding="utf-8").read().strip()
    except OSError:
        stored = ""

    if stored:
        status, _said = http(GATEWAY + "/key/info", headers={"Authorization": "Bearer " + stored},
                             timeout=30)
        # 200 means the key is live. 401 means the gateway does not know it any more. A 403 means it is
        # live and not allowed that route, which is the scoping working, not a broken key.
        if status in (200, 403):
            return stored
        say("  the stored key is not recognised by the gateway (HTTP %s) - it will be replaced" % status)

    if not mint_if_missing:
        return ""
    if room_keys is None:
        say("  [!!] cannot mint: room_keys is not importable (%s)" % ROOM_KEYS_WHY)
        return ""

    try:
        listing = room_keys.call("/key/list?return_full_object=true&size=100&page=1")
        clash = [row for row in (listing.get("keys") or [])
                 if isinstance(row, dict) and row.get("key_alias") == KEY_ALIAS]
        if clash:
            # Only ever our own alias, and only when we have no usable value for it.
            room_keys.call("/key/delete", {"key_aliases": [KEY_ALIAS]})
            say("  removed the stale `%s` key whose value this host no longer had" % KEY_ALIAS)
        got = room_keys.call("/key/generate", {
            "key_alias": KEY_ALIAS,
            "models": KEY_MODELS,
            "allowed_routes": KEY_ROUTES,
            "max_budget": KEY_MAX_BUDGET,
            "budget_duration": KEY_BUDGET_DURATION,
            "rpm_limit": KEY_RPM,
            "metadata": {"purpose": "one bounded advisory chat completion a day",
                         "installed_by": "rig-overseer-18-a-daily-advisory-pass",
                         "spend_logs_metadata": {"caller": "rig-overseer"},
                         "minted_at": int(time.time())},
        })
    except Exception as error:                                     # noqa: BLE001
        say("  [!!] could not mint `%s`: %s" % (KEY_ALIAS, str(error)[:200]))
        return ""

    value = str(got.get("key") or "")
    if not value:
        say("  [!!] the gateway minted nothing for `%s`" % KEY_ALIAS)
        return ""
    os.makedirs(STATE_DIR, exist_ok=True)
    tmp = KEY_FILE + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with io.open(fd, "w", encoding="utf-8") as fh:
        fh.write(value)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, KEY_FILE)
    os.chmod(KEY_FILE, 0o600)
    say("  minted `%s` (budget %.2f/%s, rpm %d, routes %s, models %s)"
        % (KEY_ALIAS, KEY_MAX_BUDGET, KEY_BUDGET_DURATION, KEY_RPM,
           ",".join(KEY_ROUTES), ",".join(KEY_MODELS)))
    return value


# ---------------------------------------------------------------------------- the factual digest


def ago(seconds):
    """`3h 20m` for a duration, for a reader rather than for a parser."""
    seconds = max(0, int(seconds))
    if seconds < 90:
        return "%ds" % seconds
    if seconds < 5400:
        return "%dm" % (seconds // 60)
    return "%dh %dm" % (seconds // 3600, (seconds % 3600) // 60)


def task_movement(now):
    """Which task files were touched in the window, split by which directory they are in.

    mtime, not git: task files are edited by rooms and by hand and are often uncommitted for hours, so the
    filesystem is the honest signal here. That means "touched", not "created" - the digest says so rather
    than claiming more than it knows.
    """
    cut = now - WINDOW_HOURS * 3600
    open_touched, done_touched = [], []
    for directory, bucket in ((TASKS, open_touched), (DONE, done_touched)):
        try:
            names = sorted(os.listdir(directory))
        except OSError as error:
            say("  [!!] cannot list %s: %s" % (directory, error.__class__.__name__))
            continue
        for name in names:
            if not name.endswith(".md"):
                continue
            path = os.path.join(directory, name)
            try:
                touched = os.path.getmtime(path)
            except OSError:
                continue
            if touched >= cut:
                bucket.append((name[:-3], touched))
    open_touched.sort(key=lambda row: -row[1])
    done_touched.sort(key=lambda row: -row[1])
    return open_touched, done_touched


def spend_by_model(now):
    """Today's per-model spend/requests/refusals, from the gateway's own daily activity route.

    This is the one SpendLogs cut `health.json` does not publish: it groups by purpose, and a per-model
    (per-lane) row is what makes "the refusals are all on one provider" visible. Read through the existing
    restricted reader - `/user/daily/activity` is already in its allowed routes - so this adds no new
    credential to the host.
    """
    if room_keys is None:
        return {}, "room_keys is not importable (%s)" % ROOM_KEYS_WHY
    today = time.strftime("%Y-%m-%d", time.gmtime(now))
    try:
        got = room_keys.call(
            "/user/daily/activity?start_date=%s&end_date=%s"
            % (today, time.strftime("%Y-%m-%d", time.gmtime(now + 86400))), timeout=90)
    except Exception as error:                                     # noqa: BLE001
        return {}, str(error)[:160]
    rows = {}
    totals = {"spend": 0.0, "requests": 0, "ok": 0, "failed": 0, "tokens": 0}
    for day in (got.get("results") or []):
        metrics = (day or {}).get("metrics") or {}
        totals["spend"] += float(metrics.get("spend") or 0.0)
        totals["requests"] += int(metrics.get("api_requests") or 0)
        totals["ok"] += int(metrics.get("successful_requests") or 0)
        totals["failed"] += int(metrics.get("failed_requests") or 0)
        totals["tokens"] += int(metrics.get("total_tokens") or 0)
        models = ((day or {}).get("breakdown") or {}).get("models") or {}
        for name, block in models.items():
            m = (block or {}).get("metrics") or {}
            row = rows.setdefault(str(name), {"spend": 0.0, "requests": 0, "ok": 0, "failed": 0,
                                              "tokens": 0})
            row["spend"] += float(m.get("spend") or 0.0)
            row["requests"] += int(m.get("api_requests") or 0)
            row["ok"] += int(m.get("successful_requests") or 0)
            row["failed"] += int(m.get("failed_requests") or 0)
            row["tokens"] += int(m.get("total_tokens") or 0)
    return {"totals": totals, "models": rows}, ""


def notifier_state(now):
    """What this host's own notifiers are currently holding.

    Honest about its limit: `rig-notify`'s ledger (`/var/lib/rig-notify/sent.json`) lives on the gateway
    (104), which has no shared mount and no ssh route from here - both measured, see the execution log. So
    this reports the notifiers *this* host owns, and the digest names the gap rather than implying the
    fleet's whole notification history is in view.
    """
    out = []
    lane = load_json("/var/lib/review-server/lane-follow.json")
    if lane:
        bits = []
        if int(lane.get("announced_pause") or 0):
            bits.append("a pause announced")
        if lane.get("announced_unfit"):
            bits.append("unfit lane announced (%s)" % lane.get("announced_unfit"))
        if lane.get("lane"):
            bits.append("agent lane last moved to %s" % lane.get("lane"))
        out.append("canvas-lane-follow: " + ("; ".join(bits) if bits else "nothing outstanding"))
    audit = load_json("/var/lib/review-server/room-audit.json")
    if audit:
        out.append("room-outcome-audit: %d room(s) answered once, %d task(s) retried, %d replaced"
                   % (len(audit.get("answered") or {}), len(audit.get("retried") or {}),
                      len(audit.get("replaced") or {})))
    return out


def build_digest(now):
    """Every number in the report, assembled without an LLM. Returns (text, facts)."""
    lines = []
    facts = {}

    stamp = datetime.datetime.fromtimestamp(now, datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines.append("free-llm daily pass - %s (window: the last %d h)" % (stamp, WINDOW_HOURS))
    lines.append("")

    # ---- spend and refusals by purpose (model-health's SpendLogs read)
    health = load_json(HEALTH)
    purposes = (health.get("purposes") or {})
    by_purpose = purposes.get("by_purpose") or {}
    facts["purposes"] = purposes
    if by_purpose:
        lines.append("BLOCK A - REQUESTS BY PURPOSE: a ROLLING %sh window, grouped by PURPOSE, %s rows"
                     % (purposes.get("hours"), purposes.get("total_rows")))
        lines.append("  (source: model-health's own LiteLLM_SpendLogs query, in health.json)")
        for name in sorted(by_purpose, key=lambda k: -(by_purpose[k].get("rows") or 0)):
            row = by_purpose[name] or {}
            lines.append("  %-9s %5s rows %5s%%  ok %4s  failed %4s  429 %4s  %12s tok  usd %s"
                         % (name, row.get("rows"), row.get("share"), row.get("ok"), row.get("failed"),
                            row.get("refused_429"), row.get("tokens"), row.get("usd")))
    else:
        lines.append("REQUESTS BY PURPOSE: health.json carries no purposes block")
    age = (now - int(health.get("written") or 0)) / 60.0 if health.get("written") else None
    if age is not None:
        lines.append("  (health.json written %s ago)" % ago(age * 60))
    lines.append("")

    # ---- the proxy's own client faults
    faults = health.get("client_faults") or {}
    if faults:
        facts["client_faults"] = faults
        reasons = faults.get("reasons") or {}
        top = sorted(reasons.items(), key=lambda kv: -kv[1])[:6]
        lines.append("FAULTS THAT NEVER LEFT THE PROXY: %s today, %s in the window"
                     % (faults.get("day"), faults.get("window")))
        for reason, count in top:
            lines.append("  %-34s %s" % (reason, count))
        lines.append("")

    # ---- per-model spend (the SpendLogs cut health.json does not carry)
    spend, why = spend_by_model(now)
    facts["spend_by_model"] = spend
    if spend:
        totals = spend.get("totals") or {}
        lines.append("BLOCK B - TODAY BY DEPLOYMENT: the CALENDAR DAY so far (UTC), grouped by DEPLOYMENT")
        lines.append("  (source: the gateway's /user/daily/activity. A DIFFERENT window and a DIFFERENT")
        lines.append("   grouping from Block A, so the two are NOT expected to agree - do not compare them.")
        lines.append("   usd 0.000000 means a free-tier deployment, which most of this fleet is. It is the")
        lines.append("   normal case here and is not a missing-cost bug.)")
        lines.append("  %s requests (%s ok, %s failed), %s tokens, usd %.6f"
                     % (totals.get("requests"), totals.get("ok"), totals.get("failed"),
                        totals.get("tokens"), totals.get("spend") or 0.0))
        models = spend.get("models") or {}
        ranked = sorted(models, key=lambda k: -(models[k].get("requests") or 0))
        shown = ranked[:8]
        for name in shown:
            row = models[name]
            lines.append("  %-52s %4s req  %3s failed  usd %.6f"
                         % (name[:52], row.get("requests"), row.get("failed"), row.get("spend") or 0.0))
        # Both of these lines exist because the pass reported their absence as a finding on 2026-09-10:
        # it summed the rows, compared them to the header, and called the difference a bug. It was half
        # right - the truncation was mine, the rest is the gateway's - and an unexplained gap in a digest
        # is an invitation to that mistake every single day.
        if len(ranked) > len(shown):
            rest = [models[n] for n in ranked[len(shown):]]
            lines.append("  (+ %d more deployments: %d req, %d failed - top %d shown)"
                         % (len(rest), sum(int(r.get("requests") or 0) for r in rest),
                            sum(int(r.get("failed") or 0) for r in rest), len(shown)))
        attributed = sum(int(models[n].get("requests") or 0) for n in ranked)
        attributed_failed = sum(int(models[n].get("failed") or 0) for n in ranked)
        gap = int(totals.get("requests") or 0) - attributed
        gap_failed = int(totals.get("failed") or 0) - attributed_failed
        if gap or gap_failed:
            lines.append("  (%d req and %d failure(s) in the header are attributed to NO deployment: a"
                         % (gap, gap_failed))
            lines.append("   request refused before a deployment was chosen has no model to charge. These")
            lines.append("   are the same faults the block above counts. The rows are NOT meant to sum to")
            lines.append("   the header - this is normal, not a missing-data bug.)")
    else:
        lines.append("BLOCK B - TODAY BY DEPLOYMENT: not read (%s)" % why)
    lines.append("")

    # ---- lanes (model-guard)
    guard = load_json(GUARD)
    facts["guard"] = guard
    if guard:
        lanes = guard.get("lanes") or {}
        lines.append("LANES (model-guard, written %s ago)"
                     % ago(now - int(guard.get("written") or now)))
        for name in sorted(lanes):
            row = lanes[name] or {}
            lines.append("  %-10s %-8s %5ss  %-46s %s"
                         % (name, row.get("verdict"), row.get("seconds"),
                            str(row.get("served") or "?")[:46], row.get("detail") or ""))
        lines.append("  usable: %s | recommended: %s%s | paused: %s"
                     % (",".join(guard.get("usable_lanes") or []) or "none",
                        guard.get("recommended_lane") or "none",
                        " (UNFIT)" if guard.get("recommended_unfit") else "",
                        "yes - %s" % (guard.get("paused_reason") or "")[:80]
                        if int(guard.get("paused_until") or 0) > now else "no"))
    else:
        lines.append("LANES: guard.json unreadable")
    lines.append("")

    # ---- routes (panel view of model-health)
    routes = panel("/api/dash/routes") or {}
    if routes:
        facts["routes"] = {k: routes.get(k) for k in ("age_minutes", "answering_all", "resting")}
        lines.append("ROUTES: %s answering, %s resting (snapshot %s min old)"
                     % (routes.get("answering_all"), routes.get("resting"), routes.get("age_minutes")))
        lines.append("")

    # ---- rooms
    rooms = (panel("/api/dash/rooms") or {}).get("rows") or []
    facts["rooms"] = len(rooms)
    if rooms:
        cut = now - WINDOW_HOURS * 3600
        by_status = {}
        recent = []
        for room in rooms:
            by_status[str(room.get("status"))] = by_status.get(str(room.get("status")), 0) + 1
            stampstr = str(room.get("created") or "").replace("Z", "+00:00")
            try:
                born = datetime.datetime.fromisoformat(stampstr).timestamp()
            except ValueError:
                born = 0
            if born >= cut:
                recent.append(room)
        lines.append("ROOMS: %d on the canvas (%s); %d created in the window"
                     % (len(rooms),
                        ", ".join("%s %d" % (k, v) for k, v in sorted(by_status.items())),
                        len(recent)))
        for room in recent[:10]:
            lines.append("  %-8s %-9s %-44s %s  %ss  refusals %s"
                         % (str(room.get("cid"))[:8], room.get("status"),
                            str(room.get("task") or "?")[:44], str(room.get("model") or "?")[:28],
                            room.get("duration_s"), room.get("refusals")))
        lines.append("")

    # ---- tasks
    tasks = panel("/api/tasks") or []
    if isinstance(tasks, list):
        states = {}
        for card in tasks:
            states[str(card.get("state"))] = states.get(str(card.get("state")), 0) + 1
        facts["task_cards"] = states
        lines.append("TASK CARDS ON THE PANEL: %d (%s)"
                     % (len(tasks), ", ".join("%s %d" % kv for kv in sorted(states.items()))))

    opened, closed = task_movement(now)
    facts["tasks_touched_open"] = [name for name, _ in opened]
    facts["tasks_touched_done"] = [name for name, _ in closed]
    lines.append("TASK FILES TOUCHED IN THE WINDOW: %d open, %d in done/" % (len(opened), len(closed)))
    for name, touched in opened:
        lines.append("  open  %-62s %s ago" % (name[:62], ago(now - touched)))
    for name, touched in closed:
        lines.append("  done  %-62s %s ago" % (name[:62], ago(now - touched)))
    lines.append("")

    # ---- the nightly bench
    bench = load_json(BENCH_BIG)
    if bench:
        # `measured today` used to read `when` alone.  `when` is the *size*-benchmark stamp, and both
        # nightly units measure tool calls only (`model-context-bench --tools-only`, `model-widen`), which
        # `merge_record` deliberately refuses to let write `when` - a run with `big_tries == 0` is not a
        # verdict about size.  So this line could only be non-zero on a day somebody ran a full size bench
        # by hand, and it printed `0 measured today` on 2026-09-11 and -12 against a `model-bench-refresh`
        # that had in fact measured 1 and 2 routes and written the store both nights.  Count the same
        # stamps `age_of()` treats as a check, and say which kind, so a working night cannot read as a dead
        # one again.  The small *number* of routes a night is a different finding: `rig-model-27`.
        fresh = tools_fresh = size_fresh = 0
        cutday = time.strftime("%Y-%m-%d", time.gmtime(now))
        unrouted = 0
        for row in bench.values():
            if not isinstance(row, dict):
                continue
            size_today = str(row.get("when") or "").startswith(cutday)
            tools_today = str(row.get("tools_when") or "").startswith(cutday)
            if size_today:
                size_fresh += 1
            if tools_today:
                tools_fresh += 1
            if size_today or tools_today or str(row.get("last_checked") or "").startswith(cutday):
                fresh += 1
            if "unrouted" in str(row.get("tools_path") or ""):
                unrouted += 1
        facts["bench"] = {"deployments": len(bench), "measured_today": fresh,
                          "tool_call_today": tools_fresh, "size_today": size_fresh,
                          "unrouted": unrouted}
        lines.append("NIGHTLY BENCH: %d deployments, %d measured today "
                     "(%d tool-call, %d big-context), %d unrouted"
                     % (len(bench), fresh, tools_fresh, size_fresh, unrouted))
        lines.append("")

    # ---- notifiers
    notifiers = notifier_state(now)
    facts["notifiers"] = notifiers
    lines.append("NOTIFIERS ON THIS HOST")
    for row in (notifiers or ["  (no state files)"]):
        lines.append("  " + row)
    lines.append("  note: rig-notify's own ledger lives on the gateway host and is not readable from here,")
    lines.append("        so fleet-wide notification history is outside this digest's view.")

    return "\n".join(lines), facts


# ---------------------------------------------------------------------------- the one LLM call

ASK = """You are reviewing one day of an automated LLM-routing rig. Six watchdogs already measure it \
mechanically; you are the once-a-day pass that looks for what a threshold cannot see.

Below is today's factual digest. Every number in it is already known - DO NOT restate, recompute, total or \
summarise the numbers back to me. Your whole value is in the reading between them.

Look for: internal contradictions (two sources disagreeing about the same thing); something that stopped \
happening without failing (a counter at zero that should not be, a file not refreshed); a pattern across \
refusals or failures that points at one cause; work that looks finished but left no trace; anything that \
looks like drift from an earlier decision.

Read these rules first, because the digest's blocks are easy to misread:
* Each block states its own time window and its own grouping. Blocks with different windows or different \
groupings are NOT meant to reconcile. Never report "these two totals disagree" across blocks - that is an \
artefact of the windows, not a finding.
* `usd 0.000000` means a free-tier deployment. Most of this fleet is free tier. It is not a missing cost.
* A task file listed under `done` is closed. Do not propose reopening one merely because a related number \
is still non-zero; only flag it if the digest itself contradicts that file's closure.
* A high failure or 429 rate on the `work` purpose is this rig's normal weather - it runs on free tiers \
with real allowances. Flag it only if something in the digest says the guard did NOT react to it.
* You may only use facts present in the digest below. If you would need a number that is not there, the \
finding is not yet concrete - leave it out.

Answer in two parts.

PART 1 - PATTERNS: at most 6 short bullets, plain prose, for a person reading on a phone. If the day looks \
unremarkable, say so plainly in one line; a quiet day is a valid finding and inventing concern is worse \
than reporting calm.

PART 2 - FINDINGS: only for things that are concrete, actionable and specific enough to become a task. \
**At most %d**, and fewer is better - each one becomes a file a person has to read. Emit a single fenced \
json code block containing a JSON array. Each element:
  {"title": "short imperative title",
   "severity": "minor" | "major",
   "why": "1-3 sentences: what is wrong and why it matters",
   "evidence": ["a specific number or filename from the digest", "..."],
   "acceptance": "one sentence a person could verify as done or not done"}
An empty array [] is the right answer when nothing is concrete enough. Do not invent findings to fill it. \
Never propose anything that requires guessing a number the digest does not contain.

=== DIGEST ===
%s
=== END DIGEST ==="""


def qualitative(digest, key, log):
    """The single bounded chat completion. Returns (text, findings, error)."""
    if not key:
        return "", [], "no gateway key"
    body = {
        "model": LANE,
        "max_tokens": MAX_TOKENS,
        "temperature": 0.2,
        "messages": [{"role": "user", "content": ASK % (MAX_DRAFTS, digest)}],
    }
    began = time.time()
    status, said = http(GATEWAY + "/v1/chat/completions", body=body,
                        headers={"Authorization": "Bearer " + key,
                                 # A name, not a credential: it makes this pass's own row in the spend log
                                 # tell the truth about who made it.
                                 "x-litellm-spend-logs-metadata":
                                     json.dumps({"caller": "rig-overseer", "via": "header"},
                                                sort_keys=True)},
                        timeout=LLM_TIMEOUT)
    took = time.time() - began
    if status != 200:
        log.append("  [!!] the qualitative call failed: HTTP %s %s" % (status, said[:300]))
        return "", [], "HTTP %s %s" % (status, said[:200])
    try:
        answer = json.loads(said)
    except ValueError:
        return "", [], "the gateway's answer was not JSON"
    choices = answer.get("choices") or [{}]
    text = str(((choices[0] or {}).get("message") or {}).get("content") or "").strip()
    usage = answer.get("usage") or {}
    log.append("  one call to `%s` in %.1fs - prompt %s tok, completion %s tok, served %s"
               % (LANE, took, usage.get("prompt_tokens"), usage.get("completion_tokens"),
                  answer.get("model")))
    return text, parse_findings(text), ""


def parse_findings(text):
    """The JSON array out of the model's answer, leniently. A malformed block yields no drafts, not a crash.

    Deliberately forgiving about the fence and deliberately strict about the contents: a draft task file
    with an empty acceptance line is worse than no draft, because somebody has to read it to find that out.
    """
    if not text:
        return []
    blocks = re.findall(r"```(?:json)?\s*(.+?)```", text, re.S)
    # Last resort: a bare array in the tail of the message.
    if not blocks:
        match = re.search(r"(\[\s*(?:\{.*?\}\s*,?\s*)*\])\s*$", text.strip(), re.S)
        blocks = [match.group(1)] if match else []
    for block in reversed(blocks):
        candidate = block.strip()
        parsed = None
        for reader in (json.loads, ast.literal_eval):
            try:
                parsed = reader(candidate)
                break
            except Exception:                                      # noqa: BLE001 - try the next reader
                continue
        if not isinstance(parsed, list):
            continue
        out = []
        for item in parsed:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            why = str(item.get("why") or "").strip()
            acceptance = str(item.get("acceptance") or "").strip()
            if not title or not why or not acceptance:
                continue                                           # not concrete enough to be a draft
            evidence = item.get("evidence")
            if isinstance(evidence, str):
                evidence = [evidence]
            evidence = [str(e).strip() for e in (evidence or []) if str(e).strip()]
            if not evidence:
                continue                                           # a finding with no evidence is an opinion
            out.append({"title": title, "why": why, "acceptance": acceptance, "evidence": evidence,
                        "severity": ("major" if str(item.get("severity") or "").lower() == "major"
                                     else "minor")})
        return out
    return []


# ---------------------------------------------------------------------------- the drafts


def slug(text):
    got = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")
    return (got or "finding")[:60]


def _draft_path(name):
    """The only function that turns a name into a path to write, and it refuses to leave `proposed/`.

    The rule this enforces is the whole confirmation gate the owner asked for: nothing this tool writes may
    land in `docs/TASKS/` itself, where the dispatch and execution mechanisms would see it. Enforced on the
    realpath so a `..` in a model-supplied title cannot walk out of the directory.
    """
    path = os.path.realpath(os.path.join(PROPOSED, os.path.basename(name)))
    root = os.path.realpath(PROPOSED)
    if not path.startswith(root + os.sep):
        raise RuntimeError("refusing to write outside %s: %r" % (root, name))
    return path


def yaml_quote(text):
    return '"' + str(text).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").strip() + '"'


def write_drafts(findings, now, state):
    """One draft file per concrete finding. Returns the filenames written.

    Deduped on the finding's slug, permanently rather than per day: the same observation restated tomorrow
    should not become a second file, because the first one is still sitting there unread. A finding whose
    draft a person has already dealt with (moved or deleted) can come back - that is deliberate, it means
    the pattern is still true.
    """
    os.makedirs(PROPOSED, exist_ok=True)
    day = time.strftime("%Y-%m-%d", time.gmtime(now))
    seen = state.setdefault("proposed", {})
    written = []
    # `major` first, then the order the pass gave them, then the cap. A pass that names eight things has
    # not found eight things; it has failed to prioritise, and the cap is what keeps `proposed/` readable.
    ordered = sorted(findings, key=lambda f: 0 if f.get("severity") == "major" else 1)
    if len(ordered) > MAX_DRAFTS:
        say("  the pass named %d findings; keeping the %d most severe and reporting the rest in the "
            "message only" % (len(ordered), MAX_DRAFTS))
        ordered = ordered[:MAX_DRAFTS]
    for finding in ordered:
        stem = "rig-overseer-%s-%s" % (day, slug(finding["title"]))
        name = stem + ".md"
        try:
            path = _draft_path(name)
        except RuntimeError as error:
            say("  [!!] %s" % error)
            continue
        if os.path.exists(path):
            say("  already proposed: %s" % name)
            continue
        key = slug(finding["title"])
        if key in seen:
            say("  already proposed on %s, not repeating: %s" % (seen[key], key))
            continue
        lines = ["---",
                 "id: " + stem,
                 "project: free-llm",
                 "source: rig-overseer",
                 "severity: " + finding["severity"],
                 "evidence:"]
        for item in finding["evidence"]:
            lines.append("  - " + yaml_quote(item))
        lines += ["acceptance: " + yaml_quote(finding["acceptance"]),
                  "generated_by: rig-overseer",
                  "proposed_on: " + day,
                  "---",
                  "",
                  "# " + finding["title"],
                  "",
                  finding["why"],
                  "",
                  "> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of",
                  "> " + day + "; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick",
                  "> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its",
                  "> numbers first, because an LLM wrote the reasoning above from a digest, not from the",
                  "> system itself.",
                  ""]
        tmp = path + ".tmp"
        with io.open(tmp, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines))
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
        seen[key] = day
        written.append(name)
        say("  wrote draft: docs/TASKS/proposed/%s" % name)
    return written


# ---------------------------------------------------------------------------- Telegram


def tg_env(name):
    """One value from the bridge's env file. Read at call time; never stored, never printed."""
    for path in TG_ENV:
        try:
            for line in io.open(path, encoding="utf-8"):
                if line.strip().startswith(name + "="):
                    return line.split("=", 1)[1].strip().strip("\"'")
        except OSError:
            continue
    return ""


def notify_platform(event="overseer"):
    """Where this kind of notice goes, or "" for nowhere. Unset means on, as everywhere else on this rig."""
    asked = load_json(os.environ.get("PANEL_SETTINGS", "/var/lib/review-server/settings.json"))
    if asked.get("notify_" + event) is False:
        return ""
    platform = str(asked.get("platform") or "telegram").strip().lower()
    return "" if platform == "none" else platform


def tg_chats():
    chats = [part.strip() for part in (tg_env("TG_ALLOWED_CHATS") or "").split(",") if part.strip()]
    if chats:
        return chats
    # The bridge learns its chats as people write to it and holds them in `bindings`, keyed `<chat>` or
    # `<chat>:<thread>`. First key, no thread: this report is about the rig, not about one task.
    state = load_json(TG_STATE)
    return [str(key).split(":")[0] for key in (state.get("bindings") or {})]


def chunk(text, limit=TG_LIMIT):
    """Split on line boundaries so a table never breaks mid-row."""
    out, current = [], ""
    for line in text.split("\n"):
        piece = line if len(line) <= limit else line[:limit]
        if len(current) + len(piece) + 1 > limit:
            if current:
                out.append(current)
            current = piece
        else:
            current = (current + "\n" + piece) if current else piece
    if current:
        out.append(current)
    return out or [""]


def tell(text, log, send=True):
    """Send the report. Returns the message ids the API answered with - the only honest delivery proof.

    Tries Markdown and falls back to plain text: part of this message is an LLM's prose, and Telegram
    refuses a whole message for one unbalanced backtick in it. A report that arrives unformatted beats a
    report that does not arrive.
    """
    platform = notify_platform()
    if not platform:
        log.append("  the overseer notice is switched off in the panel settings - printing only")
        return []
    if platform != "telegram":
        log.append("  the panel settings ask for `%s`; this pass only speaks Telegram - printing only"
                   % platform)
        return []
    token, chats = tg_env("TG_BOT_TOKEN"), tg_chats()
    if not token or not chats:
        log.append("  Telegram is not configured (token %s, chats %d) - printing only"
                   % ("yes" if token else "no", len(chats)))
        return []
    if not send:
        log.append("  --no-send: %d message(s) assembled and not sent" % len(chunk(text)))
        return []

    ids = []
    for part in chunk(text):
        sent = False
        for mode in ("Markdown", None):
            payload = {"chat_id": chats[0], "text": part, "disable_web_page_preview": True}
            if mode:
                payload["parse_mode"] = mode
            status, said = http("https://api.telegram.org/bot%s/sendMessage" % token, body=payload,
                                timeout=60)
            if status == 200:
                try:
                    ids.append((json.loads(said).get("result") or {}).get("message_id"))
                except ValueError:
                    ids.append(None)
                log.append("  Telegram accepted a message%s: message_id %s"
                           % ("" if mode else " (plain text, Markdown was refused)", ids[-1]))
                sent = True
                break
            log.append("  [!!] Telegram refused (%s, parse_mode=%s): %s" % (status, mode, said[:200]))
        if not sent:
            log.append("  [!!] a part of the report was not delivered")
    return [i for i in ids if i]


# ---------------------------------------------------------------------------- main


def main(argv=None):
    parser = argparse.ArgumentParser(description="A daily advisory pass over what the watchdogs wrote.")
    parser.add_argument("--force", action="store_true",
                        help="buy a second LLM call today (the default reuses today's answer)")
    parser.add_argument("--no-send", action="store_true", help="assemble everything and send nothing")
    parser.add_argument("--no-llm", action="store_true", help="the factual digest only")
    args = parser.parse_args(argv)

    now = int(time.time())
    day = time.strftime("%Y-%m-%d", time.gmtime(now))
    state = load_json(STATE)
    log = []

    say("== the factual digest")
    digest, facts = build_digest(now)
    say(digest)
    say()

    say("== the qualitative pass")
    text, findings, error = "", [], ""
    cached = state.get("qualitative") or {}
    if args.no_llm:
        say("  --no-llm: skipped")
    elif cached.get("day") == day and not args.force:
        # The cost discipline, enforced here rather than trusted to the timer.
        text = str(cached.get("text") or "")
        findings = cached.get("findings") or []
        say("  today's pass already ran (%s) - reusing its answer rather than paying for a second call."
            % cached.get("at"))
        say("  (--force buys a new one)")
        log.append("  reused today's qualitative answer - no second request was made")
    else:
        if cached.get("day") == day and args.force:
            say("  --force: today's pass already ran and a second call is being bought deliberately")
        key = key_value()
        text, findings, error = qualitative(digest, key, log)
        if text:
            state["qualitative"] = {"day": day, "at": time.strftime("%H:%M UTC", time.gmtime(now)),
                                    "text": text, "findings": findings}
            save_state(state)
    if text:
        say(text)
    elif error:
        say("  no qualitative section this pass: %s" % error)
    say()

    say("== drafts")
    drafts = []
    if findings:
        drafts = write_drafts(findings, now, state)
        save_state(state)
    else:
        say("  nothing concrete enough to propose")
    # Said out loud every run, because it is the property the owner asked to be able to trust.
    say("  docs/TASKS/ itself: not written to (every draft goes through _draft_path, which refuses to "
        "leave proposed/)")
    say()

    say("== the report")
    report = digest
    if text:
        report += "\n\n--- WHAT IT NOTICED (one bounded call to `%s`) ---\n%s" % (LANE, text)
    elif error:
        report += "\n\n--- WHAT IT NOTICED ---\n(no qualitative section this pass: %s)" % error
    if drafts:
        report += ("\n\nDRAFTS WRITTEN to docs/TASKS/proposed/ - nothing picks these up automatically:\n"
                   + "\n".join("  " + name for name in drafts))
    elif findings:
        report += "\n\n(the findings were already proposed earlier - no new draft files)"

    ids = tell(report, log, send=not args.no_send)
    for line in log:
        say(line)

    state["last_run"] = now
    state["last_run_at"] = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(now))
    state["last_message_ids"] = ids
    save_state(state)
    say()
    say("done: %d draft(s), %d Telegram message(s) delivered%s"
        % (len(drafts), len(ids), (" (ids: %s)" % ", ".join(str(i) for i in ids)) if ids else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
