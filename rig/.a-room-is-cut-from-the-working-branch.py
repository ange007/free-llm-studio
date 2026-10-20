#!/usr/bin/env python3
r"""A room is cut from, and merged back into, the branch its project is actually worked on.

Measured 2026-09-23 on VM 105 and LXC 109 (task
docs/TASKS/proposed/rig-canvas-2026-09-23-pie-js-rooms-are-cut-from-main-while-the-owner-works-on-future.md):
components/pie-js is worked on `future` (22bd3ea - six pie-editor split commits and the demo commit; the
canonical checkout and /opt/stacks/pie-js-demo stand on it), while `main` is 7b84692 from 2026-09-16.
Every pie-js room branch of the last 14 days (task/components-pie-js-* and openhands/*) has merge-base
7b84692 with future. Four places chose the base, all by name and none by what the owner works on:

  * the canvas's vendored `_get_worktree_start_point()` (agent-server 1.49.3,
    conversation_service.py md5 eafe6e0e): origin/HEAD, else local `main`, else `master`, else HEAD.
    Not this rig's code; a panel dispatch (review-server) never corrected it, so a panel room of pie-js
    started on main and one of JQueryFormStyler-Modern / jQuery.myData on origin/release (2019).
  * bridge.py `worktree_rebase_to_local()`: `reset --hard` onto master, else main.
  * bridge.py `base_branch_cmd()`: master, else main, else the checkout's branch - read by branch_load,
    branch_summary, diff_smells, conflict_context and goal-watch's branch_files; and git_finish_branch /
    detach_branch / apply_conflict_patch / conflict_dispatch_key did `checkout master` and
    `rev-parse master` literally, so a pie-js merge card could not have merged at all ("не перемкнулось
    на master"), and it said "злити в master" for a project that has none.
  * review-server `base_branch()`: origin/HEAD, else main, master, future - the panel's diff base.
  * sk-worktree `add` (VM 105, no caller in the rig, by hand only): master, else main.

The rule now, the same text in all three files (`BASE` in shell, `base_branch()` in the panel):

  1. declared: the first line of `.freellm/branch` in the project's main tree, when it names a local
     branch - the per-project override, written by the owner;
  2. the branch the project's main tree has checked out (read from the common git dir, so it is the
     main tree's HEAD even when asked from inside a room's worktree), unless it is a room's own branch
     (task/*, openhands/*, review/*) - the canonical checkout is what the owner and the demo stand on;
  3. master, else main, else whatever is checked out - the old answer, kept as the fallback.

Evaluated for every project BEFORE switching (inside agent-canvas, /workspace/<project>): only pie-js
changes (main -> future). kontrl master -> master, vicus master -> master, poster-gen master -> master,
libs/@foundation main -> main, free-llm main -> main; JQueryFormStyler-Modern stays fix/crlf-drift-dev
for the bridge (panel rooms move off origin/release), jQuery.myData master.

A panel dispatch now puts the freshly cut, still idle tree onto that branch (canvas-side `reset --hard`,
so the files stay the canvas user's 10001 and not the panel host's root) before the rename and the brief.

Idempotent, exact anchors, exits non-zero on a miss, ast.parse / bash -n before install, temp +
os.replace, mode preserved, `.bak-<slug>` beside each file, post-install assertions.

Usage:  python3 rig/.a-room-is-cut-from-the-working-branch.py [--bridge P] [--panel P] [--skworktree P]
        (no arguments: the three repository copies)
"""
import ast
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

SLUG = "a-room-is-cut-from-the-working-branch"
MARK = SLUG

TOP = pathlib.Path(__file__).resolve().parent.parent / "devtools-stacks"
DEFAULTS = {"--bridge": TOP / "oh-telegram" / "bridge.py",
            "--panel": TOP / "host-scripts" / "review-server",
            "--skworktree": TOP / "app-host-scripts" / "sk-worktree"}

