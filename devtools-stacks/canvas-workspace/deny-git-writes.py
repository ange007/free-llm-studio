#!/usr/bin/env python3
"""Block git commands that write, before they run.

"Nothing enters git without the user asking, every time" has been an instruction in always-on context
for months, and an instruction is something a model can forget mid-task. Canvas runs `pre_tool_use`
hooks and treats exit code 2 as a refusal, so the same rule can be a guard instead of a request.

Reading stays free — `status`, `diff`, `log`, `show`, `ls-files` and friends are how the agent reports
what it changed. Only the verbs that move the tree or history are refused, and the refusal says why so
the agent asks instead of working around it.

Rewritten 2026-09-23 (rig-canvas-2026-09-23-an-agent-committed-past-deny-git-writes). Room 16e641ba
made commit b877bdc itself with `cd <tree> && git commit`. The regex this file used to be did match that
command; the guard never ran, because panel-dispatched rooms were created with no `hook_config` at all
(fixed in review-server). Probing the regex with the payloads the canvas sends showed what it did get
wrong: `git branch -f`, `git tag v9`, `g=git; $g commit`, `git pull`, `git fast-import` and every way
of switching off the second layer passed, while `grep 'git commit'`, `git log --grep=commit`,
`git stash list` and `git grep reset` were refused. So the command is now parsed - shell operators,
subshells, `$(...)`, `-c` strings, env prefixes, wrappers, absolute paths - and each git invocation is
judged by its subcommand and arguments rather than by whether a verb appears somewhere after `git`.

This is the first layer, and the one that explains itself. The second does not depend on parsing:
`git-guard.py`, wired in as `core.hooksPath`, refuses any ref update made from an agent's terminal, so a
script the agent writes and then runs is stopped by git itself. This file therefore also refuses the
commands that would switch the second layer off (`-c core.hooksPath=`, `git config core.hooksPath`,
`GIT_CONFIG_*`, `unset TMUX`) and edits of `.git/`, the hooks directory and the canvas gitconfig.

A parse failure falls back to the old regex, and a crash inside this file falls back to it too - it is
not left to the dispatcher's fail-open.
"""
import json
import os
import posixpath
import re
import shlex
import sys

LEGACY = re.compile(
    r"\bgit\b[^|;&]*?\b("
    r"commit|add|push|reset|switch|checkout|stash|clean|rebase|revert|merge|cherry-pick|"
    r"apply|am|filter-branch|gc|prune|update-ref|branch\s+-[dDmfMcC]|tag\s+-d|remote\s+(add|remove|set-url)"
    r")\b",
    re.IGNORECASE,
)

CMD_KEYS = ("command", "cmd", "commands", "input", "text")
PATH_KEYS = ("path", "file_path", "filename", "target", "dest", "destination")
EDITOR_WRITES = {"create", "write", "insert", "str_replace", "str_replace_editor", "edit", "append",
                 "overwrite", "delete", "rename", "move"}

HOOKS_DIR = "/home/openhands/.openhands/hooks"
GITCONFIG = "/home/openhands/.openhands/gitconfig"

# --- what counts as a git write -------------------------------------------------------------------

ALWAYS = {"commit", "commit-tree", "push", "reset", "rebase", "merge", "cherry-pick", "revert", "am",
          "update-ref", "filter-branch", "filter-repo", "fast-import", "replace", "pull", "clean", "add",
          "rm", "mv", "restore", "switch", "checkout", "gc", "prune", "repack", "pack-refs",
          "update-index", "read-tree", "mergetool", "checkout-index", "update-server-info",
          "maintenance", "apply"}
# `init` and `clone` are not here: a scratch repository in /tmp is not the project's history, and the
# second layer only guards repositories under the project roots. `init` is judged by WHERE it runs
# instead (`judge_init`): under those roots it is refused, because that is how a released room's
# directory came back as an empty repository on master (rig-bridge-2026-09-30-a-released-worktree-comes-
# back-as-an-empty-git-init).
PROTECTED_ROOTS = ("/workspace", "/projects", "/opt/data")
INIT_VALUE_OPTS = {"-b", "--initial-branch", "--template", "--separate-git-dir", "--object-format",
                   "--ref-format"}
