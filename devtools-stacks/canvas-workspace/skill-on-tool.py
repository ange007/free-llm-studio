#!/usr/bin/env python3
"""Recall a skill when the agent reaches for the matching tool, instead of when a word appears in a message.

Keyword triggers fire on vocabulary, and vocabulary is a poor proxy for what the agent is about to do: one task
description tonight recalled nine skills — 31 888 characters — because it contained `build`, `title`, `api`, `план`
and `код`. Meanwhile the skill about running tests did not fire when tests were actually run, because that message
said nothing about tests.

A `PreToolUse` hook sees the real thing: the tool name and its arguments. This one returns `additionalContext`, which
the SDK injects into the conversation — so the guidance arrives exactly once, at the moment it applies, and costs
nothing on the requests where that tool is never called.

Rules for staying honest about the cost this adds:

  * once per skill per conversation, tracked on disk beside the other hook state
  * a hard ceiling per conversation, because a guard that talks constantly is noise
  * bodies over the size limit are replaced by their description and a pointer to `invoke_skill`
  * nothing is ever blocked here: the tool call proceeds either way

The SDK's own trigger types are keyword, task and path. There is no tool trigger — so this hook is where that idea
lives.
"""
import importlib.util
import json
import os
import re
import sys

STATE_DIR = "/home/openhands/.openhands/hooks-state"
SKILL_DIRS = ["/home/openhands/.openhands/skills",
              "/workspace/kontrl/.agents/skills",
              "/workspace/vicus/.agents/skills"]
MAX_BODY = 4000
MAX_INJECTIONS = 6

# (tool pattern, argument pattern or None, skill name). First match wins.
RULES = [
    (r"run_tests|run_phpunit|run_e2e|vitest", None, "serverkit-testing"),
    (r"run_npm_script", r"build", "frontend-build"),
    (r"run_seeder|run_migrate|migration_status", None, "serverkit-testing"),
    (r"call_tool$", r"run_seeder|run_migrate|migration_status|migrate_test", "serverkit-testing"),    # the same tools reached through serverkit-mcp's call_tool proxy
    (r"switch_model|switch_llm", None, "model-tiering"),
    (r"^terminal$", r"(?<![a-z])git\s", "safe-code-changes"),
    (r"browser_", None, "frontend-build"),
]


SAFE_CODE_SKILL = "safe-code-changes"
# What a command that only reads may begin with. `git` is judged by its subcommand, `sed` by `-n`, `find` by the absence of an action.
READ_COMMANDS = {"cd", "ls", "cat", "head", "tail", "pwd", "wc", "grep", "rg", "echo", "stat", "file", "tree", "du", "which", "true"}
GIT_READ = {"status", "log", "diff", "show", "rev-parse", "ls-files", "ls-tree", "blame", "describe", "shortlog", "cat-file"}
GIT_BRANCH_READ = {"--show-current", "-a", "-r", "-v", "-vv", "--list", "--contains", "--merged", "--no-merged"}
HARMLESS_REDIRECT = re.compile(r"\d?>\s*&\d|\d?>\s*/dev/null")


def read_only_command(command):
    """Whether a shell command only reads: every part of it (split on `&&`, `||`, `;`, `|`) is a plain read command, and
    nothing is redirected into a file. A reviewer's `git branch --show-current` and a heir's `git status`, `ls`, `cat` are
    this; the safe-code-changes rules are for a call that is about to change code, so they are not handed back to a
    call that cannot (2026-10-11: the first call of two heirs and a reviewer was refused with them)."""
    text = HARMLESS_REDIRECT.sub("", str(command or "")).strip()
    if not text or re.search(r">|\btee\b|`|\$\(", text):
        return False
    for part in re.split(r"&&|\|\||;|\||\n", text):
        words = part.split()
        while words and re.fullmatch(r"[A-Za-z_]\w*=\S*", words[0]):
            words = words[1:]                                   # a leading VAR=value
        if not words:
            continue
        head, rest = words[0], words[1:]
        if head == "git":
            while len(rest) >= 2 and rest[0] in ("-C", "-c"):
                rest = rest[2:]
            sub = rest[0] if rest else ""
            if sub == "branch":
                if any(w not in GIT_BRANCH_READ for w in rest[1:]):       # `git branch NAME` makes a branch
                    return False
            elif sub == "worktree":
                if rest[1:2] != ["list"]:
                    return False
            elif sub not in GIT_READ:
                return False
        elif head == "sed":
            if "-n" not in rest or any(w.startswith("-") and "i" in w.lstrip("-") for w in rest):
                return False
        elif head == "find":
            if any(w in ("-delete", "-exec", "-execdir", "-ok", "-fprint", "-fprintf") for w in rest):
                return False
        elif head not in READ_COMMANDS:
            return False
    return True


