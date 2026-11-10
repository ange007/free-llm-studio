#!/usr/bin/env python3
"""Refuse a test runner started from a room's tree in this container, and name the verb that runs it on the app host.

docs/research/2026-10-12-nfs-and-room-tests.md, proposal P1. The canvas container sees a room's tree over a soft NFS
mount of the app host's disk, and the host is memory over-committed: `npx vitest`, `phpunit` or `npm test` started here
mmap their files over NFS, stall, die with SIGBUS (core files, 3.5 GB in one room) and eat this container's memory (19 OOM
kills in the cgroup). `run_unit_spec` / `run_npm_script` / `run_tests` / `run_phpunit` / `run_e2e` (sk-run) run the same
suite on the app host against local files with node_modules in a docker volume. So the direct call is refused here and the
refusal names the exact call.

Refused only when all three hold: the command runs a test runner (RUNNERS, below - data), it runs in a project tree
(a room's worktree or a project's own checkout), and a sanctioned verb exists for that tree's toolchain (what the
resolver finds in the tree: package.json scripts, artisan, phpunit.xml, a compose file). A runner with no verb (pytest, go,
vitest with `--config`, a script sk-run does not allow) passes: a room is never stranded. A reviewer room (`.worktrees/rev-`)
and a command that only reads (`grep vitest`, `cat package.json`) are not touched - the runner must be the command itself.
After MAX_REFUSALS in one room the call passes too, so a broken verb cannot strand it.

Every refusal is counted in `hooks-state/test-runner-guard-<session>.json` (`refusals`, `by_runner`), next to
obs-cap-guard's own counter, so the effect can be read per room.
"""
import importlib.util
import json
import os
import re
import shlex
import sys

if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import canvasroots  # noqa: E402 - the one list of the tree's spellings, beside the hooks
ROOTS = canvasroots.shared_roots()
CONTAINERS = ("libs", "components")
STATE_DIR = os.environ.get("HOOKS_STATE_DIR", "/home/openhands/.openhands/hooks-state")
MAX_REFUSALS = 8
WORKTREE = re.compile(r"^(?P<root>.*?)/\.worktrees/(?P<room>[^/]+)/(?P<leaf>[^/]+)(?:/(?P<sub>.*))?$")

# The npm scripts a check may name (rigcore.common.packspec.NPM_CHECKS, the one list; a copy because this container has no rigcore,
# held equal by tests/test_npm_scripts_have_one_owner_2026_11_10.py).
NPM_SCRIPTS = ("test", "build", "lint", "type-check", "typecheck", "type-check:checkjs", "vue3:readiness",
               "build:lib", "build:types", "test:vue2", "test:coverage")

# The runners: (label, regex over the command once wrappers and `npx` are stripped, resolver). First hit wins.
# A resolver with no entry in RESOLVERS means "no verb exists for this runner" (pytest: sk-run has none).
RUNNERS = (
    ("vitest", r"^vitest\b", "vitest"),
    ("jest", r"^jest\b", "npm_suite"),
    ("playwright", r"^playwright test\b", "e2e"),
    ("phpunit", r"^(phpunit|paratest)\b|^php\s+\S*phpunit\b", "phpunit"),
    ("pest", r"^pest\b|^php\s+\S*pest\b", "artisan"),
    ("php artisan test", r"^php\s+artisan\s+test\b", "artisan"),
    ("pytest", r"^(pytest|py\.test)\b|^python3?\s+-m\s+pytest\b", "none"),
    ("npm test", r"^(npm|pnpm|yarn)\s+(?:run(?:-script)?\s+)?test(?::[\w.:-]+)?(?:\s|$)", "npm_script"),
    # A toolchain pack's own words (design 2026-10-25): this container has no Flutter at all; the pack's suite runs on the app host.
    ("flutter test", r"^flutter\s+test\b", "flutter_unit"),
    ("flutter analyze", r"^(flutter|dart)\s+analyze\b", "flutter_analyze"),
)
# Arguments a verb does not pass on: a command using them is not the verb's call, so it is not refused.
UNPASSED = re.compile(r"(?:^|\s)(--config\b|-c\s|--project\b|--workspace\b|--root\b|--version|-v\b|--help|-h\b|--list)")
WRAPPERS = {"time", "nice", "ionice", "env", "sudo", "nohup", "command", "xvfb-run", "stdbuf"}
RUNNER_PREFIXES = (("pnpm", "exec"), ("pnpm", "dlx"), ("npx",), ("bunx",), ("yarn", "dlx"))
SPEC_RE = re.compile(r"^[A-Za-z0-9._/@-]+\.(?:[cm]?[jt]sx?|vue)$")
CMD_KEYS = ("command", "cmd", "commands", "input", "text")


