#!/usr/bin/env python3
"""The lead card on the providers page, on the devtools host (LXC 109).

rig-model-2026-10-04-a-presiding-service-for-planning-and-review. The provider card gets the lead mark: a switch
and a place among the lead providers, saved by the same button through the same request as last chance, the
gateway's sentence on the status line, the lane's spend per caller kind (split, review, scout), and a warning when
the provider is both lead and last chance (the owner may set both; nothing sets it for them). The gateway half is
the sibling script `.presiding-service-for-planning-and-review-gateway.py`.

  devtools (109)  /usr/local/share/review-panel/pages/providers.html  + the lead switch, the place, the status
                                                   line, the per-kind spend line and the both-marked warning

The rigcore modules the panel, the bridge and rig-autodispatch import (split, gateway, panel/providers,
review/independence, review/reviewer, review/static) are NOT patched here:
`devtools-stacks/rig-core/install --ref <sha>` deploys them. The page is read from disk (no restart for it).

The change is carried as a unified diff against the repo file at the commit before it (`BASE`, origin/main),
applied by exact context: a hunk whose context is not in the live file exits non-zero and writes nothing (the
live file has drifted - look before going on). The live md5 is printed against the md5 of origin/main. Nothing is
restarted here: the operator's commands are printed at the end, in order.

Usage:  python3 this.py [--root DIR] [--check]      (--root prefixes every path, for a rehearsal;
                                                     --check only says what would happen)
Idempotent; the touched file gets a .bak-<slug> copy beside it.
"""
import argparse
import ast
import hashlib
import io
import os
import shutil
import sys

SLUG = "presiding-service-for-planning-and-review-devtools"
BASE = "9d4d98d"
# repo path -> (live path, mode for a NEW file or None to keep the existing file's)
TARGETS = {
    "devtools-stacks/review-panel/pages/providers.html": ("/usr/local/share/review-panel/pages/providers.html", None),
}
BASE_MD5 = {
    "devtools-stacks/review-panel/pages/providers.html": "2895bfee528e590f97b4bfdd91acdc25",
}
STEPS = """
Installed on the devtools host. Next, as root on that host, in this order:

  1. devtools-stacks/rig-core/install --ref <the sha on origin/main that carries this change>
     # rigcore: split.py (asks `lead`, falls back to `strong`), gateway.py, panel/providers.py,
     # review/independence.py, review/reviewer.py, review/static.py (the bridge container, review-server and
     # rig-autodispatch import it; `install` restarts them and checks the logs)
  2. systemctl restart review-server && journalctl -u review-server --since -1min | grep -i traceback
  3. rig/panel-smoke                              # read-only look at the live panel

The gateway script goes first: until the lane `lead` exists the splitter asks `strong` (a 400/404 on `lead` is
answered by one retry on `strong`), and the reviewer never sees a `lead` lane to pick.
"""

