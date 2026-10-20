#!/usr/bin/env python3
"""The last-chance card, the room spend line and the ladder's key on the devtools host (LXC 109).

rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung. Pay-as-you-go money is spent by one
explicit last rung: providers the owner marks `last chance` on the panel form the lane `last-chance`, appear
in no other lane, and only the worker ladder's key may call it (the gateway half is the sibling script
`.paid-money-is-spent-only-by-an-explicit-last-rung-gateway.py`).

  devtools (109)  /usr/local/bin/review-server   + the room row's pay-as-you-go spend and rung
                                                   (usage.json `last_chance`, keyed by the conversation id)
                  /usr/local/bin/last-chance-key new: mints the ladder's gateway key (alias rung-last-chance,
                                                   own money cap) and keeps it in the canvas profile
                                                   rung-last-chance, from which the ladder reads it encrypted
                  /usr/local/share/review-panel/pages/providers.html  + the last-chance switch, the place in
                                                   the queue, the result on the status line, the spend line
                  /usr/local/share/review-panel/pages/dash.html       + the room row's last-chance line

The bridge, goal-watch and review-server's rigcore modules (ladder, lanes, dispatch, gateway, handover,
panel/providers) are NOT patched here: `devtools-stacks/rig-core/install --ref <sha>` deploys them.

The change is carried as unified diffs against the repo files at the commit before it (`BASE`), applied by
exact context: a hunk whose context is not in the live file exits non-zero and writes nothing (the live file
has drifted - look before going on). Files that do not exist yet are created and never overwritten. Nothing
is restarted here: the operator's commands are printed at the end, in order.

Usage:  python3 this.py [--root DIR] [--check]      (--root prefixes every path, for a rehearsal;
                                                     --check only says what would happen)
Idempotent; every touched file gets a .bak-<slug> copy beside it; Python is `ast`-checked before writing.
"""
import argparse
import ast
import io
import os
import shutil
import sys

SLUG = "paid-money-is-spent-only-by-an-explicit-last-rung-devtools"
BASE = "b63af30"
# repo path -> (live path, mode for a NEW file or None to keep the existing file's)
TARGETS = {
    "devtools-stacks/host-scripts/review-server": ("/usr/local/bin/review-server", None),
    "devtools-stacks/host-scripts/last-chance-key": ("/usr/local/bin/last-chance-key", 0o755),
    "devtools-stacks/review-panel/pages/providers.html": ("/usr/local/share/review-panel/pages/providers.html", None),
    "devtools-stacks/review-panel/pages/dash.html": ("/usr/local/share/review-panel/pages/dash.html", None),
}
STEPS = """
Installed on the devtools host. Next, as root on that host, in this order:

  1. devtools-stacks/rig-core/install --ref <the sha on origin/main that carries this change>
     # rigcore: common/ladder.py, lanes.py, dispatch.py, gateway.py, handover.py, panel/providers.py
     # (the bridge container and review-server import it; `install` restarts them and checks the logs)
  2. systemctl restart review-server && journalctl -u review-server --since -1min | grep -i traceback
     # the pages are read from disk (no restart for them); the restart is for review-server itself
  3. last-chance-key --usd-day 1.0                # mints the ladder's key with a money cap of its own and
                                                  # keeps it in the canvas profile rung-last-chance;
                                                  # prints "provisioned" and never the key
  4. last-chance-key --check                      # {"key": true, "profile": true, "usd_day": 1.0, ...}
  5. rig/panel-smoke                              # read-only look at the live panel

Until step 3 the ladder cannot reach the lane: a switch to `last-chance` is refused for want of the key and
nothing is spent. `last-chance-key --revoke` closes it again.
"""