def norm(path):
    return os.path.normpath(path).rstrip("/") or "/"


def project_of(working_dir):
    """(root dir of the project's tree, app name, room key) for a room worktree or a project's own checkout, or None."""
    wd = norm(working_dir or "")
    m = WORKTREE.match(wd)
    if m:
        return "%s/.worktrees/%s/%s" % (m.group("root"), m.group("room"), m.group("leaf")), m.group("leaf"), m.group("room")[:8]
    for root in ROOTS:
        if wd == root or not wd.startswith(root + "/"):
            continue
        parts = wd[len(root) + 1:].split("/")
        if parts[0] == ".worktrees":
            return None
        depth = 2 if parts[0] in CONTAINERS and len(parts) > 1 else 1
        return "/".join([root] + parts[:depth]), parts[depth - 1], ""
    return None


def command_text(tool_input):
    if not isinstance(tool_input, dict):
        return str(tool_input or "")
    parts = []
    for key in CMD_KEYS:
        value = tool_input.get(key)
        if isinstance(value, str):
            parts.append(value)
        elif isinstance(value, list):
            parts.extend(str(item) for item in value)
    return "\n".join(parts)


def segments(text):
    """The commands of a shell line, split on && || ; | and newlines, each a token list (an unparseable one is skipped)."""
    out = []
    for seg in re.split(r"&&|\|\||[;|\n]", text):
        try:
            tokens = shlex.split(seg, comments=True)
        except ValueError:
            continue
        while tokens and (re.match(r"^[A-Za-z_]\w*=", tokens[0]) or tokens[0] in WRAPPERS):
            tokens.pop(0)
        if tokens and tokens[0] == "timeout":
            tokens = tokens[2:]
        if tokens:
            out.append(tokens)
    return out


def bare(tokens):
    """The runner's own command line: `npx`/`pnpm exec` and a bin directory stripped."""
    for prefix in RUNNER_PREFIXES:
        if tuple(tokens[:len(prefix)]) == prefix:
            tokens = tokens[len(prefix):]
            while tokens and tokens[0] in ("-y", "--yes", "--no-install", "--"):
                tokens = tokens[1:]
            break
    if tokens:
        tokens = [re.sub(r"^(?:\./)?(?:node_modules/\.bin|vendor/bin)/", "", tokens[0])] + tokens[1:]
    return tokens


def has(root, *names):
    return any(os.path.exists(os.path.join(root, n)) for n in names)


def npm_scripts(root):
    try:
        with open(os.path.join(root, "package.json"), encoding="utf-8") as fh:
            scripts = (json.load(fh) or {}).get("scripts") or {}
        return scripts if isinstance(scripts, dict) else {}
    except (OSError, ValueError):
        return {}


# Resolvers: (tree root, tokens after the runner word, command line) -> (tool, args), or None when no verb fits.
def r_npm_suite(root, args, line):
    return ("run_npm_script", {"script": "test"}) if "test" in npm_scripts(root) else None


def r_vitest(root, args, line):
    specs = [a for a in args if SPEC_RE.match(a)]
    if not specs:
        return r_npm_suite(root, args, line)
    spec = specs[0][len(root) + 1:] if specs[0].startswith(root + "/") else specs[0]
    if len(specs) == 1 and has(root, "package.json") and not spec.startswith("/") and ".." not in spec:
        return "run_unit_spec", {"spec": spec}
    return None


def r_npm_script(root, args, line):
    m = re.search(r"\btest(?::[\w.:-]+)?(?:\s|$)", line)
    script = m.group(0).strip() if m else "test"
    return ("run_npm_script", {"script": script}) if script in NPM_SCRIPTS and script in npm_scripts(root) else None


def r_e2e(root, args, line):
    specs = [a for a in args if SPEC_RE.match(a)]
    compose = has(root, "docker-compose.yml", "docker-compose.yaml", "compose.yaml", "compose.yml")
    if has(root, "package.json") and compose and len(specs) <= 1:
        return "run_e2e", ({"spec": specs[0]} if specs else {})
    return None


def php_filter(args):
    for i, a in enumerate(args):
        if a == "--filter" and i + 1 < len(args):
            return args[i + 1]
        if a.startswith("--filter="):
            return a.split("=", 1)[1]
    for a in args:
        if a.endswith("Test.php"):
            return os.path.basename(a)[:-4]
    return ""


