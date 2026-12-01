#!/usr/bin/env python3
"""Run all pre-tool guards in one process instead of four.

Measured on one conversation: 137 tool calls, four hooks each, 548 Python interpreters started to answer «no» twice.
The work each guard does is trivial — a hash, a line count, a path check — and the interpreter start dominates it.

The guards are not rewritten. Each is loaded as a module and its `main()` is called with stdin and stdout redirected,
so every one of them still works standalone (and their own tests still pass). Order is the order they were registered
in: a refusal from an earlier guard wins and the rest are not consulted, which is also what the chain of separate
hooks did.

Fail-open per guard, on purpose. A guard that raises must not take the agent's hands away: the exception is reported
on stderr, where it lands in the hook execution event, and the call proceeds to the next guard.

One exception: the git-writes guard. A command that names git and reaches the end of this chain without that guard
having judged it (it failed to load, raised, or the time budget ran out first - the canvas treats its own 15 s hook
timeout as "allowed") is refused, not passed: a reviewer room's `git checkout <branch> 2>&1` in a project's main tree
switched the files and index of the tree that way (rig-canvas-2026-10-10-a-reviewer-checkout-half-switches-the-main-tree).

The same for the main-tree guard (`deny-main-tree-writes`): when it did not judge a call that plainly writes into a
project's main tree from a room with a worktree of its own, the call is refused. "Plainly" is decided here, without that
guard's help (it may be the thing that failed): a file edit whose path lies in a main tree, or a shell command that names
a main-tree path next to a write marker. A read, or a command naming no main-tree path, passes as before.
"""
import importlib.util
import io
import json
import os
import re
import signal
import sys
import traceback

HOOK_DIR = "/home/openhands/.openhands/hooks"
ORDER = ("deny-project-root-ops", "deny-projects-root-writes", "deny-shared-checkout-writes", "deny-canonical-tree-writes", "deny-main-tree-writes", "deny-git-writes", "deny-db-reset",
         "deny-npm-install", "deny-test-runner", "deny-generated-reads", "dedupe-reads", "big-read-guard", "obs-cap-guard", "skill-on-tool",
         "record-dirt")                        # not a guard: last, so a refused call is not recorded as a write

GIT_GUARD = "deny-git-writes"
MAIN_GUARD = "deny-main-tree-writes"
if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import canvasroots  # noqa: E402 - the one list of the tree's spellings, beside the hooks
ROOTS = canvasroots.shared_roots()
BUDGET_S = 12                                  # under the canvas's 15 s hook timeout, which fails open
_MODULES = {}
BROKEN = set()                                 # guards that could not run for this event
JUDGED = set()                                 # guards that ran to the end for this event


class _OutOfTime(BaseException):
    """The time budget ran out. A BaseException so no guard's own `except Exception` swallows it."""


def _out_of_time(_signum, _frame):
    raise _OutOfTime()


def mentions_git(payload):
    """Whether the event's text names git at all (a shell command, a code string, a heredoc)."""
    return bool(re.search(r"\bgit\b|[\"']git[\"']", payload, re.IGNORECASE))


WRITE_MARK = re.compile(r">|\btee\b|\b(cp|mv|rm|rmdir|touch|mkdir|ln|install|rsync|patch|truncate|dd|chmod|chown)\b|sed\s+-\w*i|"
                        r"-C\b|--prefix|-v\b|--volume|--mount|file_put_contents|writeFile|\bopen\(|shutil|git\s+(add|commit)")
EDIT_VERBS = {"create", "write", "insert", "str_replace", "str_replace_editor", "edit", "append", "overwrite", "apply_patch"}


def plainly_writes_main_tree(payload):
    """Whether this event is a room-with-a-worktree writing, unmistakably, into a main tree. Judged without the guard."""
    try:
        event = json.loads(payload)
        working_dir = str(event.get("working_dir") or "")
        args = event.get("tool_input") or {}
    except (ValueError, AttributeError):
        return False
    if "/.worktrees/" not in working_dir or not isinstance(args, dict):
        return False

    def in_main_tree(text):
        for root in ROOTS:
            for hit in re.finditer(re.escape(root) + r"/[^\s\"'`;&|)]+", text):
                path = hit.group(0)
                if "/.worktrees/" not in path and "/docs/TASKS" not in path:
                    return True
                # a project whose `.gitignore` holds `/docs/TASKS/` keeps its task files in the task store (C4 rule 3): its canonical
                # copy is read-only for every room, so a room writing it is writing the main tree like any other path.
                if "/.worktrees/" not in path and canvasroots.tasks_copy_closed(path):
                    return True
        return False

    verb = str(args.get("command") or args.get("action") or "").lower()
    if verb in EDIT_VERBS:
        return any(in_main_tree(str(args.get(k) or "")) for k in ("path", "file_path", "filename", "target", "dest"))
    text = "\n".join(str(args.get(k) or "") for k in ("command", "cmd", "input", "text"))
    return bool(WRITE_MARK.search(text)) and in_main_tree(text)