# ------------------------------------------------------------------------------------------ bridge.py
BRIDGE = [
    # 1. the rule itself, and a helper that names it
    (
        '''    return ("BASE=master; git -C %s rev-parse --verify --quiet master >/dev/null 2>&1 || BASE=main; "
            "git -C %s rev-parse --verify --quiet \\"$BASE\\" >/dev/null 2>&1 || "
            "BASE=$(git -C %s rev-parse --abbrev-ref HEAD 2>/dev/null); "
            % (root, root, root))
''',
        '''    # a-room-is-cut-from-the-working-branch: the order above named branches, not the one the owner
    # works on - pie-js is worked on `future` while `main` sat a week behind, and every pie-js room was
    # cut from and measured against `main`. Now: `.freellm/branch` in the project's main tree (the
    # per-project override), else the branch that main tree has checked out unless it is a room's own
    # (task/*, openhands/*, review/*), else the old master -> main -> checked-out order. The main tree
    # is found through the common git dir, so the answer is the same asked from a room's worktree.
    # No `%` anywhere in the rule: branch_load() formats the concatenation as a whole.
    return BASE_RULE_SH.replace("@R@", str(root))


BASE_RULE_SH = (
    'C=$(git -C @R@ rev-parse --path-format=absolute --git-common-dir 2>/dev/null); '
    'M=$(dirname "$C" 2>/dev/null); BASE=; '
    'if [ -n "$C" ] && [ -r "$M/.freellm/branch" ]; then '
    'BASE=$(head -n1 "$M/.freellm/branch" | tr -d \\' \\\\t\\\\r\\'); fi; '
    'if [ -n "$BASE" ] && ! git -C @R@ rev-parse --verify --quiet "refs/heads/$BASE" >/dev/null 2>&1; '
    'then BASE=; fi; '
    'if [ -z "$BASE" ] && [ -n "$C" ]; then '
    'BASE=$(git --git-dir="$C" symbolic-ref --quiet --short HEAD 2>/dev/null); '
    'case "$BASE" in task/*|openhands/*|review/*) BASE=;; esac; fi; '
    'if [ -z "$BASE" ]; then BASE=master; '
    'git -C @R@ rev-parse --verify --quiet refs/heads/master >/dev/null 2>&1 || BASE=main; '
    'git -C @R@ rev-parse --verify --quiet "refs/heads/$BASE" >/dev/null 2>&1 || '
    'BASE=$(git -C @R@ rev-parse --abbrev-ref HEAD 2>/dev/null); fi; '
)


def base_branch_name(project):
    """The branch `base_branch_cmd` picks for `project`, by name - for what a person reads. "" = unknown."""
    root = "%s/%s" % (CANVAS_PROJECT_ROOT, project)
    try:
        out = oh_post("/bash/execute_bash_command",
                      {"command": base_branch_cmd(root) + 'echo "BASE:$BASE"', "timeout": 60}) or {}
    except Exception:                                            # noqa: BLE001
        return ""
    for line in str(out.get("stdout") or "").splitlines():
        if line.startswith("BASE:"):
            return line.split(":", 1)[1].strip()
    return ""
''',
    ),
    # 2. the native tree is put onto that branch, not onto master-else-main
    (
        '''        # The default branch — as everywhere else in the bridge: master, otherwise main.
        'BASE=master; git rev-parse --verify --quiet master >/dev/null 2>&1 || BASE=main',
''',
        '''        # a-room-is-cut-from-the-working-branch: the project's working branch, by the one rule
        # base_branch_cmd holds (declared, else what the main tree stands on, else master/main).
        base_branch_cmd(canon),
''',
    ),
    # 3. git_finish_branch: the merge target is the working branch
    (
        '''            {"command": "git -C %s rev-parse master" % root, "timeout": 60}) or {}
''',
        '''            {"command": base_branch_cmd(root) + "git -C %s rev-parse \\"$BASE\\"" % root,
             "timeout": 60}) or {}
''',
    ),
    (
        '''            "cd %s" % root,
            "git %s checkout master 2>&1 | tail -2" % ident,
            'echo "ТУТ:$(git branch --show-current)"',
            "git %s merge --squash %s 2>&1 | tail -3" % (ident, branch),
''',
        '''            "cd %s" % root,
            # a-room-is-cut-from-the-working-branch: into the branch the room was cut from.
            base_branch_cmd(root),
            'echo "БАЗА:$BASE"',
            'git %s checkout "$BASE" 2>&1 | tail -2' % ident,
            'echo "ТУТ:$(git branch --show-current)"',
            "git %s merge --squash %s 2>&1 | tail -3" % (ident, branch),
''',
    ),
    (
        '''        marks = {"ТУТ": "", "КОНФЛІКТИ": ""}
''',
        '''        marks = {"ТУТ": "", "КОНФЛІКТИ": "", "БАЗА": ""}
''',
    ),
    (
        '''        if marks["ТУТ"] and marks["ТУТ"] != "master":
            results.append((project, "не перемкнулось на master",
                            "тека стоїть на %s" % marks["ТУТ"]))
''',
        '''        if marks["ТУТ"] and marks["ТУТ"] != (marks["БАЗА"] or "master"):
            results.append((project, "не перемкнулось на %s" % (marks["БАЗА"] or "master"),
                            "тека стоїть на %s" % marks["ТУТ"]))
''',
    ),
    (
        '''                       {"command": "git -C %s rev-parse master; git -C %s rev-parse --short HEAD" % (root, root), "timeout": 60}) or {}
''',
        '''                       {"command": base_branch_cmd(root) + "git -C %s rev-parse \\"$BASE\\"; git -C %s rev-parse --short HEAD" % (root, root), "timeout": 60}) or {}
''',
    ),
    # 4. detach_branch returns the tree to the working branch
    (
        '''                      {"command": "git -C %s checkout master 2>&1 | tail -1; git -C %s rev-parse --abbrev-ref HEAD" % (root, root), "timeout": 180}) or {}
''',
        '''                      {"command": base_branch_cmd(root) + "git -C %s checkout \\"$BASE\\" 2>&1 | tail -1; git -C %s rev-parse --abbrev-ref HEAD" % (root, root), "timeout": 180}) or {}
''',
    ),
    # 5. the conflict key and the conflict apply read the working branch's head, not master's
    (
        '''                  {"command": ('echo "ГІЛКА:$(git -C %s rev-parse --short %s 2>/dev/null)"; '
                               'echo "MASTER:$(git -C %s rev-parse --short master 2>/dev/null)"'
                               % (root, branch, root)),
''',
        '''                  {"command": base_branch_cmd(root) + ('echo "ГІЛКА:$(git -C %s rev-parse --short %s 2>/dev/null)"; '
                               'echo "MASTER:$(git -C %s rev-parse --short "$BASE" 2>/dev/null)"'
                               % (root, branch, root)),
''',
    ),
    (
        '''                    {"command": ('echo "ГІЛКА:$(git -C %s rev-parse --short %s 2>/dev/null)"; '
                                 'echo "MASTER:$(git -C %s rev-parse --short master 2>/dev/null)"; '
''',
        '''                    {"command": base_branch_cmd(root) + ('echo "ГІЛКА:$(git -C %s rev-parse --short %s 2>/dev/null)"; '
                                 'echo "MASTER:$(git -C %s rev-parse --short "$BASE" 2>/dev/null)"; '
''',
    ),
    (
        '''        "cd %s" % root,
        "git %s checkout master 2>&1 | tail -2" % ident,
        'echo "ТУТ:$(git branch --show-current)"',
        "echo %s | base64 -d > %s" % (b64, patch_path),
''',
        '''        "cd %s" % root,
        # a-room-is-cut-from-the-working-branch
        base_branch_cmd(root),
        'echo "БАЗА:$BASE"',
        'git %s checkout "$BASE" 2>&1 | tail -2' % ident,
        'echo "ТУТ:$(git branch --show-current)"',
        "echo %s | base64 -d > %s" % (b64, patch_path),
''',
    ),
    (
        '''    here, applied = "", False
    for line in text.splitlines():
        if line.startswith("ТУТ:"):
            here = line.split(":", 1)[1].strip()
''',
        '''    here, applied, based = "", False, ""
    for line in text.splitlines():
        if line.startswith("БАЗА:"):
            based = line.split(":", 1)[1].strip()
        if line.startswith("ТУТ:"):
            here = line.split(":", 1)[1].strip()
''',
    ),
    (
        '''    if here and here != "master":
        return False, "не перемкнулось на master (стоїть на %s)" % here, None
''',
        '''    if here and here != (based or "master"):
        return False, "не перемкнулось на %s (стоїть на %s)" % (based or "master", here), None
''',
    ),
    (
        '''        "base": "master",
''',
        '''        "base": base_branch_name(project) or "master",
''',
    ),
    # 6. the merge card names the branch it merges into
    (
        '''    parts.append("")
    parts.append("Злити в master і видалити гілку?")
''',
        '''    parts.append("")
    # a-room-is-cut-from-the-working-branch: the card names the branch it would merge into.
    into = "/".join(sorted(set(n for n in (base_branch_name(p) for p in (projects or [])) if n))) or "master"
    parts.append("Злити в %s і видалити гілку?" % into)
''',
    ),
    (
        '''        [{"text": "злити в master", "callback_data": "mrg:" + cid[:8]},
''',
        '''        [{"text": "злити в %s" % into, "callback_data": "mrg:" + cid[:8]},
''',
    ),
]
BRIDGE_ASSERT = ["BASE_RULE_SH.replace(\"@R@\"", "def base_branch_name(project):",
                 "        base_branch_cmd(canon),\n", 'git %s checkout "$BASE" 2>&1 | tail -2',
                 'parts.append("Злити в %s і видалити гілку?" % into)']