DIFF = r'''
diff --git a/devtools-stacks/host-scripts/last-chance-key b/devtools-stacks/host-scripts/last-chance-key
new file mode 100755
index 0000000..4a1407c
--- /dev/null
+++ b/devtools-stacks/host-scripts/last-chance-key
@@ -0,0 +1,137 @@
+#!/usr/bin/env python3
+# -*- coding: utf-8 -*-
+"""Mint the one gateway key the worker ladder's last rung spends under, and keep it where the ladder can find it.
+
+rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung, item 3. The gateway callback
+`last_chance_gate` lets the lane `last-chance` be called by a key with the alias `rung-last-chance` and by
+nothing else. This creates that key (with a money cap of its own: `max_budget` per 24 h) and puts its value
+in the canvas profile `rung-last-chance`, from which `rigcore.dispatch.rung_key_for` reads it back
+ENCRYPTED when the ladder moves a room onto the lane. The plaintext exists in this process only, is never
+printed and is never written to disk.
+
+Run it where `room_keys.py` works (the devtools host: it holds the management token and reaches the canvas):
+
+    last-chance-key --check                 what is there now (key present? profile present? cap?)
+    last-chance-key                         make it if it is missing; "already provisioned" otherwise
+    last-chance-key --usd-day 2.5           make it with a 2.50 USD/day cap; re-issues an existing key
+                                            whose cap differs (a key's value cannot be re-read, so the
+                                            old key is deleted and the profile replaced)
+    last-chance-key --revoke                delete the key and the profile: the ladder can no longer
+                                            reach the lane (a switch to it fails, nothing is spent)
+
+The default cap is 1.00 USD per day - the same order as the `paid_daily_usd` the owner gives a provider on
+the panel; the provider's own credit is the outer limit.
+"""
+import argparse
+import json
+import sys
+
+sys.path.insert(0, "/usr/local/lib")
+sys.path.insert(0, "/usr/local/lib/free-llm")
+try:
+    import room_keys                                          # noqa: E402
+except Exception:                                             # noqa: BLE001 - a test passes its own
+    room_keys = None
+
+ALIAS = "rung-last-chance"
+PROFILE = "rung-last-chance"
+DEFAULT_USD_DAY = 1.0
+RPM = 30
+
+
+def find_key(rk):
+    """The row of the existing rung key, or None. Listed the way `room_keys.listing` lists room keys."""
+    page = 1
+    while page <= 10:
+        got = rk.call("/key/list?return_full_object=true&size=100&page=%d" % page)
+        rows = got.get("keys") or []
+        for row in rows:
+            if isinstance(row, dict) and str(row.get("key_alias") or "") == ALIAS:
+                return row
+        if len(rows) < 100:
+            break
+        page += 1
+    return None
+
+
+def profile_exists(rk):
+    status, _said = rk._canvas("/api/profiles/" + PROFILE)
+    return status < 300
+
+
+def state(rk):
+    row = find_key(rk)
+    return {"key": bool(row), "profile": profile_exists(rk),
+            "usd_day": (row or {}).get("max_budget"), "spend": (row or {}).get("spend")}
+
+
+def make(rk, usd_day, out=print):
+    """Create the key and the profile. Returns 0 on success; never prints the key."""
+    row = find_key(rk)
+    have_profile = profile_exists(rk)
+    if row and have_profile and float(row.get("max_budget") or 0) == float(usd_day):
+        out("already provisioned: key %s (cap %.2f USD/day) and profile %s" % (ALIAS, float(usd_day), PROFILE))
+        return 0
+    if row:
+        rk.call("/key/delete", {"key_aliases": [ALIAS]})
+        out("removed the existing key %s (%s)" % (ALIAS, "cap differs" if have_profile else "its profile was missing"))
+    got = rk.call("/key/generate", {
+        "key_alias": ALIAS,
+        "metadata": {"purpose": "worker ladder, last rung: pay-as-you-go lane last-chance",
+                     "spend_logs_metadata": {"caller": "ladder-last-chance"}},
+        # every model group: the gate refuses anything but `last-chance`, and a list here would refuse the
+        # lane's own fallback links (see room_keys.mint for the same choice)
+        "models": [],
+        "max_budget": float(usd_day),
+        "budget_duration": "24h",
+        "rpm_limit": RPM,
+    })
+    value = str(got.get("key") or "")
+    if not value:
+        out("the gateway minted nothing for %s" % ALIAS)
+        return 1
+    status, said = rk._canvas("/api/profiles/" + PROFILE, {
+        "llm": {"model": "litellm_proxy/last-chance", "base_url": rk.GATEWAY, "api_key": value,
+                "usage_id": "rung"},
+        "include_secrets": True})
+    if status >= 300:
+        # The key exists but nothing can read it: delete it rather than leave a live key nobody holds.
+        rk.call("/key/delete", {"key_aliases": [ALIAS]})
+        out("the canvas refused the profile (%s %s); the key was deleted again" % (status, str(said)[:120]))
+        return 1
+    out("provisioned: key %s (cap %.2f USD/day, %d requests/min) and canvas profile %s"
+        % (ALIAS, float(usd_day), RPM, PROFILE))
+    return 0
+
+
+def revoke(rk, out=print):
+    rk.call("/key/delete", {"key_aliases": [ALIAS]}) if find_key(rk) else None
+    rk._canvas("/api/profiles/" + PROFILE, method="DELETE")
+    out("revoked: key %s and profile %s are gone; the ladder cannot reach last-chance" % (ALIAS, PROFILE))
+    return 0
+
+
+def main(argv=None, rk=None):
+    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
+    ap.add_argument("--check", action="store_true")
+    ap.add_argument("--revoke", action="store_true")
+    ap.add_argument("--usd-day", type=float, default=DEFAULT_USD_DAY)
+    args = ap.parse_args(argv)
+    rk = rk or room_keys
+    if not 0 < args.usd_day <= 100:
+        print("--usd-day must be above 0 and at most 100")
+        return 2
+    try:
+        if args.check:
+            print(json.dumps(state(rk), sort_keys=True))
+            return 0
+        if args.revoke:
+            return revoke(rk)
+        return make(rk, args.usd_day)
+    except rk.RoomKeyError as error:
+        print("the gateway said: %s" % str(error)[:300])
+        return 1
+
+
+if __name__ == "__main__":
+    sys.exit(main())
diff --git a/devtools-stacks/host-scripts/review-server b/devtools-stacks/host-scripts/review-server
index fde76a4..fa89a4c 100644
--- a/devtools-stacks/host-scripts/review-server
+++ b/devtools-stacks/host-scripts/review-server
@@ -3074,6 +3074,22 @@ def dash_rooms():
         except Exception:                                         # noqa: BLE001
             served = {}
 
+        # rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung, item 6: what the
+        # pay-as-you-go queue spent for each room and the rung that put the room on it, from the same
+        # snapshot (`usage.json` `last_chance`). Keyed by the full conversation id the ladder's header
+        # carries; a room the queue never served is simply absent.
+        last_chance_by_room = {}
+        try:
+            for lc_row in ((dash_usage().get("last_chance") or {}).get("week") or []):
+                mine_lc = last_chance_by_room.setdefault(str(lc_row.get("room") or ""), {
+                    "spend": 0.0, "calls": 0, "rung": "", "provider": ""})
+                mine_lc["spend"] += float(lc_row.get("spend") or 0)
+                mine_lc["calls"] += int(lc_row.get("calls") or 0)
+                mine_lc["rung"] = mine_lc["rung"] or str(lc_row.get("rung") or "")
+                mine_lc["provider"] = mine_lc["provider"] or str(lc_row.get("provider") or "")
+        except Exception:                                         # noqa: BLE001
+            last_chance_by_room = {}
+
         # What each room has spent, and how often the gateway refused it. One `/key/list` for the
         # spend of every room key; the refusals are counted per room inside the pool below, because
         # each is its own request and eight of them in series would be eight round trips on a page
@@ -3207,6 +3223,12 @@ def dash_rooms():
                 "keyed": str((conv.get("tags") or {}).get("keyed") or ""),
                 "key_alias": mine.get("alias") or "",
                 "spend": did.get("spend", mine.get("spend")),
+                # The pay-as-you-go queue's part of that spend, and why the room was on it (item 6).
+                "last_chance_usd": round((last_chance_by_room.get(str(conv["id"])) or {}).get("spend", 0.0), 4)
+                                   if str(conv["id"]) in last_chance_by_room else None,
+                "last_chance_calls": (last_chance_by_room.get(str(conv["id"])) or {}).get("calls", 0),
+                "last_chance_rung": (last_chance_by_room.get(str(conv["id"])) or {}).get("rung", ""),
+                "last_chance_provider": (last_chance_by_room.get(str(conv["id"])) or {}).get("provider", ""),
                 "budget": mine.get("max_budget"),
                 "rpm": mine.get("rpm_limit"),
                 "calls": did.get("requests", 0),
diff --git a/devtools-stacks/review-panel/pages/dash.html b/devtools-stacks/review-panel/pages/dash.html
index db174af..9fc04eb 100644
--- a/devtools-stacks/review-panel/pages/dash.html
+++ b/devtools-stacks/review-panel/pages/dash.html
@@ -197,6 +197,7 @@ addDict({
                 + "відрізнити від чужих: ціна й відмови по ній невідомі, а не нульові",
     keysOff: "ціну по кімнатах не запитати: {why}",
     colServed: "модель, що відповіла", colCalls: "викликів", colAvg: "сер. час", colSpend: "витрати",
+    lcRoomLine: "остання надія: ${usd} · {n} викл. · щабель {rung} · {provider}",
     colDeny: "заборонено", colWhere: "де", colChecked: "вирішено",
     daysOld: "дн", noDate: "без дати",
     colKind: "тип", colDuration: "на скільки",
@@ -387,6 +388,7 @@ addDict({
                 + "not zero",
     keysOff: "cost per room could not be asked for: {why}",
     colServed: "model that answered", colCalls: "calls", colAvg: "avg", colSpend: "spend",
+    lcRoomLine: "last chance: ${usd} · {n} calls · rung {rung} · {provider}",
     colDeny: "denied", colWhere: "where", colChecked: "decided",
     daysOld: "d ago", noDate: "no date",
     colKind: "kind", colDuration: "for how long",
@@ -1088,7 +1090,12 @@ async function drawRooms(){
       "<td class=num>" + (r.key_alias ? num(r.calls) : t("none")) + "</td>",
       "<td class=num title='" + esc(r.key_alias || "") + "'>" +
         (r.spend == null ? t("none") : "$" + Number(r.spend).toFixed(4)) +
-        (r.budget ? "<span class=sub> / $" + Number(r.budget).toFixed(2) + "</span>" : "") + "</td>",
+        (r.budget ? "<span class=sub> / $" + Number(r.budget).toFixed(2) + "</span>" : "") +
+        // The pay-as-you-go queue's share of what this room cost, and the rung that put it there.
+        (r.last_chance_usd !== null && r.last_chance_usd !== undefined
+          ? "<div class=sub data-lc=1>" + esc(t("lcRoomLine", {usd: Number(r.last_chance_usd).toFixed(4),
+              n: r.last_chance_calls || 0, rung: r.last_chance_rung || "?", provider: r.last_chance_provider || "?"})) +
+            "</div>" : "") + "</td>",
       "<td class=num>" + (r.key_alias ? num(r.refusals) : t("none")) + "</td>",
       "<td class=num>" + at(r.created) + "</td>",
       "<td class=num>" + span(r.duration_s) + "</td>",
diff --git a/devtools-stacks/review-panel/pages/providers.html b/devtools-stacks/review-panel/pages/providers.html
index 45ff454..77e1902 100644
--- a/devtools-stacks/review-panel/pages/providers.html
+++ b/devtools-stacks/review-panel/pages/providers.html
@@ -64,6 +64,9 @@ addDict({
     noPub: "шлюз ще не опублікував публічний ключ — запусти provider-request-carry",
     docs: "ліміти провайдера", source: "звідки числа",
     paidSwitch: "використовувати платні запити", paidHint: "вимкнено — платні моделі не маршрутизуються сюди",
+    lcSwitch: "остання надія (платні гроші лише з останнього щабля драбини)", lcOrder: "місце в черзі (1 — першим)",
+    lcHint: "черга last-chance: цей провайдер зникає з усіх інших лейнів; гроші витрачає лише кімната, у якої вільні щаблі вже провалились",
+    lcStatus: "остання надія", lcPlace: "місце {n} у черзі", lcNoPlace: "місце не задано — в кінці черги", lcSpend: "витрачено: ${day} за добу, ${week} за тиждень ({calls} викликів)", lcRoom: "кімната {room}, щабель {rung}: ${usd}",
     calls: "викликів", failed: "провалів", ofDay: "від добової", pending: "чекає на шлюз",
     results: "Відповіді шлюзу", nothing: "поки нічого",
     secAdded: "Додано", secNotAdded: "Не додано",
@@ -111,6 +114,9 @@ addDict({
     noPub: "the gateway has not published its public key yet - run provider-request-carry",
     docs: "the provider's limits", source: "where the numbers come from",
     paidSwitch: "use paid requests", paidHint: "off - paid models are not routed here",
+    lcSwitch: "last chance (pay-as-you-go money only from the ladder's last rung)", lcOrder: "place in the queue (1 = first)",
+    lcHint: "the last-chance queue: this provider leaves every other lane; only a room whose free rungs have failed can spend it",
+    lcStatus: "last chance", lcPlace: "place {n} in the queue", lcNoPlace: "no place set - at the back of the queue", lcSpend: "spent: ${day} today, ${week} this week ({calls} calls)", lcRoom: "room {room}, rung {rung}: ${usd}",
     calls: "calls", failed: "failed", ofDay: "of the day", pending: "waiting for the gateway",
     results: "What the gateway answered", nothing: "nothing yet",
     secAdded: "Added", secNotAdded: "Not added",
@@ -273,7 +279,9 @@ function requestLine(status){
   if(!result.ok) return {text: t("stFail", {why: result.error || (result.did || []).join("; ") || "?"}),
                          bad: true};
   const route = routeLine(result.route);
-  return {text: route || (result.did || []).join("; ") || t("saved"),
+  // The last-chance sentence is the answer to that switch, so it stays on the line next to the route.
+  const lc = (result.did || []).filter(line => /^last chance/i.test(String(line))).join("; ");
+  return {text: route ? [route, lc].filter(Boolean).join(" · ") : ((result.did || []).join("; ") || t("saved")),
           bad: !!(result.route && (result.route.state === "missing" || result.route.state === "error"))};
 }
 
@@ -425,10 +433,30 @@ async function draw(){
     if(!last) return null;
     const route = last.route ? routeLine(last.route) : "";
     const bad = !last.ok || (last.route && (last.route.state === "missing" || last.route.state === "error"));
-    const text = !last.ok ? t("stFail", {why: last.error || "?"}) : route;
+    // The gateway's own sentence for the last-chance mark rides on the same line: it is the result of
+    // the save that was just pressed, and the only place that says whether the mark was taken.
+    const lc = (last.did || []).filter(line => /^last chance/i.test(String(line))).join("; ");
+    const text = !last.ok ? t("stFail", {why: last.error || "?"}) : [route, lc].filter(Boolean).join(" · ");
     return text ? {text: text, bad: !!bad} : null;
   };
 
+  // The last-chance line of a card: whether the provider is in the queue and where, and what the queue has
+  // spent through it - per room, with the rung that put the room there. "" when there is nothing to say.
+  const lcLine = row => {
+    const spent = row.last_chance_spend;
+    if(!row.last_chance && !spent) return "";
+    let text = t("lcStatus") + ": " + (row.last_chance
+      ? (row.last_chance_order ? t("lcPlace", {n: row.last_chance_order}) : t("lcNoPlace")) : "off");
+    if(spent){
+      text += " · " + t("lcSpend", {day: Number(spent.day_usd || 0).toFixed(3),
+                                    week: Number(spent.week_usd || 0).toFixed(3), calls: spent.day_calls || 0});
+      (spent.rooms || []).forEach(room => {
+        text += " · " + t("lcRoom", {room: room.room, rung: room.rung || "?", usd: Number(room.usd || 0).toFixed(3)});
+      });
+    }
+    return text;
+  };
+
   // A pill that explains itself on hover when the registry has something to say, and does not carry an
   // empty attribute when it has not.
   const pillWithNote = (label, note, look) =>
@@ -525,6 +553,8 @@ async function draw(){
           esc(row.note) + "</div>" : "") +
         (lastLine(row) ? "<div class=row" + (lastLine(row).bad ? " style='color:var(--bad)'" : "") + "><b>" +
           esc(t("lastSave")) + ":</b> " + esc(lastLine(row).text) + "</div>" : "") +
+        (lcLine(row) ? "<div class=row data-lcline=1><b>" + esc(t("lcStatus")) + ":</b> " +
+          esc(lcLine(row).slice(lcLine(row).indexOf(":") + 2)) + "</div>" : "") +
         (limits.source ? "<div class=row><b>" + esc(t("source")) + ":</b> " +
           esc(limits.source) + "</div>" : "") +
         (row.api_base_alt ? "<div class=row><b>" + esc(t("altBase")) + ":</b> <code>" +
@@ -553,6 +583,15 @@ async function draw(){
           "<span>" + esc(t("paidSwitch")) + "</span>" +
           "<span class=sub data-paidhint=1>" + (row.paid_on ? "" : esc(t("paidHint"))) +
           "</span></label>" +
+        // The last-chance mark: a switch and a place in the queue, saved by the same button through the
+        // same request as everything above.
+        "<label class=switch><input type=checkbox data-lc=1" + (row.last_chance ? " checked" : "") + ">" +
+          "<span>" + esc(t("lcSwitch")) + "</span> " +
+          "<input type=number data-lcorder=1 min=1 max=99 style='width:5em' title='" + esc(t("lcOrder")) +
+            "' placeholder='" + esc(t("lcOrder")) + "' value='" +
+            esc(row.last_chance_order === null || row.last_chance_order === undefined
+                ? "" : String(row.last_chance_order)) + "'>" +
+          "<span class=sub>" + esc(t("lcHint")) + "</span></label>" +
         "<div class=grid>" +
           capField("provider_rpm", row) + capField("provider_tpm", row) +
           capField("provider_request_cap", row) + capField("capacity", row) +
@@ -721,6 +760,13 @@ async function draw(){
             if(input.value !== "") payload[input.dataset.cap] = Number(input.value);
           });
           if(paid) { payload.paid = paid.checked; }
+          // A switch, so false is sent too: switching a provider back out of the queue is a save.
+          const lcBox = card.querySelector('[data-lc]');
+          if(lcBox){
+            payload.last_chance = lcBox.checked;
+            const place = card.querySelector('[data-lcorder]');
+            if(lcBox.checked && place && place.value !== "") payload.last_chance_order = Number(place.value);
+          }
         }
 
         said.textContent = t("saving");
'''