# Where the current command runs: the event's working_dir, moved by `cd`/`pushd` as the text is walked.
STATE = {"cwd": ""}
READ_ONLY_FLAGS_APPLY = {"--check", "--stat", "--numstat", "--summary"}
GLOBAL_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--super-prefix",
                     "--config-env", "--exec-path", "--list-cmds", "--attr-source"}
# The second layer reads its switch from the gitconfig and tells an agent's terminal by $TMUX.
TAMPER_ENV = re.compile(r"^(GIT_CONFIG\w*|TMUX\w*)$")
HOOKSPATH = re.compile(r"core\.hookspath", re.IGNORECASE)

SHELLS = {"bash", "sh", "zsh", "dash", "ksh", "ash", "mksh", "fish", "busybox"}
INTERPRETERS = re.compile(r"^(python[\d.]*|pypy[\d.]*|node|nodejs|deno|bun|tsx|ts-node|perl|ruby|php|lua|"
                          r"osascript|awk|gawk|mawk)$")
WRAPPERS = {"sudo", "doas", "env", "command", "builtin", "exec", "nohup", "time", "nice", "ionice",
            "timeout", "stdbuf", "setsid", "chronic", "unbuffer", "xargs", "flock", "strace", "ltrace",
            "chroot", "runuser", "su", "watch", "caffeinate", "systemd-run", "script", "faketime",
            "catchsegv", "valgrind", "parallel", "then", "do", "else", "elif", "if", "while", "until",
            "!", "{", "}", "coproc"}
# Options of the wrappers above that take a separate value.
WRAPPER_VALUE_OPTS = {
    "sudo": {"-u", "-g", "-C", "-D", "-h", "-p", "-r", "-t", "-U", "-T"},
    "env": {"-u", "-C", "-S", "--unset", "--chdir", "--split-string"},
    "nice": {"-n", "--adjustment"},
    "ionice": {"-c", "-n", "-p", "-t"},
    "timeout": {"-s", "-k", "--signal", "--kill-after"},
    "stdbuf": {"-i", "-o", "-e"},
    "xargs": {"-a", "-d", "-E", "-e", "-I", "-i", "-L", "-l", "-n", "-P", "-s", "--arg-file",
              "--delimiter", "--max-args", "--max-procs", "--max-chars", "--replace"},
    "flock": {"-w", "-E", "--timeout", "--conflict-exit-code"},
    "watch": {"-n", "-d", "--interval"},
    "su": {"-c", "-s", "-g", "-G", "--command", "--shell"},
    "runuser": {"-u", "-g", "-G", "-c", "--command"},
    "systemd-run": {"-p", "-u", "--unit", "--property"},
    "script": {"-c", "--command", "-E", "-o", "-T"},
}
WRITE_TOOLS_LAST = {"cp", "mv", "install", "ln", "rsync"}
WRITE_TOOLS_ALL = {"tee", "touch", "mkdir", "rm", "rmdir", "truncate", "chmod", "chown", "dd", "patch",
                   "shred", "unlink"}
REDIRECTS = {">", ">>", ">|", "&>", "&>>", "<>"}
OPERATORS = {";", "&&", "||", "|", "&", "|&", ";;", "(", ")", "\n"}

CODE_GIT = re.compile(
    r"""(?:\bgit\b|["']git["'])[\s"',\]\[]*(?:(?:-C|-c|--git-dir|--work-tree)[\s"',=]+[^\s"',]+[\s"',\]\[]*)*"""
    r"""["']?(commit|commit-tree|push|reset|rebase|merge|cherry-pick|revert|am|update-ref|filter-branch|"""
    r"""fast-import|pull|stash|checkout|switch|restore|clean|add|rm|mv|tag|branch|notes|worktree|"""
    r"""symbolic-ref|replace|gc|prune|apply)\b""",
    re.IGNORECASE)


