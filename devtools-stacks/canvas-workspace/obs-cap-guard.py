#!/usr/bin/env python3
"""Ask a verbose terminal command to pipe through `obs-cap.py`, before it ever runs.

Companion to `obs-cap.py`. That script can only shrink an observation the room already sends through
it — this guard is what makes the room send verbose output through it in the first place, the same way
`big-read-guard.py` makes a `view` ask for a range instead of relying on an in-prompt instruction that
research measured ignored in 3 of 3 rooms that hit the failure it caused
(`docs/research/2026-09-27-small-models-in-rooms.md`).

On for every room (2026-10-06: as a pilot it served 20 of 6,422 terminal commands). The owner's setting
`rooms.trim_terminal_output` (settings registry, /rig/settings.json) turns it off; unset means on. The old
per-conversation `pilot-<id>.json` marker no longer gates anything.

Narrow on purpose, same discipline as the other guards here:
  * only commands that RUN a verbose-output verb (test runners, `composer`, `sk-run`) - the verb must be the
    command of a pipeline segment (after `npx`, `cd x &&`, `timeout`, ...). A file or package that merely
    carries the name (`cat vitest.config.ts`, `ls phpunit.xml`, `npm list vitest`) is never touched, nor are
    everyday commands (`ls`, `git status`, `cat`). `npm install`/`ci` belong to deny-npm-install.
  * never refused if the command already pipes through something that bounds its own output
    (`obs-cap`, `tail`, `head`, `grep`, or a `>`/`>>` redirect) — the room already did the right thing.
  * a relief valve per conversation, same shape as `dedupe-reads.py`: refusing forever is worse than
    the problem this solves.
"""
import json
import os
import re
import shlex
import sys
if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import filestore as fs  # noqa: E402 - the one way a file of the rig is written, shipped beside the hooks

STATE_DIR = "/home/openhands/.openhands/hooks-state"
# The settings registry's store (rigcore.common.settings), bind-mounted read-only as /rig. A copy of the reader's
# few lines rather than an import: this hook runs in the canvas container, which has no rigcore.
SETTINGS_FILE = "/rig/settings.json"
SETTING_KEY = "rooms.trim_terminal_output"
MAX_REFUSALS = 20
RELIEF_EVERY = 4

# A runner counts only as the COMMAND of a pipeline segment (after wrappers, `npx`, a bin directory), never as a
# word in an argument: `cat vitest.config.ts`, `ls phpunit.xml`, `npm list vitest`, `which sk-run` run no runner.
# `npm install`/`ci` are left to deny-npm-install (it sits earlier in hooks-dispatch.ORDER and owns that verb).
RUNNER_BINS = {"vitest", "jest", "phpunit", "paratest", "pest", "pytest", "py.test", "mocha", "sk-run"}
PKG_MANAGERS = {"npm", "yarn", "pnpm"}
TEST_SCRIPT_RE = re.compile(r"^test(:[\w.:-]+)?$")
WRAPPERS = {"time", "nice", "ionice", "env", "sudo", "nohup", "command", "xvfb-run", "stdbuf", "exec"}
RUNNER_PREFIXES = (("pnpm", "exec"), ("pnpm", "dlx"), ("npx",), ("bunx",), ("yarn", "dlx"))
SEPARATORS = {"&&", "||", ";", "|", "&", "|&", "(", ")", "{", "}"}
ALREADY_BOUNDED_RE = re.compile(r"\bobs-cap\b|\btail\b|\bhead\b|\bgrep\b|[>][>]?\s*\S", re.IGNORECASE)


def segments(text):
    """Token lists, one per simple command of a shell text; a line shlex cannot tokenise is skipped."""
    out = []
    for line in text.splitlines():
        try:
            lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
            lexer.whitespace_split = True
            tokens = list(lexer)
        except ValueError:
            continue
        current = []
        for token in tokens + [";"]:
            if token in SEPARATORS:
                if current:
                    out.append(current)
                current = []
            else:
                current.append(token)
    return out