def exempt_from_safe_code_changes(event, args):
    """Why this call does not get the safe-code-changes rules ("" when it does): a reviewer room stands in a tree of its own
    (`.worktrees/rev-<id>`) and changes nothing, and a command that only reads has no code change to be careful about."""
    if "/.worktrees/rev-" in str(event.get("working_dir") or ""):
        return "reviewer room"
    if isinstance(args, dict) and read_only_command(args.get("command")):
        return "read-only command"
    return ""


def filestore():
    """The rig's shared store helper (`filestore.py`, installed next to this file), or None. Loaded by path: the
    dispatcher does not touch sys.path."""
    try:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "filestore.py")
        spec = importlib.util.spec_from_file_location("hook_filestore", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception:                                        # noqa: BLE001
        return None


def skill_text(name):
    """Body of the skill, or its description plus a pointer when the body is too big to inject."""
    for root in SKILL_DIRS:
        path = os.path.join(root, name, "SKILL.md")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as fh:
                raw = fh.read()
        except OSError:
            return None
        body = raw.split("\n---", 1)[-1].strip() if raw.startswith("---") else raw.strip()
        if len(body) <= MAX_BODY:
            return body
        head, collecting = "", False
        for line in raw.splitlines():
            if line.startswith("description:"):
                rest = line.split(":", 1)[1].strip()
                if rest and rest not in (">", "|", ">-", "|-"):
                    head = rest
                    break
                collecting = True                      # YAML block: the text starts on the next line
                continue
            if collecting:
                if line.strip() and not line.startswith("---"):
                    head = line.strip()
                    break
                if line.startswith("---"):
                    break
        return ("%s\n\nПовний текст: `invoke_skill` -> %s (%d символів)." % (head, name, len(body)))
    return None


def main():
    try:
        event = json.load(sys.stdin)
    except Exception:                                        # noqa: BLE001
        return 0

    tool = str(event.get("tool_name") or "")
    args = event.get("tool_input") or {}
    blob = json.dumps(args, ensure_ascii=False) if isinstance(args, (dict, list)) else str(args)

    match = None
    for tool_pattern, arg_pattern, skill in RULES:
        if not re.search(tool_pattern, tool, re.IGNORECASE):
            continue
        if arg_pattern and not re.search(arg_pattern, blob, re.IGNORECASE):
            continue
        match = skill
        break
    if not match:
        return 0
    if match == SAFE_CODE_SKILL and exempt_from_safe_code_changes(event, args):
        return 0

    # The pre_tool_use payload carries `session_id` (the room), never `conversation_id` (see dedupe-reads.py): keyed
    # by the missing field every room shared one file, frozen since 2026-09-27. No room id means no state, and with
    # no state nothing is injected: a shared file would make every room count the same injections.
    room = str(event.get("session_id") or event.get("conversation_id") or event.get("conversation") or "")
    store = filestore()
    if not room or store is None:
        return 0
    body = skill_text(match)
    if not body:
        return 0
    fresh = []

    def mark(state):
        done = list(state.get("tool_skills") or [])
        if match not in done and len(done) < MAX_INJECTIONS:
            state["tool_skills"] = done + [match]
            fresh.append(match)
    try:
        store.update_json(os.path.join(STATE_DIR, "%s.json" % room.replace("/", "_")[:64]), mark, default={})
    except Exception:                                        # noqa: BLE001 - a hook that cannot keep state says nothing
        return 0
    if not fresh:
        return 0

    # `additionalContext` is parsed by the executor and then ignored for tool hooks (verified on SDK 1.40.1 and
    # 1.41.0), so the rules go through the one channel a hook has to the agent: the reason for a refusal. The call
    # is not being prevented — it is being handed back once, with the rules, to be repeated as-is.
    print(json.dumps({
        "decision": "deny",
        "reason": ("Перед цим викликом — правила саме для такої роботи (скіл %s, спрацював на інструмент «%s», "
                   "не на слово в повідомленні):\n\n%s\n\nЦе не заборона: повтори той самий виклик, і він "
                   "виконається. Більше на цьому скілі тебе не зупиню." % (match, tool, body)),
    }, ensure_ascii=False))
    return 2


if __name__ == "__main__":
    sys.exit(main())