BRIDGE_ABSENT = ["BASE=master; git rev-parse --verify --quiet master >/dev/null 2>&1 || BASE=main'",
                 '"git %s checkout master 2>&1 | tail -2" % ident', "rev-parse --short master 2>/dev/null"]

# -------------------------------------------------------------------------------------- review-server
PANEL = [
    (
        '''    if project in BASE_CACHE:
        return BASE_CACHE[project]
    if not os.path.isdir(os.path.join(PROJECTS_ROOT, project, ".git")):
        BASE_CACHE[project] = ""
        return ""
    found = ""
    head = git(project, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD").strip()
    if head:
        found = head.split("/")[-1]
    if not found:
        for name in ("main", "master", "future"):
            if git(project, "rev-parse", "--verify", "--quiet", name).strip():
                found = name
                break
    BASE_CACHE[project] = found
    return found
''',
        '''    # a-room-is-cut-from-the-working-branch: the same rule as bridge.py's base_branch_cmd - the
    # first line of `.freellm/branch` in the project's tree when it names a local branch, else the
    # branch that tree has checked out unless it is a room's own, else master, else main. It used to
    # prefer origin/HEAD (a 2019 `release` for two components) and `main` over the `future` pie-js is
    # worked on. Cached for CACHE_TTL_SLOW rather than for the life of the process: the checked-out
    # branch is an answer that can change.
    root = os.path.join(PROJECTS_ROOT, project)
    if not os.path.isdir(os.path.join(root, ".git")):
        return ""

    def produce():
        declared = ""
        try:
            with open(os.path.join(root, ".freellm", "branch"), encoding="utf-8") as handle:
                declared = "".join((handle.readline() or "").split())
        except OSError:
            declared = ""
        if declared and git_ok(project, "rev-parse", "--verify", "--quiet", "refs/heads/" + declared):
            return declared
        head = git(project, "symbolic-ref", "--quiet", "--short", "HEAD").strip()
        if head and not head.startswith(ROOM_BRANCH_PREFIXES):
            return head
        for name in ("master", "main"):
            if git_ok(project, "rev-parse", "--verify", "--quiet", "refs/heads/" + name):
                return name
        return git(project, "rev-parse", "--abbrev-ref", "HEAD").strip()
    return cached(("base", project), CACHE_TTL_SLOW, produce)


# A room's own branch is never a project's working branch, even when a checkout happens to stand on it.
ROOM_BRANCH_PREFIXES = ("task/", "openhands/", "review/")


def repoint_to_working_branch(project, workdir, cid):
    """Put a freshly cut, still idle room tree onto the project's working branch. Returns a note.

    a-room-is-cut-from-the-working-branch: the canvas cuts the tree itself, from origin/HEAD, else
    `main`, else `master` (its vendored `_get_worktree_start_point`) - measured 2026-09-23, every pie-js
    panel room started on `main` 7b84692 while the owner works on `future`. Run through the canvas's own
    shell rather than from this host: a `reset --hard` from here would leave the changed files owned by
    this host's root, and the room (uid 10001) could not write them. Only on a tree with nothing
    tracked changed, which a tree nobody has worked in yet is.
    """
    base = base_branch(project)
    if not base or not re.match(r"^[A-Za-z0-9._/-]+$", base):
        return "no working branch found (%r) - left where the canvas cut it" % base
    if not re.match(r"^/workspace/[A-Za-z0-9._/@-]+$", workdir or ""):
        return "unexpected working directory %r - left where the canvas cut it" % workdir
    script = ("cd %s || exit 1; "
              'if [ -n "$(git status --porcelain --untracked-files=no | head -1)" ]; then echo "DIRTY:yes"; '
              "else git reset -q --hard refs/heads/%s 2>&1 | tail -1; fi; "
              'echo "HEAD:$(git rev-parse HEAD)"' % (workdir, base))
    try:
        out = post_json(CANVAS + "/api/bash/execute_bash_command",
                        {"command": script, "timeout": 180}, timeout=200) or {}
    except Exception as error:                                     # noqa: BLE001
        return "canvas shell refused: %s" % str(error)[:120]
    text = str(out.get("stdout") or "") + str(out.get("stderr") or "")
    if "DIRTY:yes" in text:
        return "tree already has changes - left where the canvas cut it"
    head = ""
    for line in text.splitlines():
        if line.startswith("HEAD:"):
            head = line.split(":", 1)[1].strip()
    want = git(project, "rev-parse", "refs/heads/" + base).strip()
    if head and want and head == want:
        return "on %s (%s)" % (base, head[:8])
    return "NOT on %s: tree at %s, %s at %s: %s" % (base, head[:8] or "?", base, want[:8] or "?",
                                                     " ".join(text.split())[:120])
''',
    ),
    (
        '''                except Exception as error:                          # noqa: BLE001
                    note_action("room branch NOT renamed", cid[:8], str(error)[:160])
        else:
            note_action("room worktree looks empty", cid[:8],
''',
        '''                except Exception as error:                          # noqa: BLE001
                    note_action("room branch NOT renamed", cid[:8], str(error)[:160])
            # a-room-is-cut-from-the-working-branch: before the brief, while nothing has run here.
            note_action("room base", cid[:8], repoint_to_working_branch(project, workdir, cid))
        else:
            note_action("room worktree looks empty", cid[:8],
''',
    ),
]
PANEL_ASSERT = ["def repoint_to_working_branch(project, workdir, cid):",
                'note_action("room base", cid[:8], repoint_to_working_branch(project, workdir, cid))',
                'return cached(("base", project), CACHE_TTL_SLOW, produce)']
