#!/usr/bin/env python3
r"""A merge pressed in the panel says what happened - merged, or refused and why - in Telegram and in the panel.

Measured 2026-09-23 on LXC 109 (task from the coordinator, kontrl e2e-61, room ae2ee82f): the owner
pressed "злити" in the panel twice. review-server /api/decide only wrote <cid>.decision.json and answered
ok ("рішення передано містку"). bridge.py take_reviews() consumed it and called git_finish_branch(),
which refused both times (bridge log 22:01:14 and 22:02:18: "merge: kontrl відмова: дерево на master,
незакомічене: M phpunit.xml, M resources/js/src/shims-vue-globals.d.ts, M tests/e2e/screenshots/...,
?? file-url-probe.cjs"). The bridge then set row["committed"] = True anyway and said in the room
"Рев'ю погоджено: гілку %s злито (%s)" whatever the result - so the owner was told nothing true, and the
room was marked done.

bridge.py:
  * decide_merge(): git_finish_branch()'s own results decide. Merged / already merged -> committed and
    merged recorded, "Злито в <target>". Anything else -> nothing recorded (the decision stays
    retryable: pressing "злити" again tries again), and a note says exactly what is in the way and what
    would clear it - for a dirty main tree, "основна тека <project> має незакомічені зміни: <files>", which
    the bridge never stashes, commits or cleans.
  * the note threads under the room's card when there is one (cards/<cid>.json, card_note), else it
    goes to the room's topic / the group like every other room message.
  * the outcome is written to reviews/<cid>.decision.result (not *.json: take_reviews() reads every
    *.json there as a review to hand to the room) with the decision's id, for the panel to show.
  * park writes its outcome the same way.

review-server:
  * /api/decide writes an `id` into the decision and answers {"ok": true, "pending": <id>}.
  * GET /api/decide/result?cid=<cid> returns that outcome file (or null while the bridge has not acted).
  * the review page polls it after a decision and shows the bridge's answer - "Злито в …" or the refusal
    with its reason - instead of stopping at "рішення передано містку".

Idempotent (the slug is the marker), exact anchors, exits non-zero on a miss, ast.parse before install,
temp + os.replace, mode preserved, `.bak-<slug>` beside each file, post-install assertions.

Usage:  python3 rig/.a-panel-merge-says-what-happened.py [--bridge P] [--panel P]
        (no arguments: the two repository copies)
"""
import ast
import os
import pathlib
import shutil
import sys
import tempfile

SLUG = "a-panel-merge-says-what-happened"
MARK = SLUG

TOP = pathlib.Path(__file__).resolve().parent.parent / "devtools-stacks"
DEFAULTS = {"--bridge": TOP / "oh-telegram" / "bridge.py",
            "--panel": TOP / "host-scripts" / "review-server"}

HELPERS = r'''# a-panel-merge-says-what-happened: the outcome of a merge or park the panel asked for. The decision
# file is consumed either way; what makes it retryable is that nothing is recorded as done unless
# git_finish_branch() says it merged, so the owner's next press tries again.
def merge_unblock(project, state, detail):
    """What would let this merge through, in the owner's words. The bridge clears none of it itself."""
    detail = " ".join(str(detail or "").split())
    if state == "брудне дерево":
        files = detail.split("незакомічене:", 1)[-1].strip() or detail
        return ("основна тека %s має незакомічені зміни: %s. Я її не чіпаю (не ховаю, не комічу, не "
                "чищу) - закоміть або прибери це сам(а), тоді «злити» ще раз." % (project, files))
    if state == "без зеленого прогону":
        return "%s: ворота злиття зачинені - %s." % (project, detail)
    if state == "конфлікт":
        return ("%s: злиття в `%s` дає конфлікт - %s. Гілку лишено як є."
                % (project, base_branch_name(project) or "базову гілку", detail))
    if state.startswith("не перемкнулось"):
        return "%s: основна тека не перемкнулась на базову гілку (%s)." % (project, detail)
    return "%s: %s (%s)." % (project, state, detail or "без подробиць")


def decision_result(cid, payload, state, text, results=None):
    """The outcome for the panel: reviews/<cid>.decision.result - not *.json, which take_reviews reads."""
    import tempfile
    body = {"cid": cid, "id": str((payload or {}).get("id") or ""), "action": (payload or {}).get("action"),
            "state": state, "text": text, "at": datetime.utcnow().isoformat() + "Z",
            "results": [[str(p), str(s), str(d)[:300]] for p, s, d in (results or [])]}
    try:
        os.makedirs(REVIEW_DIR, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=REVIEW_DIR, prefix=".%s." % str(cid)[:8])
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(body, fh, ensure_ascii=False)
        os.chmod(tmp, 0o644)
        os.replace(tmp, os.path.join(REVIEW_DIR, "%s.decision.result" % cid))
    except Exception as e:                                       # noqa: BLE001
        log("рішення:", "%s: результат для панелі не записався - %s" % (str(cid)[:8], str(e)[:100]))


def decide_merge(cid, row, projects, branch, payload):
    """The panel's "злити": git_finish_branch()'s own results decide what is recorded and said."""
    results = git_finish_branch(cid, projects, branch, row.get("title") or "рев'ю погоджено")
    merged = [(p, d) for p, s, d in results if s == "злито"]
    already = [p for p, s, _d in results if s == "вже злито"]
    stuck = [(p, s, d) for p, s, d in results if s not in ("злито", "вже злито")]
    into = merge_target(projects)
    if stuck or not results:
        state = "refused"
        lines = ["Злиття з панелі НЕ відбулось - гілка `%s` лишилась як була, запис не позначено "
                 "злитим; після виправлення натисни «злити» ще раз." % branch, ""]
        lines += ["• " + merge_unblock(p, s, d) for p, s, d in stuck] or [
            "• у записі немає проектів - зливати нічого"]
        if merged:
            lines += ["", "Частково злито: %s." % ", ".join("%s %s" % pd for pd in merged)]
        text = NL.join(lines)
    else:
        state = "merged"
        fresh = recall_goal(cid) or {}
        fresh["committed"] = True
        fresh["merged"] = True
        save_goal(cid, fresh)
        text = ("Злито в %s з панелі: %s. Гілку видалено, проект відпущено."
                % (into, ", ".join("%s %s" % pd for pd in merged) or
                   "уже було злито раніше (%s)" % ", ".join(already)))
        try:
            card_resolved(cid, "merged")
        except Exception:                                        # noqa: BLE001
            pass
    log("рішення:", "%s: злиття з панелі - %s: %s" % (str(cid)[:8], state, " ".join(text.split())[:160]))
    decision_result(cid, payload, state, text, results)
    if not card_note(cid, text):
        say_conv(cid, text)
    return state


'''