def runner_of(tokens):
    """The verbose verb a simple command runs AS its command, or "" - never a runner named in an argument."""
    i = 0
    while i < len(tokens):                                   # env assignments and wrappers (`timeout 60`, `sudo`)
        token = tokens[i]
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", token) or token in WRAPPERS:
            i += 1
        elif token == "timeout":
            i += 2
        else:
            break
    tokens = tokens[i:]
    for prefix in RUNNER_PREFIXES:
        if tuple(tokens[:len(prefix)]) == prefix:
            tokens = [t for t in tokens[len(prefix):] if t not in ("-y", "--yes", "--no-install", "--")]
            break
    if not tokens:
        return ""
    head = os.path.basename(tokens[0])
    rest = tokens[1:]
    if head in RUNNER_BINS:
        return head
    if head in PKG_MANAGERS:
        script = rest[1] if rest[:1] == ["run"] and len(rest) > 1 else (rest[0] if rest else "")
        return "%s test" % head if TEST_SCRIPT_RE.match(script) else ""
    if head in ("go", "cargo"):
        return "%s test" % head if rest[:1] == ["test"] else ""
    if head == "composer":
        return "composer %s" % rest[0] if rest[:1] and rest[0] in ("install", "update", "test") else ""
    if re.match(r"^python3?(\.\d+)?$", head):
        return "pytest" if rest[:2] == ["-m", "pytest"] else ""
    if head == "php":
        script = os.path.basename(rest[0]) if rest else ""
        return script if script in ("phpunit", "pest", "paratest") else ""
    return ""


def runs_verbose(command):
    return any(runner_of(tokens) for tokens in segments(command))


def load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh) or {}
    except (OSError, ValueError):
        return {}


def save(path, data):
    try:
        fs.write_json(path, data)
    except OSError:
        pass


def trim_enabled():
    """True unless the owner switched `rooms.trim_terminal_output` off. Read fresh on every call."""
    value = load(SETTINGS_FILE).get(SETTING_KEY)
    return value is not False


def main():
    try:
        event = json.load(sys.stdin)
    except Exception:                                        # noqa: BLE001
        return 0

    # rig-canvas-2026-09-29-a-room-resends-sixteen-million-tokens-per-fix-round: checked live whether
    # the exact-match here (`!= "terminal"`) was the reason this guard fired for 0% of rooms - it was
    # not: `tool_name` really is the literal string "terminal" on every bash/terminal PreToolUse event
    # measured (aa43442d, 5ea30d19, 479478ed's own historical events, plus the live room this task
    # canaried, 5ef39913 - 100% "terminal", 0 of any other value across every verbose-command hook call
    # in all four). The 0% figure's entire cause was Phase 4's own finding: `pilot_enabled()` below
    # returning False for every room, because no room had ever been opted in - not a matching bug.
    # Widened to a word-list anyway, matching every sibling guard in this directory
    # (deny-npm-install.py, deny-canonical-tree-writes.py, deny-shared-checkout-writes.py,
    # deny-git-writes.py already do this) - harmless (a superset of the exact match) and consistent,
    # not a fix for anything this pass could show was actually broken.
    tool = (event.get("tool_name") or "").lower()
    if not any(word in tool for word in ("terminal", "bash", "shell", "exec", "cmd", "run")):
        return 0

    conv = str(event.get("session_id") or event.get("conversation_id")
               or event.get("conversation") or "session").replace("/", "_")[:64]
    if not trim_enabled():
        return 0

    args = event.get("tool_input") or {}
    command = str(args.get("command") or "") if isinstance(args, dict) else ""
    if not command or not runs_verbose(command) or ALREADY_BOUNDED_RE.search(command):
        return 0

    store = os.path.join(STATE_DIR, "obs-cap-guard-%s.json" % conv)
    state = load(store)
    refusals = int(state.get("refusals") or 0)
    if refusals >= MAX_REFUSALS:
        return 0
    if refusals and refusals % RELIEF_EVERY == 0:
        state["refusals"] = refusals + 1
        save(store, state)
        return 0

    state["refusals"] = refusals + 1
    save(store, state)

    # The command is passed through as obs-cap.py's own second argument (shell-quoted, so the model can
    # copy this line verbatim) so the capped observation can show what ran, not just its output - see
    # obs-cap.py's own `main()`.
    print(json.dumps({
        "decision": "deny",
        "reason": (
            "This command's own output is usually large and the request budget for this lane is "
            "small — pipe it through the trim filter instead of running it bare: "
            "`{ %s; } 2>&1 | python3 /home/openhands/.openhands/hooks/obs-cap.py test %s; "
            "echo \"exit code: ${PIPESTATUS[0]}\"`. "
            "It keeps the head, the tail, the summary line, the exit code and every failure line (with "
            "context, so the failing test names and the first error stay), and saves the untouched full "
            "output to .freellm/obs/ in this room's own tree and names the path, so nothing is "
            "actually lost." % (command, shlex.quote(command))
        ),
    }, ensure_ascii=False))
    return 2


if __name__ == "__main__":
    sys.exit(main())
