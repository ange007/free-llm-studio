#!/usr/bin/env python3
"""A panel room whose guard the canvas did not store does not run - and the check reads what was stored.

rig-panel-2026-09-24-an-unguarded-panel-room-does-not-run. Measured on LXC 109:

* /var/lib/review-server/actions.log, 2026-09-23 21:20:43: `room has NO pre_tool_use guard
  components/poster-gen/pilot-card -> f148b92e: the canvas stored no hook_config for it`, and the room ran
  to completion. Two hours earlier, 19:34:23, the same line for 4806e583 - the git-guard pilot whose events
  hold 35 hook refusals. So the line was said for a room that was guarded.
* The check read `GET /api/conversations/<id>` -> `hook_config`. That field is not the stored one:
  `_compose_conversation_info` builds it from `ConversationState`, and the SDK sets
  `state.hook_config` only in `LocalConversation._ensure_plugins_loaded()`, which runs on the first
  `send_message()`/`run()`. The dispatcher creates the room idle and sends the brief last, so at check
  time the field is null for every room, guarded or not. Measured with two throwaway rooms
  (`pilot-hooks-exp1-with` / `-without`, 2026-09-23 22:2x UTC): with `hook_config` in the create body
  meta.json held it at once, GET said null before the first message and the full config 0.01 s after a
  `run: false` message; without it all three said nothing.
* f148b92e was guarded: at 21:21:30 the canvas log has `Hook blocked action terminal: git write refused by
  hook: git checkout -- demo/index.html` (poster-gen's demo); the only other live room then, fcb9d475
  (pie-js), has no such command and no hook refusal in its events.

What this changes, in `dispatch_task` only:

1. After the create, the guard is checked in the room's own `meta.json` (the `StoredConversation` the
   event service hands to `LocalConversation(hook_config=...)`): every pre_tool_use command sent must be
   there. If not, the room is deleted with its worktree and native branch, and the caller gets a 409.
2. The brief is sent with `run: false`, which wires the hooks into the live state; `GET` must then show
   the same commands; only then is `POST /run` said. A room whose live state lost the guard never takes
   a step: it is deleted with its key, worktree and branches, and the caller gets a 409.
3. The branch tag (rig-panel-2026-09-23-a-panel-room-can-start-without-its-branch-tag-...), a different
   cause on the same dispatch: review-server runs with no HOME, so root's global safe.directory list is
   not read, and `worktree_branch` was the only git call here without `-c safe.directory`. On a repository
   the canvas user owns (components/poster-gen; measured on hooks-pilot: `env -u HOME git -C ... worktree
   list` -> exit 128 "dubious ownership") it returned "". It now passes safe.directory; and when the
   listing still misses, the tree itself is asked, and what was not found is said in actions.log and in
   the dispatch answer (`branch_why`) instead of an empty field.

Idempotent; exact anchors, exits non-zero on a miss. Usage: `.<slug>.py [path]` (default the live file).
"""
import ast
import hashlib
import os
import shutil
import sys

SLUG = "a-room-the-canvas-stored-no-guard-for-does-not-run"
TARGET = sys.argv[1] if len(sys.argv) > 1 else "/usr/local/bin/review-server"
MARK = "# rig-panel-2026-09-24-an-unguarded-panel-room-does-not-run"

HELPERS_ANCHOR = '''def dispatch_task(task, project):
    """Start one room on one task file. Returns (payload, http status)."""
'''