BRIDGE = [
    ('''def take_reviews():
''', HELPERS + '''def take_reviews():
'''),
    ('''                if action == "merge" and branch:
                    results = git_finish_branch(cid, projects, branch,
                                                row.get("title") or "рев'ю погоджено")
                    row["committed"] = True
                    save_goal(cid, row)
                    say_conv(cid, "Рев'ю погоджено: гілку %s злито (%s)." % (branch, results))
                elif action == "park" and branch:
                    detach_branch(cid, projects)
                    row["parked"] = branch
                    row.pop("branch", None)
                    save_goal(cid, row)
                    say_conv(cid, "Гілку %s лишила як є, проект відпущено." % branch)
''', '''                if action == "merge" and branch:
                    # a-panel-merge-says-what-happened: the merge's own outcome decides; it used to be
                    # recorded as committed and announced as merged whatever git_finish_branch said.
                    decide_merge(cid, row, projects, branch, payload)
                elif action == "park" and branch:
                    done_park, _freed = detach_branch(cid, projects)
                    row = recall_goal(cid) or row
                    row["parked"] = branch
                    row.pop("branch", None)
                    save_goal(cid, row)
                    said = "Гілку %s лишила як є, проект відпущено (%s)." % (
                        branch, ", ".join("%s -> %s" % pair for pair in done_park) or "-")
                    decision_result(cid, payload, "parked", said)
                    try:
                        card_resolved(cid, "parked")
                    except Exception:                            # noqa: BLE001
                        pass
                    if not card_note(cid, said):
                        say_conv(cid, said)
                elif action in ("merge", "park"):
                    said = "Рішення з панелі (%s) не виконано: у записі кімнати немає гілки." % action
                    decision_result(cid, payload, "refused", said)
                    say_conv(cid, said)
'''),
]
BRIDGE_ASSERT = ["def decide_merge(cid, row, projects, branch, payload):",
                 "decide_merge(cid, row, projects, branch, payload)", '"%s.decision.result" % cid']
BRIDGE_ABSENT = ['"Рев\'ю погоджено: гілку %s злито (%s)."']