def refuse_main_tree_unjudged():
    sys.stdout.write(json.dumps({"decision": "deny", "reason": (
        "write refused by hook: this call writes into a project's main tree, not into your own worktree, and the guard "
        "that judges such calls did not finish, so it is not run. Write the same path under your own worktree (your "
        "working directory) instead; reading the main tree is fine.")}, ensure_ascii=False))
    return 2


def refuse_unjudged():
    sys.stdout.write(json.dumps({"decision": "deny", "reason": (
        "git write refused by hook: this command names git and the guard that judges git commands did not "
        "finish, so it is not run. The rig commits your files when the room ends. To read a branch use "
        "`git diff A...B` and `git show B:<path>`; they change nothing. Keep working.")}, ensure_ascii=False))
    return 2


def load(name):
    """Import a hook by path — their filenames have dashes, so the name cannot be imported normally."""
    if name in _MODULES:
        return _MODULES[name]
    path = "%s/%s.py" % (HOOK_DIR, name)
    spec = importlib.util.spec_from_file_location("hook_" + name.replace("-", "_"), path)
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    _MODULES[name] = module
    return module


def run(name, payload):
    """(exit code, stdout) from one guard, or (0, "") when it cannot run."""
    try:
        module = load(name)
    except Exception:                                        # noqa: BLE001 - зниклий або зламаний файл сторожа
        print("dispatch: %s не завантажився" % name, file=sys.stderr)
        BROKEN.add(name)
        return 0, ""
    if module is None or not hasattr(module, "main"):
        print("dispatch: %s не завантажився" % name, file=sys.stderr)
        BROKEN.add(name)
        return 0, ""
    saved_in, saved_out = sys.stdin, sys.stdout
    sys.stdin = io.StringIO(payload)
    captured = io.StringIO()
    sys.stdout = captured
    try:
        code = module.main()
    except SystemExit as e:                                   # a guard may exit instead of returning
        code = int(getattr(e, "code", 0) or 0)
    except Exception:                                        # noqa: BLE001 - a broken guard must not block work
        sys.stdin, sys.stdout = saved_in, saved_out
        print("dispatch: %s впав\n%s" % (name, traceback.format_exc()[-400:]), file=sys.stderr)
        BROKEN.add(name)
        return 0, ""
    finally:
        sys.stdin, sys.stdout = saved_in, saved_out
    JUDGED.add(name)
    return int(code or 0), captured.getvalue()


def main():
    payload = sys.stdin.read()
    try:
        json.loads(payload)
    except ValueError:
        return 0                                             # not our event shape; let it through

    try:
        signal.signal(signal.SIGALRM, _out_of_time)
        signal.alarm(BUDGET_S)
    except (AttributeError, ValueError):
        pass
    try:
        for name in ORDER:
            code, out = run(name, payload)
            if code == 2:
                sys.stdout.write(out)
                return 2
            if name == GIT_GUARD and name in BROKEN and mentions_git(payload):
                return refuse_unjudged()
            if name == MAIN_GUARD and name in BROKEN and plainly_writes_main_tree(payload):
                return refuse_main_tree_unjudged()
            # Anything a non-blocking guard printed is dropped: the SDK ignores `additionalContext` on PreToolUse
            # (verified on 1.40.1 and 1.41.0), and forwarding it would only confuse the log.
    except _OutOfTime:
        if GIT_GUARD not in JUDGED and mentions_git(payload):
            return refuse_unjudged()
        if MAIN_GUARD not in JUDGED and plainly_writes_main_tree(payload):
            return refuse_main_tree_unjudged()
    finally:
        try:
            signal.alarm(0)                                  # a caller that runs main() in-process must not inherit the alarm
        except (AttributeError, ValueError):
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