HELPERS = MARK + ''': where a room's guard is stored, and what happens to a room without one.
#
# `GET /api/conversations/<id>` answers `hook_config` from the room's live `ConversationState`, which the
# SDK fills only on the first message (`LocalConversation._ensure_plugins_loaded`). The dispatcher creates
# rooms idle, so reading that field right after the create said "no guard" for every room, guarded or not
# (4806e583 at 19:34 had 35 hook refusals and was reported unguarded). What the canvas stored is the room's
# `meta.json`, which is what the event service passes to `LocalConversation(hook_config=...)`.
CANVAS_CONVERSATIONS = os.environ.get("CANVAS_CONVERSATIONS",
                                      "/root/.openhands-canvas/agent-canvas/conversations")


def hook_commands(cfg):
    """The pre_tool_use commands in a hook config, as a set of strings."""
    out = set()
    for matcher in ((cfg or {}).get("pre_tool_use") or []) if isinstance(cfg, dict) else []:
        for hook in ((matcher or {}).get("hooks") or []) if isinstance(matcher, dict) else []:
            if isinstance(hook, dict) and hook.get("command"):
                out.add(str(hook["command"]))
    return out


def room_guard_missing(sent, kept, where):
    """"" when every pre_tool_use command in `sent` is in `kept`, else a sentence saying what is missing."""
    want, have = hook_commands(sent), hook_commands(kept)
    if not want:
        return "nothing was sent to compare with"
    missing = sorted(want - have)
    if missing:
        return "%s has %s of the %d pre_tool_use command(s) sent - missing %s" % (
            where, len(want) - len(missing), len(want), ", ".join(missing)[:120])
    return ""


def room_guard_stored(cid, sent):
    """"" when the canvas stored the guard this room was created with, else why not. Reads meta.json."""
    path = os.path.join(CANVAS_CONVERSATIONS, str(cid).replace("-", ""), "meta.json")
    try:
        with open(path, encoding="utf-8") as fh:
            kept = json.load(fh).get("hook_config")
    except (OSError, ValueError, AttributeError) as error:
        return "its meta.json cannot be read (%s)" % str(error)[:100]
    return room_guard_missing(sent, kept, "the stored conversation (meta.json)")


def room_guard_wired(cid, sent):
    """"" when the room's live state carries the guard, else why not. Valid after the first message."""
    try:
        kept = (canvas("/api/conversations/" + str(cid), timeout=45) or {}).get("hook_config")
    except Exception as error:                                     # noqa: BLE001
        return "the canvas would not say (%s)" % str(error)[:100]
    return room_guard_missing(sent, kept, "the room's live state")


def drop_unguarded_room(cid, project, workdir, branches, keyed):
    """Delete a room that must not run: the conversation, its key, its worktree and its branches.

    The canvas's DELETE removes the conversation directory only ("workspace is preserved"), so the tree
    and `openhands/<cid>` are removed through the canvas's own shell - the path is registered there under
    the container's name, and that shell is not the agent's tmux, so layer 3 lets the branch go.
    Returns a sentence saying what went and what did not.
    """
    cid = str(cid)
    said = []
    if not workdir:
        try:
            workdir = str(((canvas("/api/conversations/" + cid, timeout=45) or {}).get("workspace")
                           or {}).get("working_dir") or "")
        except Exception:                                          # noqa: BLE001
            workdir = ""
    try:
        request = urllib.request.Request(CANVAS + "/api/conversations/" + cid, method="DELETE")
        with urllib.request.urlopen(request, timeout=60) as response:
            response.read()
        said.append("room deleted")
    except Exception as error:                                     # noqa: BLE001
        said.append("room NOT deleted (%s)" % str(error)[:80])
    if keyed and room_keys is not None:
        try:
            gone = room_keys.revoke(cid)
            said.append("key revoked" + (" (%s)" % gone if gone else ""))
        except Exception as error:                                 # noqa: BLE001
            said.append("key NOT revoked (%s)" % str(error)[:80])
    names = ["openhands/" + cid] + [b for b in (branches or []) if b]
    repo = "/workspace/" + str(project or "")
    safe_path = re.compile(r"^/workspace/[A-Za-z0-9._/@-]+$")
    safe_branch = re.compile(r"^[A-Za-z0-9._/@-]+$")
    if own_checkout(workdir, project) and safe_path.match(workdir) and safe_path.match(repo):
        script = "git -C %s worktree remove --force %s 2>&1 | tail -1; git -C %s worktree prune; " % (
            repo, workdir, repo)
        for name in dict.fromkeys(names):
            if safe_branch.match(name):
                script += "git -C %s branch -D %s >/dev/null 2>&1 && echo DROPPED:%s; " % (repo, name, name)
        script += 'test -e %s && echo "TREE:left" || echo "TREE:gone"' % workdir
        try:
            out = post_json(CANVAS + "/api/bash/execute_bash_command",
                            {"command": script, "timeout": 120}, timeout=150) or {}
            text = str(out.get("stdout") or "") + str(out.get("stderr") or "")
            dropped = [line.split(":", 1)[1] for line in text.splitlines() if line.startswith("DROPPED:")]
            said.append("worktree %s" % ("gone" if "TREE:gone" in text else "LEFT at " + workdir))
            said.append("branches dropped: %s" % (", ".join(dropped) or "none"))
        except Exception as error:                                 # noqa: BLE001
            said.append("worktree NOT removed (%s)" % str(error)[:80])
    elif workdir:
        said.append("tree %s is not the room's own - left alone" % workdir)
    return "; ".join(said)


def worktree_branch_why(project, workdir):
    """(branch, "") from the repository's worktree listing, or ("", what the listing said instead)."""
    branch = worktree_branch(project, workdir)
    if branch:
        return branch, ""
    listing = git_in(os.path.join(PROJECTS_ROOT, project), "worktree", "list", "--porcelain", timeout=30)
    if not listing:
        return "", "the repository's `git worktree list` answered nothing"
    leaf = "/" + str(workdir).rstrip("/").rsplit("/", 2)[-2] + "/"
    near = [line[len("worktree "):] for line in listing.splitlines()
            if line.startswith("worktree ") and leaf in line]
    if near:
        return "", "the listing names this room's tree as %s, not %s" % (near[0][:160], workdir)
    return "", "the listing does not name %s at all" % workdir


'''