class Refuse(Exception):
    pass


def reason_git(what):
    # rig-prompts-2026-10-04-fix-texts-order-git-writes-the-hook-refuses (R12): say what the rig does and how
    # to undo a file, then "Keep working": the old last words made a weak model end the task. The prefix
    # stays, so refusals are still counted by it.
    return ("git write refused by hook: `%s` writes git. The rig commits your files when the room ends.\n"
            "To undo your change to a file: `git show HEAD:<path> > <path>`. To drop a new file: `rm <path>`.\n"
            "Keep working." % what.strip()[:160])


def reason_untrack(what):
    # 0e114731 (2026-10-26) reported `blocked` on `git rm --cached`: stopping tracking a file is the rig's commit's job, by the .gitignore.
    return ("git write refused by hook: `%s` writes git. To stop tracking a file and keep it on disk, add it to .gitignore: "
            "when the rig commits your work it also removes from the index every tracked file your branch's .gitignore newly ignores.\n"
            "Keep working." % what.strip()[:160])


def reason_init(what, where):
    return ("git init refused by hook: `%s` would make %s a repository of its own. A project's tree "
            "under /workspace already is one (or was released on purpose), and a second `.git` there "
            "cuts the directory off from the real history and its branch. Use `git status` and "
            "`git log` to read; for a scratch repository give an absolute path outside /workspace, "
            "e.g. `git init /tmp/scratch`."
            % (what.strip()[:160], where or "the current directory"))


def reason_tamper(what):
    return ("refused by hook: `%s` touches the git guard itself (hooks path, git config environment, "
            "the terminal marker, `.git/` internals or the canvas gitconfig). Those are how the rig "
            "keeps history writes with the bridge; leave them as they are and report what you needed."
            % what.strip()[:160])


# --- shell parsing ---------------------------------------------------------------------------------

def _match_paren(text, i):
    """Index just past the `)` closing the `(` at text[i]; quotes and nesting respected."""
    depth, j, n = 0, i, len(text)
    quote = None
    while j < n:
        c = text[j]
        if quote:
            if c == "\\" and quote == '"':
                j += 2
                continue
            if c == quote:
                quote = None
        elif c in "'\"":
            quote = c
        elif c == "\\":
            j += 2
            continue
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return j + 1
        j += 1
    raise ValueError("unbalanced $(")


def extract_substitutions(text):
    """Replace `$(...)`, `<(...)`, `>(...)` and backticks by a placeholder word; return (text, inner list).

    Single-quoted text is left alone: nothing expands inside it. The placeholder is `git` when the inner
    command names git (`$(which git)`, `$(command -v git)`), so `$(which git) commit` is judged as
    `git commit`; otherwise it is an opaque word.
    """
    out, inner, i, n = [], [], 0, len(text)
    quote = None
    while i < n:
        c = text[i]
        if quote == "'":
            out.append(c)
            if c == "'":
                quote = None
            i += 1
            continue
        if c == "\\" and i + 1 < n:
            out.append(text[i:i + 2])
            i += 2
            continue
        if c == "'" and quote is None:
            quote = "'"
            out.append(c)
            i += 1
            continue
        if c == '"':
            quote = None if quote == '"' else '"'
            out.append(c)
            i += 1
            continue
        if c in "$<>" and i + 1 < n and text[i + 1] == "(" and not (c == "$" and text[i + 2:i + 3] == "("):
            end = _match_paren(text, i + 1)
            body = text[i + 2:end - 1]
            inner.append(body)
            out.append(" git " if re.search(r"\bgit\b", body) else " __subst__ ")
            i = end
            continue
        if c == "`":
            end = text.find("`", i + 1)
            if end < 0:
                raise ValueError("unbalanced backtick")
            body = text[i + 1:end]
            inner.append(body)
            out.append(" git " if re.search(r"\bgit\b", body) else " __subst__ ")
            i = end + 1
            continue
        out.append(c)
        i += 1
    return "".join(out), inner


HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][\w.-]*)\1")


def split_heredocs(text):
    """Take heredoc bodies out of the text. Returns (text without bodies, [(owner line, body)])."""
    lines = text.split("\n")
    kept, bodies, i = [], [], 0
    while i < len(lines):
        line = lines[i]
        kept.append(line)
        tags = [m.group(2) for m in HEREDOC.finditer(line)]
        i += 1
        for tag in tags:
            body = []
            while i < len(lines) and lines[i].strip() != tag:
                body.append(lines[i])
                i += 1
            i += 1                                                   # the terminator line
            bodies.append((line, "\n".join(body)))
    return "\n".join(kept), bodies


def normalize(text):
    """Unquoted newlines become `;`, unquoted comments are dropped - shlex gets neither right by itself.

    (shlex ends a word at an in-word `#`, so `--format=a#b` loses the rest of the line, and with
    `whitespace_split` an unquoted newline is not a separator at all.)
    """
    out, quote, i, n = [], None, 0, len(text)
    while i < n:
        c = text[i]
        if quote:
            out.append(c)
            if c == "\\" and quote == '"' and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if c == quote:
                quote = None
            i += 1
            continue
        if c == "\\" and i + 1 < n:
            if text[i + 1] == "\n":                                   # a line continuation
                i += 2
                continue
            out.append(text[i:i + 2])
            i += 2
            continue
        if c in "'\"":
            quote = c
            out.append(c)
            i += 1
            continue
        if c == "\n":
            out.append(" ; ")
            i += 1
            continue
        if c == "#" and (i == 0 or text[i - 1] in " \t;&|()"):
            while i < n and text[i] != "\n":
                i += 1
            continue
        out.append(c)
        i += 1
    return "".join(out)


def tokenize(text):
    lex = shlex.shlex(normalize(text), posix=True, punctuation_chars=";&|()<>")
    lex.whitespace = " \t\r\n"
    lex.whitespace_split = True
    lex.commenters = ""
    return list(lex)


def split_simple(tokens):
    """Tokens -> list of simple commands (lists of words, redirect operators kept as words)."""
    cmds, cur = [], []
    for tok in tokens:
        if tok in OPERATORS or (set(tok) <= set(";&|()\n") and tok):
            if cur:
                cmds.append(cur)
            cur = []
            continue
        cur.append(tok)
    if cur:
        cmds.append(cur)
    return cmds


def is_assignment(word):
    return bool(re.match(r"^[A-Za-z_][A-Za-z0-9_]*(\[[^\]]*\])?\+?=", word))


# --- judging ---------------------------------------------------------------------------------------

def touches_guard_path(word):
    w = word.strip("'\"")
    if not w:
        return False
    if HOOKS_DIR in w or w.rstrip("/") == GITCONFIG or w.endswith("/.openhands/gitconfig"):
        return True
    if "/.openhands/hooks" in w or w.startswith(".openhands/hooks"):
        return True
    parts = [p for p in w.split("/") if p]
    return ".git" in parts or w == ".git"


def resolve_dir(target, base):
    """An absolute, normalised directory for `target` seen from `base`, or None when it cannot be told."""
    if not target or "$" in target or target.startswith("~") or "`" in target:
        return None
    if target.startswith("/"):
        return posixpath.normpath(target)
    return posixpath.normpath(posixpath.join(base, target)) if base else None