DIFF = r'''
diff --git a/devtools-stacks/review-panel/pages/providers.html b/devtools-stacks/review-panel/pages/providers.html
index e43ddce..dad9351 100644
--- a/devtools-stacks/review-panel/pages/providers.html
+++ b/devtools-stacks/review-panel/pages/providers.html
@@ -66,6 +66,11 @@ addDict({
     paidSwitch: "використовувати платні запити", paidHint: "вимкнено — платні моделі не маршрутизуються сюди",
     lcSwitch: "остання надія (платні гроші лише з останнього щабля драбини)", lcOrder: "місце в черзі (1 — першим)",
     lcHint: "черга last-chance: лише ПЛАТНІ моделі цього провайдера зникають з усіх інших лейнів (безкоштовні `:free` лишаються в звичайних лейнах); гроші витрачає лише кімната, у якої вільні щаблі вже провалились",
+    leadSwitch: "головний сервіс (single-shot: розбиття, рев'ю, розвідка)", leadOrder: "місце серед головних (1 — першим)",
+    leadHint: "лейн lead: цей провайдер веде його першим, далі найсильніші безкоштовні моделі; кімнати, що пишуть код, його не отримують",
+    leadStatus: "головний сервіс", leadPlace: "місце {n}", leadNoPlace: "місце не задано — в кінці",
+    leadSpend: "витрачено: ${day} за добу, ${week} за тиждень", leadKind: "{kind}: {calls} викл. ${usd}",
+    leadBoth: "УВАГА: цей провайдер і «остання надія», і головний — його гроші витрачає і останній щабель драбини, і лейн lead",
     lcStatus: "остання надія", lcPlace: "місце {n} у черзі", lcNoPlace: "місце не задано — в кінці черги", lcSpend: "витрачено: ${day} за добу, ${week} за тиждень ({calls} викликів)", lcRoom: "кімната {room}, щабель {rung}: ${usd}",
     calls: "викликів", failed: "провалів", ofDay: "від добової", pending: "чекає на шлюз",
     results: "Відповіді шлюзу", nothing: "поки нічого",
@@ -116,6 +121,11 @@ addDict({
     paidSwitch: "use paid requests", paidHint: "off - paid models are not routed here",
     lcSwitch: "last chance (pay-as-you-go money only from the ladder's last rung)", lcOrder: "place in the queue (1 = first)",
     lcHint: "the last-chance queue: only this provider's PRICED models leave every other lane (its free `:free` models stay in the normal lanes); only a room whose free rungs have failed can spend it",
+    leadSwitch: "lead (presiding service: single-shot split, review, scout)", leadOrder: "place among the lead providers (1 = first)",
+    leadHint: "the lane `lead`: this provider heads it first, then the strongest free models; rooms that write code never get it",
+    leadStatus: "lead", leadPlace: "place {n}", leadNoPlace: "no place set - at the back",
+    leadSpend: "spent: ${day} today, ${week} this week", leadKind: "{kind}: {calls} calls ${usd}",
+    leadBoth: "WARNING: this provider is both last chance and lead - its money is spent by the ladder's last rung AND by the lead lane",
     lcStatus: "last chance", lcPlace: "place {n} in the queue", lcNoPlace: "no place set - at the back of the queue", lcSpend: "spent: ${day} today, ${week} this week ({calls} calls)", lcRoom: "room {room}, rung {rung}: ${usd}",
     calls: "calls", failed: "failed", ofDay: "of the day", pending: "waiting for the gateway",
     results: "What the gateway answered", nothing: "nothing yet",
@@ -280,7 +290,7 @@ function requestLine(status){
                          bad: true};
   const route = routeLine(result.route);
   // The last-chance sentence is the answer to that switch, so it stays on the line next to the route.
-  const lc = (result.did || []).filter(line => /^last chance/i.test(String(line))).join("; ");
+  const lc = (result.did || []).filter(line => /^(last chance|lead:)/i.test(String(line))).join("; ");
   return {text: route ? [route, lc].filter(Boolean).join(" · ") : ((result.did || []).join("; ") || t("saved")),
           bad: !!(result.route && (result.route.state === "missing" || result.route.state === "error"))};
 }
@@ -435,7 +445,7 @@ async function draw(){
     const bad = !last.ok || (last.route && (last.route.state === "missing" || last.route.state === "error"));
     // The gateway's own sentence for the last-chance mark rides on the same line: it is the result of
     // the save that was just pressed, and the only place that says whether the mark was taken.
-    const lc = (last.did || []).filter(line => /^last chance/i.test(String(line))).join("; ");
+    const lc = (last.did || []).filter(line => /^(last chance|lead:)/i.test(String(line))).join("; ");
     const text = !last.ok ? t("stFail", {why: last.error || "?"}) : [route, lc].filter(Boolean).join(" · ");
     return text ? {text: text, bad: !!bad} : null;
   };
@@ -457,6 +467,25 @@ async function draw(){
     return text;
   };
 
+  // The lead line of a card (rig-model-2026-10-04): whether the provider presides over single-shot planning,
+  // where it stands among the lead providers, and what the lane spent through it per caller kind (split,
+  // review, scout). "" when there is nothing to say.
+  const leadLine = row => {
+    const spent = row.lead_spend;
+    if(!row.lead && !spent) return "";
+    let text = t("leadStatus") + ": " + (row.lead
+      ? (row.lead_order ? t("leadPlace", {n: row.lead_order}) : t("leadNoPlace")) : "off");
+    if(spent){
+      text += " · " + t("leadSpend", {day: Number(spent.day_usd || 0).toFixed(3),
+                                      week: Number(spent.week_usd || 0).toFixed(3)});
+      ["split", "review", "scout"].forEach(kind => {
+        const k = (spent.kinds || {})[kind] || {};
+        text += " · " + t("leadKind", {kind: kind, calls: k.calls || 0, usd: Number(k.usd || 0).toFixed(3)});
+      });
+    }
+    return text;
+  };
+
   // A pill that explains itself on hover when the registry has something to say, and does not carry an
   // empty attribute when it has not.
   const pillWithNote = (label, note, look) =>
@@ -555,6 +584,11 @@ async function draw(){
           esc(t("lastSave")) + ":</b> " + esc(lastLine(row).text) + "</div>" : "") +
         (lcLine(row) ? "<div class=row data-lcline=1><b>" + esc(t("lcStatus")) + ":</b> " +
           esc(lcLine(row).slice(lcLine(row).indexOf(":") + 2)) + "</div>" : "") +
+        (leadLine(row) ? "<div class=row data-leadline=1><b>" + esc(t("leadStatus")) + ":</b> " +
+          esc(leadLine(row).slice(leadLine(row).indexOf(":") + 2)) + "</div>" : "") +
+        // Lead AND last chance is allowed only because the owner set both; the card says so, loudly.
+        (row.lead_both ? "<div class=row data-leadwarn=1 style='color:var(--bad)'><b>" + esc(t("leadBoth")) +
+          "</b></div>" : "") +
         (limits.source ? "<div class=row><b>" + esc(t("source")) + ":</b> " +
           esc(limits.source) + "</div>" : "") +
         (row.api_base_alt ? "<div class=row><b>" + esc(t("altBase")) + ":</b> <code>" +
@@ -592,6 +626,14 @@ async function draw(){
             esc(row.last_chance_order === null || row.last_chance_order === undefined
                 ? "" : String(row.last_chance_order)) + "'>" +
           "<span class=sub>" + esc(t("lcHint")) + "</span></label>" +
+        // The lead mark (presiding service): the same shape, saved by the same button in the same request.
+        "<label class=switch><input type=checkbox data-lead=1" + (row.lead ? " checked" : "") + ">" +
+          "<span>" + esc(t("leadSwitch")) + "</span> " +
+          "<input type=number data-leadorder=1 min=1 max=99 style='width:5em' title='" + esc(t("leadOrder")) +
+            "' placeholder='" + esc(t("leadOrder")) + "' value='" +
+            esc(row.lead_order === null || row.lead_order === undefined
+                ? "" : String(row.lead_order)) + "'>" +
+          "<span class=sub>" + esc(t("leadHint")) + "</span></label>" +
         "<div class=grid>" +
           capField("provider_rpm", row) + capField("provider_tpm", row) +
           capField("provider_request_cap", row) + capField("capacity", row) +
@@ -767,6 +809,13 @@ async function draw(){
             const place = card.querySelector('[data-lcorder]');
             if(lcBox.checked && place && place.value !== "") payload.last_chance_order = Number(place.value);
           }
+          // The lead mark travels the same way: false is a value, so switching it off is a save too.
+          const leadBox = card.querySelector('[data-lead]');
+          if(leadBox){
+            payload.lead = leadBox.checked;
+            const leadPlace = card.querySelector('[data-leadorder]');
+            if(leadBox.checked && leadPlace && leadPlace.value !== "") payload.lead_order = Number(leadPlace.value);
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
            live_md5 = hashlib.md5(io.open(real, "rb").read()).hexdigest()
            print("%s: md5 %s %s" % (real, live_md5, "= origin/main at %s" % BASE if live_md5 == BASE_MD5.get(repo)
                                     else "differs from origin/main at %s (the hunks are matched by context "
                                          "below; a miss stops the install)" % BASE))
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
