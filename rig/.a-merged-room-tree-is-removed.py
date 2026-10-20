#!/usr/bin/env python3
r"""A merged room's tree is really removed - as root on the app host - and a leftover is reported.

Measured 2026-09-23 22:08 on LXC 109 (coordinator, kontrl e2e-61, room ae2ee82f): the merge landed
(kontrl master 7937842), and git_finish_branch()'s cleanup logged
"гілка: error: failed to delete '/opt/data/cloud/mega/Domains/.worktrees/ae2ee82f.../kontrl...'". The
tree held files the room's test runs had created as root (storage/app/public/companies/...); the
cleanup runs in the canvas as uid 10001. `git worktree remove --force` dropped the registration and the
branch went, but the 48 MB directory stayed - and the only trace was a fragment inside the success line
("злито в master, гілка: ..."). It was removed by hand as root.

  * sk-run `tree-rm <leaf> --in=<tree id>` (VM 105, root): removes $PROJECTS/.worktrees/<id>/<leaf>
    and its empty parent - only once no worktree registration of the project names it (refused while
    registered; a registration list git cannot read is a refusal, never "not registered"). A tree already
    gone is success. Skips sk-worktree prep for this verb.
  * serverkit-mcp `remove_room_tree(app, worktree)` -> that verb.
  * bridge.py git_finish_branch(): after its canvas-side cleanup, tree_teardown() asks the canvas whether
    the checkout is still on disk; if so, remove_room_tree; if it is still there after that, a note says
    so under the room's card (path, size, the host's answer) instead of burying it in a log line.

A parked room's tree is not touched: its branch keeps the work, and its tree may hold what was never
committed (sk-worktree gc judges those).

Idempotent (the slug is the marker), exact anchors, exits non-zero on a miss, ast.parse / bash -n before
install, temp + os.replace, mode preserved, `.bak-<slug>` beside each file, post-install assertions.

Usage:  python3 rig/.a-merged-room-tree-is-removed.py [--bridge P] [--skrun P] [--mcp P]
        (no arguments: the three repository copies)
"""
import ast
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

SLUG = "a-merged-room-tree-is-removed"
MARK = SLUG

TOP = pathlib.Path(__file__).resolve().parent.parent / "devtools-stacks"
DEFAULTS = {"--bridge": TOP / "oh-telegram" / "bridge.py",
            "--skrun": TOP / "app-host-scripts" / "sk-run",
            "--mcp": TOP / "serverkit-mcp" / "server.py"}

SKRUN = [
    ('''    npm|install|init-demo) : ;;
''', '''    npm|install|init-demo|tree-rm) : ;;
'''),
    ('''  [ -d "$WT_DIR" ] || deny "worktree $WT_DIR does not exist"
''', '''  # a-merged-room-tree-is-removed: for tree-rm a tree that is already gone is the answer wanted.
  if [ "$verb" = tree-rm ] && [ ! -d "$WT_DIR" ]; then
    echo "already gone: $WT_DIR"
    echo "---EXIT:0---"
    exit 0
  fi
  [ -d "$WT_DIR" ] || deny "worktree $WT_DIR does not exist"
'''),
    ('''  is_component "$app" ||
''', '''  [ "$verb" = tree-rm ] || is_component "$app" ||
'''),
    ('''case "$verb" in
  tests)
''', '''case "$verb" in
  tree-rm)
    # a-merged-room-tree-is-removed: what is left on disk of a room's tree once git no longer knows it.
    # The canvas removes a merged room's tree as uid 10001, and files a room's test runs created as root
    # stop it half-way: the registration goes, the directory stays (ae2ee82f, 48 MB). This runs as root.
    # Refused while the tree is still registered - that is `git worktree remove`'s business, and it is
    # what keeps a live room's tree out of reach. A list git cannot read is a refusal, not "not listed".
    [ -n "$WT_KEY" ] || deny "tree-rm takes --in=<the room's tree id>"
    canon="$(app_source "$app")"
    keydir="$(basename "$(dirname "$WT_DIR")")"
    reg="$(git -c safe.directory='*' -C "$canon" worktree list --porcelain 2>&1)" ||
      deny "cannot read the worktrees of $canon: $(printf '%s' "$reg" | head -1)"
    if printf '%s\\n' "$reg" | grep -q "^worktree .*/\\.worktrees/$keydir/$app\\$"; then
      deny "$WT_DIR is still a registered worktree of $canon - git worktree remove it first"
    fi
    size="$(du -sh "$WT_DIR" 2>/dev/null | cut -f1)"
    rm -rf "$WT_DIR"
    parent="$(dirname "$WT_DIR")"
    rm -f "$parent"/.sk-worktree-* 2>/dev/null
    rmdir "$parent" 2>/dev/null
    log "tree-rm app=$app tree=$WT_DIR size=${size:-?}"
    if [ -e "$WT_DIR" ]; then
      echo "STILL THERE: $WT_DIR - $(find "$WT_DIR" -mindepth 1 -print -quit 2>/dev/null)"
      echo "---EXIT:1---"
      exit 0
    fi
    echo "removed: $WT_DIR (${size:-?}), as root on the app host"
    echo "---EXIT:0---"
    exit 0
    ;;
  tests)
'''),
]
SKRUN_ASSERT = ["  tree-rm)", "npm|install|init-demo|tree-rm) : ;;", '[ "$verb" = tree-rm ] || is_component "$app" ||']