def judge_init(rest, cdirs, shown):
    """`git init [opts] [dir]` (after any `-C dir`): refused where it would touch a protected root."""
    pos, skip = [], False
    for r in rest:
        if skip:
            skip = False
        elif r in INIT_VALUE_OPTS:
            skip = True
        elif not r.startswith("-"):
            pos.append(r)
    base = STATE["cwd"] or None
    for c in cdirs:
        base = resolve_dir(c, base or "")
        if base is None:
            break
    target = resolve_dir(pos[0], base or "") if pos else base
    if target is None:
        raise Refuse(reason_init(shown, "a directory this hook cannot resolve"))
    if any(target == r or target.startswith(r + "/") for r in PROTECTED_ROOTS):
        raise Refuse(reason_init(shown, target))


def judge_git(args, whole):
    """`args` is everything after the git binary. Raises Refuse on a write."""
    i = 0
    cdirs = []
    while i < len(args):
        a = args[i]
        if a in GLOBAL_WITH_VALUE:
            val = args[i + 1] if i + 1 < len(args) else ""
            if a == "-C":
                cdirs.append(val)
            if a in ("-c", "--config-env") and HOOKSPATH.search(val):
                raise Refuse(reason_tamper("git %s %s" % (a, val)))
            i += 2
            continue
        if a.startswith("--") and "=" in a and a.split("=", 1)[0] in GLOBAL_WITH_VALUE:
            if HOOKSPATH.search(a):
                raise Refuse(reason_tamper("git " + a))
            i += 1
            continue
        if a.startswith("-c") and len(a) > 2:                        # -ccore.hooksPath=...
            if HOOKSPATH.search(a):
                raise Refuse(reason_tamper("git " + a))
            i += 1
            continue
        if a.startswith("-"):
            i += 1
            continue
        break
    if i >= len(args):
        return
    sub = args[i].lower()
    rest = args[i + 1:]
    shown = "git " + " ".join([sub] + rest[:4])
    flags = [r for r in rest if r.startswith("-")]
    pos = [r for r in rest if not r.startswith("-")]

    def deny():
        raise Refuse(reason_git(shown))

    if any(HOOKSPATH.search(r) for r in rest) and sub == "config":
        raise Refuse(reason_tamper(shown))
    if sub == "init":
        judge_init(rest, cdirs, shown)
        return
    if sub in ALWAYS:
        if sub == "apply" and flags and set(f.split("=")[0] for f in flags) <= READ_ONLY_FLAGS_APPLY:
            return
        if sub == "rm" and "--cached" in flags:
            raise Refuse(reason_untrack(shown))
        deny()
    if sub == "branch":
        writes = {"-d", "-D", "-m", "-M", "-c", "-C", "-f", "--force", "--delete", "--move", "--copy",
                  "-u", "--set-upstream-to", "--unset-upstream", "--edit-description", "--track",
                  "--no-track", "--set-upstream"}
        listing = {"-l", "--list", "-a", "--all", "-r", "--remotes", "--show-current", "--contains",
                   "--no-contains", "--merged", "--no-merged", "--points-at", "-v", "-vv", "--verbose"}
        fl = set(f.split("=")[0] for f in flags)
        if fl & writes:
            deny()
        # A bare name creates a branch - unless a listing flag makes it a pattern.
        if pos and not (fl & listing):
            deny()
        return
    if sub == "tag":
        fl = set(f.split("=")[0] for f in flags)
        if fl & {"-d", "--delete", "-a", "--annotate", "-s", "--sign", "-u", "--local-user", "-f",
                 "--force", "-m", "--message", "-F", "--file", "-e", "--edit"}:
            deny()
        if pos and not (fl & {"-l", "--list", "-n", "--contains", "--no-contains", "--points-at",
                              "--merged", "--no-merged", "-v", "--verify", "--column", "--sort"}):
            deny()
        return
    if sub == "stash":
        if pos and pos[0] in ("list", "show"):
            return
        deny()
    if sub == "notes":
        if not pos or pos[0] in ("list", "show", "get-ref"):
            return
        deny()
    if sub == "worktree":
        if pos and pos[0] == "list":
            return
        deny()
    if sub == "remote":
        if not pos or pos[0] in ("show", "get-url") or not rest:
            return
        deny()
    if sub == "reflog":
        if pos and pos[0] in ("expire", "delete", "drop"):
            deny()
        return
    if sub == "symbolic-ref":
        if len(pos) >= 2 or set(flags) & {"-d", "--delete"}:
            deny()
        return
    if sub == "hash-object":
        if "-w" in flags:
            deny()
        return
    if sub == "bisect":
        if pos and pos[0] in ("log", "view", "visualize", "help"):
            return
        deny()
    if sub == "submodule":
        if not pos or pos[0] in ("status", "summary"):
            return
        deny()
    if sub == "sparse-checkout":
        if pos and pos[0] == "list":
            return
        deny()
    if sub == "fetch":
        # `git fetch origin master:master` writes a local branch; plain fetch only moves refs/remotes.
        if any(":" in p and not p.lstrip("+").startswith("refs/remotes/") for p in pos[1:]):
            deny()
        return
    if sub == "config":
        fl = set(f.split("=")[0] for f in flags)
        reads = {"--get", "--get-all", "--get-regexp", "--get-urlmatch", "-l", "--list", "--get-color",
                 "--get-colorbool", "--show-origin", "--show-scope", "--name-only", "-z", "--null",
                 "--global", "--system", "--local", "--worktree", "--file", "-f", "--blob", "--type",
                 "--bool", "--int", "--path", "--default", "--includes", "--no-includes"}
        if fl - reads:
            deny()
        if pos and pos[0] in ("get", "list"):
            return
        if pos and pos[0] in ("set", "unset", "rename-section", "remove-section", "edit"):
            deny()
        if len(pos) >= 2 and not (fl & {"--get", "--get-all", "--get-regexp", "--get-urlmatch"}):
            deny()
        return
    if sub == "submodule--helper" or sub.startswith("filter"):
        deny()
    return