OLD_CHECK = '''    # ...and the canvas is asked whether it kept it: a field it ignored would look the same from here,
    # and `hook_config: null` is exactly what every panel room carried before anyone looked.
    try:
        kept = (canvas("/api/conversations/" + cid, timeout=45) or {}).get("hook_config")
        if not kept:
            note_action("room has NO pre_tool_use guard", "%s/%s" % (project, task),
                        "%s: the canvas stored no hook_config for it" % cid[:8])
    except Exception as error:                                     # noqa: BLE001
        note_action("room guard not checked", "%s/%s" % (project, task), str(error)[:120])
'''

NEW_CHECK = '''    # ...and the canvas is asked whether it kept it - in what it stored, not in `GET`'s `hook_config`,
    # which is empty for every room until its first message (see `room_guard_stored`). No guard, no room.
    ''' + MARK + '''
    unguarded = room_guard_stored(cid, guard)
    if unguarded:
        gone = drop_unguarded_room(cid, project, "", [], False)
        note_action("room REFUSED: no pre_tool_use guard", "%s/%s" % (project, task),
                    "%s: %s - %s" % (cid[:8], unguarded, gone))
        return {"ok": False, "cid": cid,
                "error": ("won't run a room the canvas stored no guard for: %s (%s)"
                          % (unguarded, gone))[:300]}, 409
'''

OLD_BRANCH = '''        branch = worktree_branch(project, workdir)
        keep["workdir"] = workdir[:256]
        if branch:
            keep["branch"] = branch[:256]
'''

NEW_BRANCH = '''        branch, branch_why = worktree_branch_why(project, workdir)
        ''' + MARK + '''
        # The listing missed it (f148b92e, 2026-09-23 21:20): ask the tree itself, the way the rename
        # above did, and say what the listing held - a room without this tag never reaches its ending.
        if not branch and own_checkout(workdir, project):
            tree_dir = workdir.replace("/workspace", PROJECTS_ROOT.rstrip("/"), 1)
            try:
                asked = subprocess.run(["git", "-c", "safe.directory=" + tree_dir, "-C", tree_dir,
                                        "branch", "--show-current"],
                                       capture_output=True, text=True, timeout=20)
                branch = (asked.stdout or "").strip() if asked.returncode == 0 else ""
                if not branch:
                    branch_why += "; the tree itself named no branch either (%s)" % (
                        (asked.stderr or "").strip()[:100] or "detached")
            except Exception as error:                              # noqa: BLE001
                branch_why += "; the tree could not be asked (%s)" % str(error)[:100]
            note_action("room branch %s" % ("from its tree" if branch else "UNKNOWN"), cid[:8],
                        "%s%s" % (branch_why, (" - tagged %s" % branch) if branch else ""))
        keep["workdir"] = workdir[:256]
        if branch:
            keep["branch"] = branch[:256]
'''

OLD_BRIEF = '''    # Last, because everything above has to be true before the agent takes a step. `run` defaults to
    # false on this route (`SendMessageRequest.run`), so it is said out loud.
    try:
        post_json(CANVAS + "/api/conversations/%s/events" % cid,
                  {"role": "user", "content": [{"type": "text", "text": brief}], "run": True},
                  timeout=240)
    except Exception as error:                                     # noqa: BLE001
        return {"ok": False, "cid": cid, "url": CANVAS_UI % cid,
                "error": "room %s was created%s but would not take its brief: %s - it is idle, and "
                         "'continue' on the rooms page will start it"
                         % (cid[:8], " and keyed" if keyed else "", str(error)[:120])}, 502
'''

