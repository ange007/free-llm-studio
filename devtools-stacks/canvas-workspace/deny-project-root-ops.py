#!/usr/bin/env python3
"""Refuse moving, renaming, deleting or replacing a top-level project directory, or the projects root.

Measured 2026-10-05 03:35:20 UTC: room 4f10b259 (a worktree of a shared front-end package) ran
`mv /workspace/<app> /workspace/<app>_temp` to see whether its test config worked without the app -
the config hardcodes that absolute path. `/workspace` in a room is the whole projects tree, read-write.
Docker then auto-created an empty directory as the bind-mount source of the app's restarting
containers (`${SRC:-.../<app>}:/app`), the cloud sync disabled itself ("Mismatch on sync root FSID"),
and the stack restart-looped for ~37 h before anyone noticed.

Why the guards that existed let it through (`deny-shared-checkout-writes.py`): for `cp`/`mv`/`ln`/
`rsync` it looked only at the LAST argument - the destination. A move also destroys its source, and
the source was never examined; the destination (`<app>_temp`) was a brand-new sibling name, which is
neither the room's own project nor any existing checkout, so nothing matched it. (That file now judges
a move's sources too; this one is the second, independent layer for the one thing nothing may do.)

What is refused, wherever the room works from (a room with no worktree of its own included - nobody
has a reason to do this, so no carve-out):

  * `mv`/`rename`/`rm`/`rmdir`/`unlink`/`shred`/`trash` of a protected directory;
  * `cp -r` of a whole protected directory (copy the files you need into your own worktree), `cp -T`
    onto one;
  * `rsync --delete*` onto one, `rsync --remove-source-files` out of one;
  * `find <protected> ... -delete` / `-exec rm|mv ...`;
  * `ln -f/-T` over one (`ln -sfn x /workspace/<app>`);
  * a python/node/ruby/perl one-liner naming one together with a rename/remove call (best effort);
  * a file-editor write whose path IS a protected directory.

Protected = the projects root itself (each of ROOTS that exists), every directory directly under it
(a project, or a container such as `libs`/`components`), every package directly under a container, and
the `.worktrees` directory. The list is read from the tree each time - no project name is written here.
A room's own worktree (`<root>/.worktrees/<room>/...`) is not in it, and stays free.

No relief valve: there is always another way (an env var or config override, a copy inside the room's
own worktree), and a valve here would just be the defect on a timer. Rig-side calls never reach a
pre_tool_use hook at all (see deny-canonical-tree-writes.py), so the rig's own tooling is unaffected.
"""
import fnmatch
import json
import os
import posixpath
import re
import shlex
import sys

if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import canvasroots  # noqa: E402 - the one list of the tree's spellings, beside the hooks
ROOTS = canvasroots.shared_roots()
CONTAINERS = ("libs", "components")
WORKTREE = re.compile(r"^(?P<root>.*?)/\.worktrees/(?P<room>[^/]+)(?:/(?P<leaf>[^/]+))?/?$")

EDITOR_WRITES = {"create", "write", "insert", "str_replace", "str_replace_editor", "edit", "append"}
SHELLS = {"sh", "bash", "zsh", "dash", "ash", "ksh"}
WRAPPERS = {"sudo", "env", "nice", "nohup", "time", "command", "exec", "builtin", "setsid", "stdbuf", "doas", "ionice"}
REMOVERS = {"mv", "rename", "rm", "rmdir", "unlink", "shred", "trash", "trash-put"}
INTERPRETER = re.compile(r"(?:^|[\s;&|(/])(?:python[\d.]*|node(?:js)?|ruby|perl|php|deno|bun)(?=\s)")
SEPARATORS = {";", "&&", "||", "|", "&", "|&", ";;", "(", ")"}
REDIRECT = re.compile(r"^\d*[<>]+&?$|^&>>?$")
CODE_RENAME = re.compile(
    r"os\.(?:rename|replace|remove|removedirs|rmdir|unlink|renames)\b"
    r"|shutil\.(?:move|rmtree|copytree)\b|\brmtree\b|\.(?:rename|rmdir|unlink)\("
    r"|\bfs(?:\.promises)?\.(?:rename|renameSync|rm|rmSync|rmdir|rmdirSync|unlink|unlinkSync|cp|cpSync)\b"
    r"|\.(?:renameSync|rmSync|rmdirSync|unlinkSync|cpSync)\b"          # require('fs').renameSync(...)
    r"|\bFile\.(?:rename|delete)\b|\bFileUtils\.(?:mv|rm|rm_r|rm_rf|remove_dir)\b"
    r"|\bDir\.(?:rmdir|delete|unlink)\b|(?<![\w.])(?:rename|rmdir|unlink)\s*\(")


def norm(path):
    return posixpath.normpath(path).rstrip("/") or "/"