def unwrap(words):
    """Strip env assignments and wrappers. Returns (argv, assignments)."""
    assigns = []
    i = 0
    while i < len(words):
        w = words[i]
        if is_assignment(w):
            assigns.append(w)
            i += 1
            continue
        base = os.path.basename(w)
        if base in WRAPPERS:
            i += 1
            if base == "command" and i < len(words) and words[i] in ("-v", "-V"):
                return [], assigns                                   # `command -v git` asks, runs nothing
            opts = WRAPPER_VALUE_OPTS.get(base, set())
            if base in ("su", "runuser", "script"):
                # their command is a -c string: hand it back as a shell -c for recursion
                for k in range(i, len(words)):
                    if words[k] in ("-c", "--command") and k + 1 < len(words):
                        return ["sh", "-c", words[k + 1]], assigns
            while i < len(words):
                o = words[i]
                if o == "--":
                    i += 1
                    break
                if base == "env" and is_assignment(o):
                    assigns.append(o)
                    i += 1
                    continue
                if base == "env" and o in ("-u", "--unset") and i + 1 < len(words):
                    assigns.append(words[i + 1] + "=")               # unsetting counts as touching
                    i += 2
                    continue
                if o in opts:
                    i += 2
                    continue
                if o.startswith("-") and len(o) > 1:
                    i += 1
                    continue
                if base == "timeout" and re.match(r"^\d+(\.\d+)?[smhd]?$", o):
                    i += 1
                    continue
                if base in ("nice", "ionice") and re.match(r"^-?\d+$", o):
                    i += 1
                    continue
                if base == "flock" and not o.startswith("-"):
                    i += 1                                           # the lock file
                    break
                break
            continue
        break
    return words[i:], assigns


def check_redirects(words):
    for k, w in enumerate(words):
        target = None
        if w in REDIRECTS and k + 1 < len(words):
            target = words[k + 1]
        if target and touches_guard_path(target):
            raise Refuse(reason_tamper("> " + target))