def split_diff(text):
    """{repo path: {"new": bool, "hunks": [[(op, line), ...]]}} from a `git diff` (no binary files)."""
    files, current, hunk = {}, None, None
    for line in text.split("\n"):
        if line.startswith("diff --git "):
            current, hunk = {"new": False, "hunks": []}, None
            files[line.split(" b/", 1)[1].strip()] = current
        elif current is None:
            continue
        elif line.startswith("new file mode"):
            current["new"] = True
        elif line.startswith("@@"):
            hunk = []
            current["hunks"].append(hunk)
        elif hunk is not None and line[:1] in (" ", "-", "+"):
            hunk.append((line[0], line[1:]))
        elif line.startswith("\\"):
            sys.exit("a diff line without a trailing newline is not supported: " + line)
    return files


def find(lines, block):
    n = len(block)
    return [i for i in range(len(lines) - n + 1) if lines[i:i + n] == block]


def patch_text(src, hunks, path):
    """(new text, state): "done" when every hunk is already in, else "applied". Exits on a miss."""
    lines = src.split("\n")
    todo, done = [], 0
    for hunk in hunks:
        old = [t for op, t in hunk if op in " -"]
        new = [t for op, t in hunk if op in " +"]
        if find(lines, new):
            done += 1
        else:
            todo.append((old, new))
    if not todo:
        return src, "done"
    if done:
        sys.exit("%s: some hunks are already in and some are not - a partial install, look before going on" % path)
    for old, new in todo:
        where = find(lines, old)
        if len(where) != 1:
            sys.exit("%s: a hunk's context was found %d times (the live file has drifted from %s): %r"
                     % (path, len(where), BASE, old[:2]))
        lines[where[0]:where[0] + len(old)] = new
    return "\n".join(lines), "applied"