def r_artisan(root, args, line):
    flt = php_filter(args)
    return ("run_tests", {"filter": flt} if flt else {}) if has(root, "artisan") else None


def r_phpunit(root, args, line):
    flt = php_filter(args)
    if has(root, "artisan") or (has(root, "composer.json") and has(root, "phpunit.xml", "phpunit.xml.dist")):
        return "run_phpunit", ({"filter": flt} if flt else {})
    return None


def r_flutter_unit(root, args, line):
    specs = [a for a in args if re.match(r"^test/[A-Za-z0-9_./-]+_test\.dart$", a) and ".." not in a]
    if has(root, "pubspec.yaml") and len(specs) <= 1:
        return "run_suite", dict({"suite": "unit"}, **({"arg": specs[0]} if specs else {}))
    return None


def r_flutter_analyze(root, args, line):
    return ("run_suite", {"suite": "analyze"}) if has(root, "pubspec.yaml") else None


RESOLVERS = {"vitest": r_vitest, "npm_suite": r_npm_suite, "npm_script": r_npm_script, "e2e": r_e2e,
             "artisan": r_artisan, "phpunit": r_phpunit, "flutter_unit": r_flutter_unit, "flutter_analyze": r_flutter_analyze}


def runner_call(tokens, root):
    """(runner label, (tool, args) or None) when these tokens run a test runner, else None."""
    tokens = bare(tokens)
    line = " ".join(tokens)
    for label, pattern, resolver in RUNNERS:
        if re.search(pattern, line):
            if UNPASSED.search(line):
                return None
            fn = RESOLVERS.get(resolver)
            return label, (fn(root, tokens[1:], line) if fn else None)
    return None


def find(text, working_dir):
    """The first refusable runner in a command line: (label, root, app, room, tool, args), or None."""
    cwd = norm(working_dir)
    for tokens in segments(text):
        if tokens[0] == "cd" and len(tokens) > 1:
            cwd = norm(tokens[1] if tokens[1].startswith("/") else os.path.join(cwd, tokens[1]))
            continue
        project = project_of(cwd)
        if not project:
            continue
        hit = runner_call(tokens, project[0])
        if hit and hit[1]:
            return (hit[0],) + project + hit[1]
    return None


def store():
    """The rig's shared store helper (`filestore.py`, installed next to this file), or None."""
    try:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "filestore.py")
        spec = importlib.util.spec_from_file_location("hook_filestore", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception:                                        # noqa: BLE001
        return None


def bump(session, label):
    """Count this refusal. Returns the number of refusals before this one in this room (0 when nothing can be stored)."""
    fs = store()
    if fs is None:
        return 0
    seen = []

    def count(state):
        before = int(state.get("refusals") or 0)
        seen.append(before)
        if before < MAX_REFUSALS:
            state["refusals"] = before + 1
            by = state.setdefault("by_runner", {})
            by[label] = int(by.get(label) or 0) + 1

    try:
        fs.update_json(os.path.join(STATE_DIR, "test-runner-guard-%s.json" % session), count)
    except (OSError, ValueError):
        return 0
    return seen[0] if seen else 0


def main():
    try:
        event = json.load(sys.stdin)
    except Exception:                                        # noqa: BLE001 - an unreadable event stops nobody
        return 0
    tool = (event.get("tool_name") or "").lower()
    if not any(word in tool for word in ("terminal", "bash", "shell", "exec", "cmd", "run")):
        return 0
    working_dir = str(event.get("working_dir") or "")
    if "/.worktrees/rev-" in working_dir:
        return 0                                             # a reviewer room runs nothing of its own
    text = command_text(event.get("tool_input"))
    if not text.strip():
        return 0
    hit = find(text, working_dir)
    if not hit:
        return 0
    label, _root, app, room, verb, args = hit
    session = str(event.get("session_id") or event.get("conversation_id") or "session").replace("/", "_")[:64]
    if bump(session, label) >= MAX_REFUSALS:
        return 0
    call = dict(app=app, **args)
    if room:
        call["worktree"] = room
    shown = ", ".join('%s="%s"' % (k, v) for k, v in call.items())
    print(json.dumps({
        "decision": "deny",
        "reason": ("Refused: `%s` started here reads the tree over a soft NFS mount and stalls or dies with a bus error "
                   "(and eats this container's memory). Run it on the app host, where the files are local: call the "
                   "ServerKit tool `%s(%s)`." % (label, verb, shown)),
    }, ensure_ascii=False))
    return 2


if __name__ == "__main__":
    sys.exit(main())