def judge_command(words, variables, depth):
    check_redirects(words)
    # redirect operators and their targets are not arguments
    clean, skip = [], False
    for k, w in enumerate(words):
        if skip:
            skip = False
            continue
        if w in REDIRECTS or w in ("<", "<<", "<<<", "<&", ">&"):
            skip = True
            continue
        if re.match(r"^\d+$", w) and k + 1 < len(words) and words[k + 1] in REDIRECTS | {"<", ">&", "<&"}:
            continue
        clean.append(w)
    argv, assigns = unwrap(clean)
    for a in assigns:
        name = a.split("=", 1)[0].split("[")[0].rstrip("+")
        if TAMPER_ENV.match(name):
            raise Refuse(reason_tamper(a))
        if HOOKSPATH.search(a):
            raise Refuse(reason_tamper(a))
    if not argv:
        # A line of bare assignments sets shell variables for later words (`g=git; $g commit`).
        for a in assigns:
            name, _, value = a.partition("=")
            variables[name] = value
        return
    head = argv[0]
    m = re.match(r"^\$\{?([A-Za-z_]\w*)\}?$", head)
    if m:
        head = variables.get(m.group(1), head)
        argv = [head] + argv[1:]
    base = os.path.basename(head)

    if base in ("cd", "pushd"):
        targets = [w for w in argv[1:] if not w.startswith("-")]
        STATE["cwd"] = (resolve_dir(targets[0], STATE["cwd"]) or "") if targets else ""
        return
    if base in ("unset", "export", "declare", "typeset", "local", "readonly"):
        for w in argv[1:]:
            name = w.split("=", 1)[0]
            if TAMPER_ENV.match(name) or HOOKSPATH.search(w):
                raise Refuse(reason_tamper(" ".join(argv[:3])))
        for w in argv[1:]:
            if is_assignment(w):
                name, _, value = w.partition("=")
                variables[name] = value
        return
    if base == "eval":
        judge_text(" ".join(argv[1:]), variables, depth + 1)
        return
    if base in SHELLS:
        k = 1
        while k < len(argv):
            o = argv[k]
            if o.startswith("-") and "c" in o.lstrip("-") and not o.startswith("--"):
                if k + 1 < len(argv):
                    judge_text(argv[k + 1], variables, depth + 1)
                return
            if o == "-c" or o == "--command":
                if k + 1 < len(argv):
                    judge_text(argv[k + 1], variables, depth + 1)
                return
            k += 1
        return
    if INTERPRETERS.match(base):
        for k, o in enumerate(argv[1:], 1):
            if o in ("-c", "-e", "-E", "--eval", "-r", "--exec", "-p", "--print") and k + 1 < len(argv):
                code = argv[k + 1]
                m2 = CODE_GIT.search(code)
                if m2:
                    raise Refuse(reason_git(m2.group(0)))
                if HOOKSPATH.search(code):
                    raise Refuse(reason_tamper(code[:80]))
        if base in ("awk", "gawk", "mawk"):
            for o in argv[1:]:
                m2 = CODE_GIT.search(o)
                if m2:
                    raise Refuse(reason_git(m2.group(0)))
        return
    if base == "find":
        for k, o in enumerate(argv):
            if o in ("-exec", "-execdir", "-ok", "-okdir"):
                sub = []
                for w in argv[k + 1:]:
                    if w in (";", "\\;", "+"):
                        break
                    sub.append(w)
                if sub:
                    judge_command(sub, variables, depth + 1)
        return
    if base == "git" or re.match(r"^git(\.exe)?$", base):
        judge_git(argv[1:], argv)
        return
    if base.startswith("git-") and len(base) > 4:                    # /usr/lib/git-core/git-commit
        judge_git([base[4:]] + argv[1:], argv)
        return
    if base.startswith("$") or base == "__subst__":
        # An unresolved command word: judge what follows as if it were git's arguments.
        if len(argv) > 1:
            try:
                judge_git(argv[1:], argv)
            except Refuse:
                raise Refuse(reason_git(" ".join(argv[:4])))
        return
    if base in WRITE_TOOLS_ALL or base in WRITE_TOOLS_LAST or base in ("sed", "perl"):
        if base in ("sed", "perl") and not any(o.startswith("-i") or o == "--in-place" for o in argv[1:]):
            return
        for w in argv[1:]:
            if not w.startswith("-") and touches_guard_path(w):
                raise Refuse(reason_tamper(" ".join(argv[:4])))
        return
    return