NEW_BRIEF = '''    # Last, because everything above has to be true before the agent takes a step. The brief goes in
    # with `run: false` first: that first message is what wires the hooks into the room's live state
    # (`_ensure_plugins_loaded`), so it is the first moment the guard can be seen in force - and the room
    # has still not taken a step. Only then is it told to run.
    ''' + MARK + '''
    try:
        post_json(CANVAS + "/api/conversations/%s/events" % cid,
                  {"role": "user", "content": [{"type": "text", "text": brief}], "run": False},
                  timeout=240)
    except Exception as error:                                     # noqa: BLE001
        return {"ok": False, "cid": cid, "url": CANVAS_UI % cid,
                "error": "room %s was created%s but would not take its brief: %s - it is idle, and "
                         "'continue' on the rooms page will start it"
                         % (cid[:8], " and keyed" if keyed else "", str(error)[:120])}, 502
    unguarded = room_guard_wired(cid, guard)
    if unguarded:
        gone = drop_unguarded_room(cid, project, workdir, [branch, native_branch], bool(keyed))
        note_action("room REFUSED: no pre_tool_use guard", "%s/%s" % (project, task),
                    "%s: %s - %s" % (cid[:8], unguarded, gone))
        return {"ok": False, "cid": cid,
                "error": ("won't run a room whose guard is not in force: %s (%s)"
                          % (unguarded, gone))[:300]}, 409
    try:
        post_json(CANVAS + "/api/conversations/%s/run" % cid, {}, timeout=60)
    except urllib.error.HTTPError as error:
        if error.code != 409:                                      # 409 = already running, which is the goal
            return {"ok": False, "cid": cid, "url": CANVAS_UI % cid,
                    "error": "room %s took its brief but would not start: HTTP %s - it is idle, and "
                             "'continue' on the rooms page will start it" % (cid[:8], error.code)}, 502
    except Exception as error:                                     # noqa: BLE001
        return {"ok": False, "cid": cid, "url": CANVAS_UI % cid,
                "error": "room %s took its brief but would not start: %s - it is idle, and "
                         "'continue' on the rooms page will start it" % (cid[:8], str(error)[:120])}, 502
'''

OLD_RETURN = '''            "workdir": workdir, "branch": branch,
            "keyed": keyed, "keyed_why_not": key_why,
'''
NEW_RETURN = '''            "workdir": workdir, "branch": branch, "branch_why": "" if branch else branch_why,
            "keyed": keyed, "keyed_why_not": key_why,
'''

OLD_INIT = '''    workdir, branch, was = "", "", {}
    try:
        info = canvas("/api/conversations/%s" % cid, timeout=60)
'''
NEW_INIT = '''    workdir, branch, was = "", "", {}
    branch_why = "the canvas reported no working directory"
    try:
        info = canvas("/api/conversations/%s" % cid, timeout=60)
'''

# The branch tag's actual cause, measured on the first pilot of this change (7d88f5ae, 2026-09-24): the
# service runs with no HOME, so root's global `safe.directory` list is never read, and `worktree_branch`
# was the one git call on this path without `-c safe.directory` - on a repository the canvas user owns
# (components/poster-gen, every fresh pilot) git said "dubious ownership", exit 128, and it returned "".
OLD_WTB = '''    try:
        done = subprocess.run(["git", "-C", os.path.join(PROJECTS_ROOT, project),
                               "worktree", "list", "--porcelain"], capture_output=True, timeout=20)
'''
NEW_WTB = '''    ''' + MARK + ''': the service has no HOME, so root's global safe.directory
    # list is never read; without this, a repository the canvas user owns (components/poster-gen, room
    # f148b92e) answered "dubious ownership", exit 128, and the room got no `branch` tag.
    repo = os.path.join(PROJECTS_ROOT, project)
    try:
        done = subprocess.run(["git", "-c", "safe.directory=" + repo, "-C", repo,
                               "worktree", "list", "--porcelain"], capture_output=True, timeout=20)
'''