def protected_paths():
    """{path: kind} for everything a room may not move, rename, delete or replace."""
    found = {}
    for root in ROOTS:
        if not os.path.isdir(root):
            continue
        found[norm(root)] = "the projects root"
        found[posixpath.join(norm(root), ".worktrees")] = "the room worktrees directory"
        try:
            names = os.listdir(root)
        except OSError:
            continue
        for name in names:
            if name.startswith("."):
                continue
            top = posixpath.join(norm(root), name)
            if not os.path.isdir(top):
                continue
            found[top] = "a top-level project directory"
            if name in CONTAINERS:
                try:
                    subs = os.listdir(top)
                except OSError:
                    subs = []
                for sub in subs:
                    sp = posixpath.join(top, sub)
                    if not sub.startswith(".") and os.path.isdir(sp):
                        found[sp] = "a project package directory"
    return found


def resolve(path, cwd):
    raw = path if path.startswith("/") else posixpath.join(cwd, path)
    return norm(raw)


def spellings(path, cwd):
    """The path as written and with its parent resolved (a symlinked parent still reaches the same dir)."""
    first = resolve(path, cwd)
    out = [first]
    try:
        real = posixpath.join(os.path.realpath(posixpath.dirname(first)), posixpath.basename(first))
        if norm(real) not in out:
            out.append(norm(real))
    except OSError:
        pass
    return out


def hit(arg, cwd, protected):
    """The protected path `arg` names (directly, or through a glob in a projects directory), or ''."""
    if not arg or "$" in arg or "`" in arg:
        return ""
    if any(c in posixpath.basename(arg) for c in "*?["):
        parent = resolve(posixpath.dirname(arg) or ".", cwd)
        pattern = posixpath.basename(arg)
        for path in protected:
            if posixpath.dirname(path) == parent and fnmatch.fnmatch(posixpath.basename(path), pattern):
                return path
        return ""
    for form in spellings(arg, cwd):
        if form in protected:
            return form
    return ""


def split_options(args):
    opts, paths, rest = [], [], False
    for a in args:
        if rest or not a.startswith("-") or a == "-":
            paths.append(a)
        elif a == "--":
            rest = True
        else:
            opts.append(a)
    return opts, paths


def short_flags(opts):
    return "".join(o[1:] for o in opts if o.startswith("-") and not o.startswith("--"))


def judge(words, cwd, protected):
    """(offending path, what it would do) for one simple command, or None."""
    while words and (re.match(r"^\w+=", words[0]) or posixpath.basename(words[0]).lstrip("\\") in WRAPPERS):
        wrapper = posixpath.basename(words[0])
        words = words[1:]
        while words and words[0].startswith("-"):
            flag = words.pop(0)
            if wrapper in ("sudo", "doas") and flag in ("-u", "-g", "-h", "-p", "-C", "-r", "-t", "-U") and words:
                words.pop(0)
    if not words:
        return None
    head = posixpath.basename(words[0]).lstrip("\\")
    opts, paths = split_options(words[1:])
    flags = short_flags(opts)
    long_opts = [o for o in opts if o.startswith("--")]

    if head in REMOVERS:
        if head == "mv" and ("-t" in opts or any(o.startswith("--target-directory") for o in long_opts)):
            # `mv a b -t DIR`: DIR is the destination, everything else a source - sources only matter.
            dest = None
            for index, w in enumerate(words[1:]):
                if w == "-t" and index + 2 < len(words):
                    dest = words[index + 2]
            paths = [p for p in paths if p != dest]
        elif head == "mv" and ("T" not in flags and "--no-target-directory" not in long_opts):
            paths = paths[:-1]                      # the destination of a plain mv is not removed
        for p in paths:
            found = hit(p, cwd, protected)
            if found:
                return found, "move, rename or delete"
        return None
    if head == "cp":
        recursive = any(c in flags for c in "rRa") or "--recursive" in long_opts or "--archive" in long_opts
        if "T" in flags or "--no-target-directory" in long_opts:
            found = hit(paths[-1], cwd, protected) if paths else ""
            if found:
                return found, "replace"
        if recursive:
            for p in paths[:-1]:
                found = hit(p, cwd, protected)
                if found:
                    return found, "copy whole (a recursive copy of a project)"
        return None
    if head == "rsync":
        delete = any(o.startswith("--delete") for o in long_opts)
        if delete and paths:
            found = hit(paths[-1], cwd, protected)
            if found:
                return found, "replace (rsync --delete onto)"
        if "--remove-source-files" in long_opts:
            for p in paths[:-1]:
                found = hit(p, cwd, protected)
                if found:
                    return found, "empty (rsync --remove-source-files from)"
        return None
    if head == "find":
        starts = []
        for w in words[1:]:
            if w.startswith("-") or w in ("(", "!"):
                break
            starts.append(w)
        destructive = "-delete" in words or any(
            words[i] in ("-exec", "-execdir", "-ok") and i + 1 < len(words)
            and posixpath.basename(words[i + 1]) in ("rm", "rmdir", "mv", "unlink", "shred")
            for i in range(len(words)))
        if destructive:
            for p in starts:
                found = hit(p, cwd, protected)
                if found:
                    return found, "delete (find -delete / -exec rm over)"
        return None
    if head == "ln":
        if "f" in flags or "T" in flags or "n" in flags or "--force" in long_opts \
                or "--no-target-directory" in long_opts:
            found = hit(paths[-1], cwd, protected) if paths else ""
            if found:
                return found, "replace (ln -f over)"
        return None
    return None


