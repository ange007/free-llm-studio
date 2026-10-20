"""`rigcore.common.confine` - the rule for answering a room's confirmation without the owner.

The SDK's `ConfirmRisky` policy knows a risk and nothing else, and the risk that stops a room is not the one the
panel shows: the pattern analyzer rates every `rm -rf` HIGH whatever the model wrote in `security_risk` (measured
2026-10-05, room 70993e8b waited 6 h on a LOW-looking `rm -rf` inside its own worktree). So the SDK cannot say
"fine, it only touches this room's own tree"; this module does. `decide()` is pure: the setting, the risk the action
carries, the action, the directory the room works in. Anything it cannot read as confined is not confined.

A room's own tree is `<root>/.worktrees/<room>` - the same shape `canvas-workspace/deny-shared-checkout-writes.py`
keys on. Standard library only.
"""
import os
import re
import shlex

ORDER = {"none": 0, "low": 1, "medium": 2}      # the highest risk a setting value answers on its own
# HIGH is not here: always the owner's. An unrated action (UNKNOWN or no label) ranks as MEDIUM: models that never
# fill `security_risk` (nemotron, measured 2026-10-05: room f255c7df asked the owner for every in-tree `rm -rf
# node_modules`, one after another) would otherwise stop on each step. It is still answered only when the strict
# path rule below holds - plain path verbs, every path inside the room's own tree.
RISK = {"LOW": 1, "MEDIUM": 2, "UNKNOWN": 2, "": 2, "NONE": 2}
_TREE = re.compile(r"^(?P<tree>.*?/\.worktrees/[^/]+)(?:/|$)")
# Verbs whose every non-option word is a path. Anything else in a command line leaves the decision to the owner.
VERBS = frozenset({"rm", "rmdir", "mkdir", "mv", "cp", "touch", "chmod", "ln", "ls", "cat", "cd"})
# Package managers chained after a confined path command (`rm -rf node_modules && npm install`, room f255c7df, 2026-10-05):
# the room runs them without asking anyway, so they do not move the decision to the owner - unless an option sends the
# install outside the tree. Their words are not paths, so they are not judged as paths.
BUILDERS = frozenset({"npm", "npx", "pnpm", "yarn", "composer"})
# Handing a step to a sub-agent, or updating the task list, touches nothing itself: every action the sub-agent then takes
# passes the room's own pre_tool_use guard and this rule again (the sub-agent definitions carry the room's hooks).
# Room a3e0ad89 waited on the owner for a bare `task` call (2026-10-06).
DELEGATE_TOOLS = frozenset({"task", "task_tracker"})
_OUTSIDE = re.compile(r"^(-g|--global|--prefix|--location|--cwd|--dir|--working-dir|-C)(=|$)")


def tree_of(working_dir):
    """The room's own worktree root for a working directory inside it, else ''."""
    found = _TREE.match(os.path.normpath(str(working_dir or "")))
    return found.group("tree") if found else ""


def _inside(path, cwd, tree):
    if path.startswith("-"):
        return False if ("/" in path and path.startswith("--")) else None      # `--dir=/x` hides a path: refuse
    raw = path if os.path.isabs(path) else os.path.join(cwd, path)
    real, base = os.path.realpath(os.path.normpath(raw)), os.path.realpath(tree)
    return real == base or real.startswith(base + os.sep)


def _command_confined(text, cwd, tree):
    """(confined, reason) for a shell line whose every command is a plain path verb on paths inside the tree."""
    if re.search(r"[$`<>(){}~\\]|\bsudo\b|\beval\b", text):
        return False, "shell indirection or a redirect"
    seen = 0
    for piece in re.split(r"&&|\|\||[;&|\n]", text):
        try:
            words = shlex.split(piece)
        except ValueError:
            return False, "unparseable"
        if not words:
            continue
        verb = os.path.basename(words[0])
        if verb in BUILDERS:
            if any(_OUTSIDE.match(word) for word in words[1:]):
                return False, "%s is pointed outside the room's own tree" % verb
            # a local path argument (`npm install ../../other`) is still a path; `@scope/name` is not
            for word in words[1:]:
                if word.startswith(("/", "./", "../")) and not _inside(word, cwd, tree):
                    return False, "%s is outside the room's own tree" % word
            continue
        if verb not in VERBS:
            return False, "%s is not a plain path command" % verb
        for word in words[1:]:
            inside = _inside(word, cwd, tree)
            if inside is False:
                return False, "%s is outside the room's own tree" % word
            if inside:
                seen += 1
        if verb == "cd" and len(words) > 1:
            cwd = words[1] if os.path.isabs(words[1]) else os.path.join(cwd, words[1])
    return (seen > 0), ("" if seen else "no path to judge")


def decide(level, risk, action, tool, working_dir):
    """(True, why) when the owner need not answer; (False, why) when they must. `why` is for the room card."""
    if ORDER.get(str(level)) is None or not ORDER[level]:
        return False, "auto-confirm is off"
    if RISK.get(str(risk).upper(), 99) > ORDER[level]:
        return False, "risk %s is above %s" % (risk or "unknown", level)
    tree = tree_of(working_dir)
    if not tree:
        return False, "the room has no worktree of its own"
    action = action if isinstance(action, dict) else {}
    if str(tool).lower() in DELEGATE_TOOLS:
        return True, "risk %s, a sub-agent with the room's own guard" % (risk or "unknown")
    if "editor" in str(tool).lower():
        path = str(action.get("path") or "")
        ok, why = bool(path) and _inside(path, working_dir, tree), "path %s is outside the room's own tree" % path
    elif any(word in str(tool).lower() for word in ("terminal", "bash", "shell")):
        ok, why = _command_confined(str(action.get("command") or ""), working_dir, tree)
    else:
        return False, "%s is not a tool this rule reads" % (tool or "an unknown tool")
    return (True, "risk %s, only inside %s" % (risk, tree)) if ok else (False, why)