PANEL_ABSENT = ['for name in ("main", "master", "future"):']

# -------------------------------------------------------------------------------------- sk-worktree
SKW = [(
    '''    base=master
    git -C "$CANON/$app" rev-parse --verify --quiet master >/dev/null 2>&1 || base=main
''',
    '''    # a-room-is-cut-from-the-working-branch: the project's working branch, by the rule bridge.py's
    # base_branch_cmd and review-server's base_branch hold - `.freellm/branch` when it names a local
    # branch, else what the canonical tree stands on unless it is a room's own, else master, else main.
    base=""
    if [ -r "$CANON/$app/.freellm/branch" ]; then
      base=$(head -n1 "$CANON/$app/.freellm/branch" | tr -d ' \\t\\r')
    fi
    if [ -n "$base" ] && ! git -C "$CANON/$app" rev-parse --verify --quiet "refs/heads/$base" >/dev/null 2>&1; then
      base=""
    fi
    if [ -z "$base" ]; then
      base=$(git -C "$CANON/$app" symbolic-ref --quiet --short HEAD 2>/dev/null || true)
      case "$base" in task/*|openhands/*|review/*) base="" ;; esac
    fi
    if [ -z "$base" ]; then
      base=master
      git -C "$CANON/$app" rev-parse --verify --quiet master >/dev/null 2>&1 || base=main
    fi
''',
)]
SKW_ASSERT = ['base=$(head -n1 "$CANON/$app/.freellm/branch"', 'case "$base" in task/*|openhands/*|review/*)']
SKW_ABSENT = []