OLD_WHY = '''    leaf = "/" + str(workdir).rstrip("/").rsplit("/", 2)[-2] + "/"
    near = [line[len("worktree "):] for line in listing.splitlines()
            if line.startswith("worktree ") and leaf in line]
    if near:
        return "", "the listing names this room's tree as %s, not %s" % (near[0][:160], workdir)
    return "", "the listing does not name %s at all" % workdir
'''
NEW_WHY = '''    paths = [line[len("worktree "):].strip() for line in listing.splitlines() if line.startswith("worktree ")]
    if workdir in paths:
        return "", "the listing names %s but with no branch (detached HEAD?)" % workdir
    leaf = "/" + str(workdir).rstrip("/").rsplit("/", 2)[-2] + "/"
    near = [path for path in paths if leaf in path]
    if near:
        return "", "the listing names this room's tree as %s" % near[0][:160]
    return "", "the listing does not name %s at all" % workdir
'''

# The forced pilots (de4a68ce, 5412375b) left `.worktrees/<cid>/` behind, empty: `worktree remove` takes the
# checkout, not the per-room directory the canvas made around it.
OLD_RMDIR = '''        script += 'test -e %s && echo "TREE:left" || echo "TREE:gone"' % workdir
'''
NEW_RMDIR = '''        script += 'test -e %s && echo "TREE:left" || echo "TREE:gone"; ' % workdir
        script += "rmdir %s 2>/dev/null; true" % workdir.rsplit("/", 1)[0]
'''

EDITS = [
    ("helpers", HELPERS_ANCHOR, HELPERS + HELPERS_ANCHOR, "def drop_unguarded_room("),
    ("rmdir", OLD_RMDIR, NEW_RMDIR, 'script += "rmdir %s 2>/dev/null; true" % workdir.rsplit("/", 1)[0]'),
    ("why", OLD_WHY, NEW_WHY, 'with no branch (detached HEAD?)'),
    ("worktree_branch", OLD_WTB, NEW_WTB, '"git", "-c", "safe.directory=" + repo, "-C", repo,\n'
                                          '                               "worktree", "list"'),
    ("check", OLD_CHECK, NEW_CHECK, "unguarded = room_guard_stored(cid, guard)"),
    ("init", OLD_INIT, NEW_INIT, 'branch_why = "the canvas reported no working directory"'),
    ("branch", OLD_BRANCH, NEW_BRANCH, "branch, branch_why = worktree_branch_why(project, workdir)"),
    ("brief", OLD_BRIEF, NEW_BRIEF, "unguarded = room_guard_wired(cid, guard)"),
    ("return", OLD_RETURN, NEW_RETURN, '"branch_why": "" if branch else branch_why,'),
]


def main():
    with open(TARGET, encoding="utf-8", newline="") as fh:
        text = fh.read()
    before = hashlib.md5(text.encode()).hexdigest()
    changed = text
    for name, old, new, witness in EDITS:
        if witness in changed:
            print("%s: already applied" % name)
            continue
        count = changed.count(old)
        if count != 1:
            print("ANCHOR MISS: %s (found %d times)" % (name, count), file=sys.stderr)
            sys.exit(2)
        changed = changed.replace(old, new, 1)
        print("%s: applied" % name)
    if changed == text:
        print("nothing to do; md5 %s" % before)
        return
    ast.parse(changed)
    # Post-install assertions, on the text about to be installed.
    for _, _, _, witness in EDITS:
        assert changed.count(witness) >= 1, witness
    assert '"run": True},' not in changed.split("def dispatch_task(", 1)[1].split("\ndef ", 1)[0], \
        "dispatch_task still sends the brief with run: True"
    assert 'note_action("room has NO pre_tool_use guard"' not in changed, "the false-alarm check is still there"
    mode = os.stat(TARGET).st_mode & 0o7777
    backup = TARGET + ".bak-" + SLUG
    if not os.path.exists(backup):
        shutil.copy2(TARGET, backup)
    tmp = TARGET + ".tmp-" + SLUG
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        fh.write(changed)
    os.chmod(tmp, mode)
    os.replace(tmp, TARGET)
    with open(TARGET, encoding="utf-8", newline="") as fh:
        final = fh.read()
    assert final == changed
    assert (os.stat(TARGET).st_mode & 0o7777) == mode
    print("installed %s: md5 %s -> %s (mode %o, backup %s)"
          % (TARGET, before, hashlib.md5(final.encode()).hexdigest(), mode, backup))


if __name__ == "__main__":
    main()