def check(text, real):
    first = text.split("\n", 1)[0]
    if real.endswith(".py") or first.startswith("#!") and "python" in first:
        ast.parse(text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    files = split_diff(DIFF)
    missing = sorted(set(TARGETS) - set(files))
    if missing:
        sys.exit("the diff does not carry: %s" % ", ".join(missing))
    plan = []
    for repo, (live, mode) in sorted(TARGETS.items()):
        real = args.root + live
        spec = files[repo]
        if spec["new"]:
            text = "\n".join(t for op, t in spec["hunks"][0] if op == "+") + "\n"
            if os.path.exists(real):
                have = io.open(real, encoding="utf-8").read()
                if have != text:
                    sys.exit("%s exists and is not what this change installs - refusing to overwrite it" % real)
                plan.append((real, have, "done", mode, True))
            else:
                plan.append((real, text, "applied", mode, True))
        else:
            src = io.open(real, encoding="utf-8").read()
            text, state = patch_text(src, spec["hunks"], real)
            plan.append((real, text, state, mode, False))
        check(plan[-1][1], real)
    for real, text, state, mode, new in plan:
        if state == "done":
            print("%s: already installed" % real)
            continue
        if args.check:
            print("%s: would be %s" % (real, "created" if new else "patched"))
            continue
        if os.path.exists(real):
            shutil.copy2(real, real + ".bak-" + SLUG)
        os.makedirs(os.path.dirname(real), exist_ok=True)
        tmp = real + ".tmp-" + SLUG
        io.open(tmp, "w", encoding="utf-8", newline="\n").write(text)
        if os.path.exists(real):
            shutil.copymode(real, tmp)
        else:
            os.chmod(tmp, mode or 0o644)
        os.replace(tmp, real)
        assert io.open(real, encoding="utf-8").read() == text
        print("%s: %s" % (real, "created" if new else "patched (backup %s.bak-%s)" % (real, SLUG)))
    if not args.check:
        print(STEPS)


if __name__ == "__main__":
    main()