def judge_text(text, variables=None, depth=0):
    if depth > 8:
        raise Refuse(reason_git("(nested too deep to read)"))
    if variables is None:
        variables = {}
    if HOOKSPATH.search(text) and re.search(r"\bgit\b|GIT_CONFIG", text):
        # checked on the raw text as well: quoting tricks do not get a hooks path past this
        raise Refuse(reason_tamper(HOOKSPATH.search(text).group(0)))
    text, bodies = split_heredocs(text)
    for owner, body in bodies:
        owner_words = re.findall(r"[\w./-]+", owner)
        owner_bases = {os.path.basename(w) for w in owner_words}
        if owner_bases & SHELLS or "git" in owner_bases:
            judge_text(body, variables, depth + 1)
        elif any(INTERPRETERS.match(b) for b in owner_bases):
            m = CODE_GIT.search(body)
            if m:
                raise Refuse(reason_git(m.group(0)))
    text, inner = extract_substitutions(text)
    for body in inner:
        judge_text(body, variables, depth + 1)
    for words in split_simple(tokenize(text)):
        judge_command(words, variables, depth)


def command_text(tool_input):
    if not isinstance(tool_input, dict):
        return str(tool_input or "")
    parts = []
    for k in CMD_KEYS:
        v = tool_input.get(k)
        if isinstance(v, str):
            parts.append(v)
        elif isinstance(v, list):
            parts.extend(str(x) for x in v)
    return "\n".join(parts)


def editor_paths(tool_input):
    if not isinstance(tool_input, dict):
        return []
    out = []
    for k in PATH_KEYS:
        v = tool_input.get(k)
        if isinstance(v, str):
            out.append(v)
    return out


def decide(event):
    """None to let the call through, else the refusal reason."""
    tool = (event.get("tool_name") or "").lower()
    ti = event.get("tool_input")
    shell_tool = (not tool) or any(t in tool for t in ("terminal", "bash", "shell", "exec", "cmd", "run"))
    if not shell_tool:
        # A file edit into .git/, the hooks directory or the canvas gitconfig is a git write by hand.
        verb = str((ti or {}).get("command") or (ti or {}).get("action") or "").lower() if isinstance(ti, dict) \
            else ""
        if verb in EDITOR_WRITES or (verb and verb != "view" and "view" not in verb and "read" not in verb):
            for p in editor_paths(ti):
                if touches_guard_path(p):
                    return reason_tamper("%s %s" % (verb, p))
        return None
    text = command_text(ti)
    if not text.strip():
        return None
    STATE["cwd"] = str(event.get("working_dir") or "") or os.getcwd()
    try:
        judge_text(text)
    except Refuse as r:
        return str(r)
    except ValueError:
        m = LEGACY.search(text)                                      # unbalanced quotes: the old rule
        if m:
            return reason_git(m.group(0))
    return None


def main():
    try:
        event = json.load(sys.stdin)
    except Exception:
        return 0                      # unreadable event is not a reason to stop the agent
    try:
        reason = decide(event if isinstance(event, dict) else {})
    except Exception:                 # noqa: BLE001 - a bug here falls back to the old rule, not to open
        text = command_text((event or {}).get("tool_input")) if isinstance(event, dict) else ""
        m = LEGACY.search(text or "")
        reason = reason_git(m.group(0)) if m else None
    if not reason:
        return 0
    print(json.dumps({"decision": "deny", "reason": reason}, ensure_ascii=False))
    return 2


if __name__ == "__main__":
    sys.exit(main())