PANEL = [
    ('''    "/api/comment", "/api/comment/drop", "/api/viewed", "/api/send", "/api/decide",
''', '''    "/api/comment", "/api/comment/drop", "/api/viewed", "/api/send", "/api/decide",
    "/api/decide/result",                                   # a-panel-merge-says-what-happened
'''),
    ('''        if parts.path == "/api/comments":
            return self._json(load_draft(task["cid"]) if task else
                              {"comments": [], "note": "", "viewed": []})
        return self._json({"error": "no such path"}, 404)
''', '''        if parts.path == "/api/comments":
            return self._json(load_draft(task["cid"]) if task else
                              {"comments": [], "note": "", "viewed": []})
        # a-panel-merge-says-what-happened: what the bridge did with the last decision, once it has.
        if parts.path == "/api/decide/result":
            if not task:
                return self._json({"ok": False, "error": "no such task"}, 400)
            try:
                with open(os.path.join(REVIEW_DIR, "%s.decision.result" % task["cid"]),
                          encoding="utf-8") as handle:
                    return self._json({"ok": True, "result": json.load(handle)})
            except FileNotFoundError:
                return self._json({"ok": True, "result": None})
            except Exception as error:                                 # noqa: BLE001
                return self._json({"ok": False, "error": str(error)[:120]})
        return self._json({"error": "no such path"}, 404)
'''),
    ('''            os.makedirs(REVIEW_DIR, exist_ok=True)
            with open(os.path.join(REVIEW_DIR, "%s.decision.json" % cid), "w", encoding="utf-8") as handle:
                json.dump({"cid": cid, "action": action, "branch": task.get("branch"),
                           "base": task.get("base")}, handle, ensure_ascii=False)
            return self._json({"ok": True})
''', '''            os.makedirs(REVIEW_DIR, exist_ok=True)
            # a-panel-merge-says-what-happened: the decision carries an id, the answer names it, and
            # the page waits for the bridge's outcome with that id instead of stopping at "passed on".
            pending = "%d-%s" % (int(time.time() * 1000), os.urandom(3).hex())
            try:
                os.remove(os.path.join(REVIEW_DIR, "%s.decision.result" % cid))
            except OSError:
                pass
            with open(os.path.join(REVIEW_DIR, "%s.decision.json" % cid), "w", encoding="utf-8") as handle:
                json.dump({"cid": cid, "action": action, "branch": task.get("branch"),
                           "base": task.get("base"), "id": pending}, handle, ensure_ascii=False)
            return self._json({"ok": True, "pending": pending})
'''),
    ('''  const r = await post("/api/decide", {cid: cur, action: action});
  // The server's own words, and for a failure they stay on screen long enough to be quoted.
  toast(r.ok ? t("decided") : t("failed", {e: r.error || "?"}), r.ok ? "" : "bad");
}
''', '''  const r = await post("/api/decide", {cid: cur, action: action});
  // The server's own words, and for a failure they stay on screen long enough to be quoted.
  toast(r.ok ? t("decided") : t("failed", {e: r.error || "?"}), r.ok ? "" : "bad");
  // a-panel-merge-says-what-happened: "passed on" is not an outcome - wait for the bridge's own.
  if(r.ok && r.pending) waitDecision(cur, r.pending);
}

async function waitDecision(cid, id){
  for(let i = 0; i < 100; i++){
    await new Promise(done => setTimeout(done, 3000));
    let got = null;
    try { got = await get("/api/decide/result?cid=" + encodeURIComponent(cid)); } catch(e) { continue; }
    const res = got && got.result;
    if(!res || res.id !== id) continue;
    toast(res.text, res.state === "refused" ? "bad" : "");
    return;
  }
  toast(t("decideSlow"), "bad");
}
'''),
    ('''decided:"рішення передано містку",''',
     '''decided:"рішення передано містку", decideSlow:"місток ще не відповів - результат прийде в Telegram",'''),
    ('''decided:"decision passed to the bridge",''',
     '''decided:"decision passed to the bridge", decideSlow:"the bridge has not answered yet - the outcome will come in Telegram",'''),
]
PANEL_ASSERT = ['if parts.path == "/api/decide/result":', '"pending": pending', "waitDecision(cur, r.pending)",
                "decideSlow:"]


def patch(path, pairs, must, absent=()):
    path = pathlib.Path(path)
    text = path.read_text(encoding="utf-8")
    if MARK in text:
        print("%s: already patched - nothing changed" % path.name)
    else:
        for old, _new in pairs:
            if text.count(old) != 1:
                print("%s: anchor found %d times (want 1):\n%s" % (path.name, text.count(old), old[:240]))
                sys.exit(2)
        for old, new in pairs:
            text = text.replace(old, new, 1)
        ast.parse(text, filename=str(path))
        mode = os.stat(path).st_mode & 0o7777
        bak = path.with_name(path.name + ".bak-" + SLUG)
        if not bak.exists():
            shutil.copy2(path, bak)
        fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix="." + path.name + ".")
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
        print("%s: patched (%d anchors), backup %s" % (path.name, len(pairs), bak.name))
    text = path.read_text(encoding="utf-8")
    ast.parse(text, filename=str(path))
    for needle in must:
        if needle not in text:
            print("post-install check failed: %s lacks %r" % (path.name, needle))
            sys.exit(3)
    for needle in absent:
        if needle in text:
            print("post-install check failed: %s still has %r" % (path.name, needle))
            sys.exit(3)


def main(argv):
    chosen = {}
    it = iter(argv)
    for flag in it:
        if flag not in DEFAULTS:
            sys.exit("unknown argument %s (want --bridge / --panel PATH)" % flag)
        chosen[flag] = pathlib.Path(next(it))
    if not argv:
        chosen = dict(DEFAULTS)
    if "--bridge" in chosen:
        patch(chosen["--bridge"], BRIDGE, BRIDGE_ASSERT, BRIDGE_ABSENT)
    if "--panel" in chosen:
        patch(chosen["--panel"], PANEL, PANEL_ASSERT)
    print("ok")


main(sys.argv[1:])