def commands(text):
    """Simple commands of a shell text as word lists, in order. Quotes are honoured, so a `;` inside
    `bash -c '...; ...'` or `python -c "...; ..."` does not cut the command; an unparseable line is skipped."""
    for line in (text or "").splitlines():
        try:
            lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
            lexer.whitespace_split = True
            lexer.commenters = ""
            tokens = list(lexer)
        except ValueError:
            continue
        words, skip = [], False
        for index, token in enumerate(tokens):
            if skip:
                skip = False
                continue
            if token in SEPARATORS:
                if words:
                    yield words
                words = []
            elif REDIRECT.match(token):
                skip = True                                   # the redirect's target is not an argument
                if words and re.match(r"^\d+$", words[-1]) and index > 0:
                    words.pop()                               # `2>` : the fd number
            else:
                words.append(token)
        if words:
            yield words


def judge_text(text, cwd, protected, depth=0):
    if depth > 4:
        return None
    for words in commands(text):
        head = posixpath.basename(words[0]).lstrip("\\")
        if head in ("cd", "pushd") and len(words) > 1:
            target = next((w for w in words[1:] if not w.startswith("-")), None)
            if target and "$" not in target and target != "~":
                cwd = resolve(target, cwd)
            continue
        if head in SHELLS and "-c" in words and words.index("-c") + 1 < len(words):
            found = judge_text(words[words.index("-c") + 1], cwd, protected, depth + 1)
            if found:
                return found
            continue
        found = judge(list(words), cwd, protected)
        if found:
            return found
    return None


def judge_code(text, protected):
    """Best effort: a one-liner that names a protected path as a whole string next to a rename/remove call."""
    if not CODE_RENAME.search(text):
        return None
    if not INTERPRETER.search(text):
        return None                                   # a grep or an echo that merely mentions both is not a rename
    for path in protected:
        if re.search(re.escape(path) + r"/?(?=$|[\s'\"`),;\]}])", text):
            return path, "move, rename or delete (a script that renames or removes it)"
    return None


def command_text(tool_input):
    parts = []
    for key in ("command", "cmd", "commands", "input", "text"):
        value = tool_input.get(key)
        if isinstance(value, str):
            parts.append(value)
        elif isinstance(value, list):
            parts.extend(str(item) for item in value)
    return "\n".join(parts)


def refusal(path, what, kind, own):
    return json.dumps({
        "decision": "deny",
        "reason": (
            "Refused: this would %s `%s`, %s of the shared projects tree. Those directories are what the "
            "live containers bind-mount and what the cloud sync watches. Renaming, deleting or replacing "
            "one makes Docker create an empty directory in its place and switches the sync off - measured "
            "2026-10-05: a room ran `mv /workspace/<app> /workspace/<app>_temp` to test a config, the "
            "app's stack crash-looped and its sync stayed disabled for ~37 hours before anyone noticed.\n"
            "Do this instead: leave the project directories alone. If a config hardcodes an absolute path "
            "to a project, override it with an environment variable or a config option for your test run "
            "(or point it at your own worktree); if you need a copy of something, copy only the files you "
            "need into your own worktree%s and work there."
            % (what, path, kind, (" (`%s`)" % own) if own else "")),
    }, ensure_ascii=False)


def main():
    try:
        event = json.load(sys.stdin)
    except Exception:                                        # noqa: BLE001 - an unreadable event stops nobody
        return 0

    tool_input = event.get("tool_input")
    if not isinstance(tool_input, dict):
        return 0
    tool = (event.get("tool_name") or "").lower()
    working_dir = norm(str(event.get("working_dir") or "") or os.getcwd())
    match = WORKTREE.match(working_dir)
    own = working_dir if match else ""

    verdict = None
    if "editor" in tool:
        if str(tool_input.get("command") or "").lower() in EDITOR_WRITES:
            protected = protected_paths()
            found = hit(str(tool_input.get("path") or ""), working_dir, protected)
            if found:
                verdict = (found, "replace", protected[found])
    elif any(word in tool for word in ("terminal", "bash", "shell", "exec", "cmd", "run")):
        text = command_text(tool_input)
        if text.strip():
            protected = protected_paths()
            found = judge_text(text, working_dir, protected) or judge_code(text, protected)
            if found:
                verdict = (found[0], found[1], protected[found[0]])
    if not verdict:
        return 0
    print(refusal(verdict[0], verdict[1], verdict[2], own))
    return 2


if __name__ == "__main__":
    sys.exit(main())