MCP = [(
    '''@mcp.tool()
def install_deps(''', '''@mcp.tool()
def remove_room_tree(app: str, worktree: str) -> dict:
    """Remove what is left on disk of a room's tree after it was merged and deregistered.

    Runs as root on the app host, so files a room's test runs created as root go too. Refused while the
    tree is still a registered worktree of its project (a-merged-room-tree-is-removed).
    """
    return _remote("tree-rm", app, "", worktree)


@mcp.tool()
def install_deps(''')]
MCP_ASSERT = ['return _remote("tree-rm", app, "", worktree)']

HELPER = r'''def tree_teardown(cid, project, host_home):
    """a-merged-room-tree-is-removed: make sure a merged room's checkout is really gone from disk.

    The canvas-side cleanup runs as uid 10001; files a room's test runs made as root stop it half-way.
    So: ask whether the checkout is still there, and if it is, have the app host remove it as root. A tree
    that survives both is said under the room's card - path, size, the host's answer. Returns that text
    ("" when the tree is gone).
    """
    host_home = str(host_home or "").rstrip("/")
    if not host_home.startswith(CANON_ROOT + "/.worktrees/"):
        return ""
    checkout = tree_checkout(host_home, project)
    probe = ('if [ -e %s ]; then echo "LEFT:$(du -sh %s 2>/dev/null | cut -f1)"; else echo GONE; fi'
             % (checkout, checkout))
    try:
        seen = str((oh_post("/bash/execute_bash_command", {"command": probe, "timeout": 120}) or {})
                   .get("stdout") or "")
    except Exception as e:                                       # noqa: BLE001
        seen = "LEFT:? (%s)" % str(e)[:60]
    if "GONE" in seen and "LEFT:" not in seen:
        log("merge:", "%s: дерево %s прибране" % (project, checkout))
        return ""
    size = seen.split("LEFT:", 1)[-1].strip().split()[0] if "LEFT:" in seen else "?"
    got = sk_call("remove_room_tree", {"app": project_leaf(project), "worktree": os.path.basename(host_home)},
                  timeout=400)
    said = " ".join(strip_ansi(str((got or {}).get("output") or (got or {}).get("error") or "")).split())
    if isinstance(got, dict) and got.get("exit_code") == 0:
        log("merge:", "%s: дерево прибрав app host: %s" % (project, said[:160]))
        return ""
    text = ("Злито, але дерево кімнати лишилось на диску: %s (%s). App host відповів: %s. Його прибере "
            "`sk-worktree gc` або рука на app host." % (checkout, size, said[:300] or "нічого"))
    log("merge:", "%s: %s" % (project, text[:200]))
    try:
        if not card_note(cid, text):
            say_conv(cid, text)
    except Exception as e:                                       # noqa: BLE001
        log("merge:", "про дерево не сказав: %s" % str(e)[:80])
    return text


'''

BRIDGE = [
    ('''        gone = oh_post("/bash/execute_bash_command",
                       {"command": "; ".join(cleanup), "timeout": 90}) or {}
        log("merge:", "%s злито в master, гілка: %s" % (project, " ".join(str(gone.get("stdout") or "").split())[:60]))
''', '''        gone = oh_post("/bash/execute_bash_command",
                       {"command": "; ".join(cleanup), "timeout": 90}) or {}
        log("merge:", "%s злито, прибирання: %s" % (project, " ".join(str(gone.get("stdout") or "").split())[:200]))
        # a-merged-room-tree-is-removed: the checkout is really gone, or the owner hears that it is not.
        if home:
            try:
                tree_teardown(cid, project, host_home)
            except Exception as e:                               # noqa: BLE001
                log("merge:", "%s: дерево не перевірив - %s" % (project, str(e)[:100]))
'''),
    ('''def conversation_projects(cid):
''', HELPER + '''def conversation_projects(cid):
'''),
]
BRIDGE_ASSERT = ["def tree_teardown(cid, project, host_home):", "tree_teardown(cid, project, host_home)"]


def check_syntax(text, path, kind):
    if kind == "python":
        ast.parse(text, filename=str(path))
        return
    done = subprocess.run(["bash", "-n"], input=text.encode("utf-8"), capture_output=True)
    if done.returncode != 0:
        print("%s: bash -n failed: %s" % (path, done.stderr.decode("utf-8", "replace").strip()[:300]))
        sys.exit(4)


def patch(path, pairs, kind, must):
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
        check_syntax(text, path, kind)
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
    check_syntax(text, path, kind)
    for needle in must:
        if needle not in text:
            print("post-install check failed: %s lacks %r" % (path.name, needle))
            sys.exit(3)


def main(argv):
    chosen = {}
    it = iter(argv)
    for flag in it:
        if flag not in DEFAULTS:
            sys.exit("unknown argument %s (want --bridge / --skrun / --mcp PATH)" % flag)
        chosen[flag] = pathlib.Path(next(it))
    if not argv:
        chosen = dict(DEFAULTS)
    if "--skrun" in chosen:
        patch(chosen["--skrun"], SKRUN, "shell", SKRUN_ASSERT)
    if "--mcp" in chosen:
        patch(chosen["--mcp"], MCP, "python", MCP_ASSERT)
    if "--bridge" in chosen:
        patch(chosen["--bridge"], BRIDGE, "python", BRIDGE_ASSERT)
    print("ok")


main(sys.argv[1:])