def check_syntax(text, path, kind):
    if kind == "python":
        ast.parse(text, filename=str(path))
        return
    fd, tmp = tempfile.mkstemp(suffix=".sh")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    try:
        done = subprocess.run(["bash", "-n", tmp], capture_output=True, text=True)
    finally:
        os.unlink(tmp)
    if done.returncode != 0:
        print("%s: bash -n failed: %s" % (path, done.stderr.strip()[:300]))
        sys.exit(4)


def patch(path, pairs, kind, must, absent):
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
    for needle in absent:
        if needle in text:
            print("post-install check failed: %s still has %r" % (path.name, needle))
            sys.exit(3)


def main(argv):
    chosen = {}
    it = iter(argv)
    for flag in it:
        if flag not in DEFAULTS:
            sys.exit("unknown argument %s (want --bridge / --panel / --skworktree PATH)" % flag)
        chosen[flag] = pathlib.Path(next(it))
    if not argv:
        chosen = dict(DEFAULTS)
    if "--bridge" in chosen:
        patch(chosen["--bridge"], BRIDGE, "python", BRIDGE_ASSERT, BRIDGE_ABSENT)
    if "--panel" in chosen:
        patch(chosen["--panel"], PANEL, "python", PANEL_ASSERT, PANEL_ABSENT)
    if "--skworktree" in chosen:
        patch(chosen["--skworktree"], SKW, "shell", SKW_ASSERT, SKW_ABSENT)
    print("ok")


main(sys.argv[1:])
