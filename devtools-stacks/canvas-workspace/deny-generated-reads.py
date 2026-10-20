#!/usr/bin/env python3
"""Refuse a room opening a generated or vendored file, and steer recursive greps away from them.

rig-canvas-2026-09-29-a-room-reads-whole-large-files-into-a-small-models-context, item (2): rooms on small
free models ran 41-52k prompt tokens per call, and the generated files a grep or a `cat` can land in are
huge and useless to read: vicus/_ide_helper.php 28,134 lines, kontrl/_ide_helper.php 21,375, both
.phpstorm.meta.php, pie-js examples/pie-core.js 8,488 (a built bundle), documentation jquery.js 9,252.

Refused, with the reason and the alternative:
  * a file_editor `view` WITHOUT a range, and a shell `cat`/`less`/`more`/`bat`/`nl`/`grep`/`rg`/`ag`/
    `awk`/`strings`/`xxd`/`wc` naming such a file. A ranged view, and `head`/`tail`/`sed -n` (which are
    bounded by construction), pass - the file is not forbidden, whole-file reads of it are.
  * `grep -r`/`-R`/`--recursive` over a directory that holds `vendor/` or `node_modules/` (resolved against the
    working dir), unless `--include` or `--exclude-dir` limits the walk. A file, a glob, `src/` or a directory
    without those trees is not a problem and passes (2026-10-13: 25 of 60 refusals were exactly that).
What counts as generated or vendored: `_ide_helper*.php`, `.phpstorm.meta.php`, `*.min.js`, `*.min.css`,
any path under `dist/`, `build/`, `vendor/`, `node_modules/`, `*/examples/*.js`, plus the patterns in the
nearest `.freellm/readignore` above the file (one fnmatch pattern per line, `#` comments, a trailing `/`
means a directory and everything under it), so a project can add its own.

Fail-open like every guard here: an unreadable event or a command this file cannot tokenise passes.
"""
import fnmatch
import json
import os
import posixpath
import re
import shlex
import sys

BUILTIN_NAMES = ("_ide_helper*.php", ".phpstorm.meta.php", "*.min.js", "*.min.css")
BUILTIN_DIRS = ("dist", "build", "vendor", "node_modules")
RANGE_KEYS = ("view_range", "range", "start_line", "end_line", "lines", "offset", "limit")
READ_CMDS = {"cat", "less", "more", "bat", "nl", "tac", "grep", "egrep", "fgrep", "rg", "ag", "awk", "gawk",
             "strings", "xxd", "wc", "zgrep"}
BOUNDED_CMDS = {"head", "tail", "sed"}                       # bounded by construction: never refused
GREP_FAMILY = {"grep", "egrep", "fgrep", "zgrep"}
PATTERN_FIRST = {"grep", "egrep", "fgrep", "zgrep", "rg", "ag", "awk", "gawk"}
SEPARATORS = {"&&", "||", ";", "|", "&", "|&", "(", ")"}
EXCLUDE_FLAGS = ("--exclude-dir={vendor,node_modules,dist,build} --exclude='_ide_helper*' "
                 "--exclude='.phpstorm.meta.php' --exclude='*.min.js'")


def norm(path):
    return posixpath.normpath(str(path).replace("\\", "/"))


def readignore_patterns(path):
    """(project root, patterns) from the nearest .freellm/readignore above `path`, else (None, [])."""
    here = posixpath.dirname(norm(path)) if not os.path.isdir(path) else norm(path)
    for _ in range(14):
        candidate = posixpath.join(here, ".freellm", "readignore")
        if os.path.isfile(candidate):
            try:
                with open(candidate, encoding="utf-8") as handle:
                    lines = [line.strip() for line in handle.read().splitlines()]
            except OSError:
                return None, []
            return here, [line for line in lines if line and not line.startswith("#")]
        parent = posixpath.dirname(here)
        if parent == here:
            break
        here = parent
    return None, []


def why_generated(path, working_dir=""):
    """A short reason string when `path` is generated or vendored, else ""."""
    raw = str(path)
    absolute = norm(raw if posixpath.isabs(raw.replace("\\", "/")) else posixpath.join(working_dir or "/", raw))
    parts = [p for p in absolute.split("/") if p]
    base = parts[-1] if parts else ""
    for pattern in BUILTIN_NAMES:
        if fnmatch.fnmatch(base, pattern):
            return "a generated file (%s)" % pattern
    for directory in BUILTIN_DIRS:
        if directory in parts[:-1]:
            return "under %s/, which is generated or vendored" % directory
    if base.endswith(".js") and "examples" in parts[:-1]:
        return "an examples/ bundle"
    root, patterns = readignore_patterns(absolute)
    if root and patterns:
        rel = absolute[len(root):].lstrip("/")
        for pattern in patterns:
            if pattern.endswith("/"):
                if rel.startswith(pattern) or ("/" + pattern) in ("/" + rel):
                    return "listed in .freellm/readignore (%s)" % pattern
            elif fnmatch.fnmatch(rel, pattern) or fnmatch.fnmatch(base, pattern):
                return "listed in .freellm/readignore (%s)" % pattern
    return ""


def command_text(tool_input):
    if not isinstance(tool_input, dict):
        return str(tool_input or "")
    parts = []
    for key in ("command", "cmd", "commands", "input", "text"):
        value = tool_input.get(key)
        if isinstance(value, str):
            parts.append(value)
        elif isinstance(value, list):
            parts.extend(str(item) for item in value)
    return "\n".join(parts)


def segments(text):
    """Token lists, one per simple command; [] when the text cannot be tokenised."""
    out = []
    for line in text.splitlines():
        try:
            lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
            lexer.whitespace_split = True
            tokens = list(lexer)
        except ValueError:
            continue
        current = []
        for token in tokens:
            if token in SEPARATORS:
                if current:
                    out.append(current)
                current = []
            else:
                current.append(token)
        if current:
            out.append(current)
    return out


def command_name(tokens):
    for i, token in enumerate(tokens):
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", token) or token in ("sudo", "time", "nice", "env"):
            continue
        return posixpath.basename(token), tokens[i + 1:]
    return "", []


def positional_args(name, args):
    """The path-like arguments of a read command: no options, and no pattern/program first argument."""
    positional = []
    skip_next = False
    has_pattern_flag = any(a in ("-e", "-f", "--regexp", "--file") or a.startswith("--regexp=") for a in args)
    for arg in args:
        if skip_next:
            skip_next = False
            continue
        if arg in ("-e", "-f", "-m", "-A", "-B", "-C", "-g", "--glob", "--include", "--exclude",
                   "--exclude-dir", "--max-count", "-t", "--type"):
            skip_next = True
            continue
        if arg.startswith("-") and arg != "-":
            continue
        positional.append(arg)
    if name in PATTERN_FIRST and positional and not has_pattern_flag:
        positional = positional[1:]
    return positional


def is_recursive(args):
    for arg in args:
        if arg in ("-r", "-R", "--recursive", "--dereference-recursive"):
            return True
        if re.match(r"^-[A-Za-z]*[rR][A-Za-z]*$", arg):
            return True
    return False


def without_redirects(args):
    """`args` minus shell redirections (`2>/dev/null`, `> out`, `2>&1`): they are not search targets."""
    out = []
    skip = False
    for arg in args:
        if skip:
            skip = False
        elif arg and set(arg) <= set("<>&|"):
            skip = True
            if out and out[-1].isdigit():
                out.pop()
        else:
            out.append(arg)
    return out


def walks_vendored_tree(args, paths, working_dir):
    """The target (as typed) of a recursive grep that would walk vendor/ or node_modules/, else "".

    Refused only when the target directory, resolved against the working dir, holds `vendor/` or `node_modules/`
    AND neither `--include` nor `--exclude-dir` limits the walk. A named file, a glob or `$var` (cannot be
    resolved), and a directory that does not exist (grep would only print an error) are never refused. The one
    unverifiable case is the working dir itself (`.` or no path): when it cannot be read it is refused, as before.
    """
    if any(a.startswith(("--include", "--exclude-dir")) for a in args):
        return ""
    base = working_dir or os.getcwd()
    for target in paths or ["."]:
        if re.search(r"[*?\[$`]", target):
            continue
        resolved = norm(target if posixpath.isabs(target.replace("\\", "/")) else posixpath.join(base, target))
        if os.path.isfile(resolved):
            continue
        if not os.path.isdir(resolved):
            if resolved == norm(base):
                return target
            continue
        if any(os.path.isdir(posixpath.join(resolved, held)) for held in ("vendor", "node_modules")):
            return target
    return ""


def deny(reason):
    print(json.dumps({"decision": "deny", "reason": reason}, ensure_ascii=False))
    return 2


def check_editor(event):
    args = event.get("tool_input") or {}
    if not isinstance(args, dict) or str(args.get("command") or "").lower() != "view":
        return 0
    if any(args.get(key) for key in RANGE_KEYS):
        return 0                                             # a range is exactly what is wanted
    path = str(args.get("path") or "")
    if not path or os.path.isdir(path):
        return 0
    found = why_generated(path, str(event.get("working_dir") or ""))
    if not found:
        return 0
    return deny("Refused: `%s` is %s - reading it whole puts thousands of tokens of generated text into "
                "your history. Read the source it comes from, or `grep -n <symbol> <file>` with a range "
                "(`view_range`) if you must look inside." % (path, found))


def check_terminal(event):
    working_dir = str(event.get("working_dir") or "")
    text = command_text(event.get("tool_input"))
    if not text.strip():
        return 0
    for tokens in segments(text):
        name, args = command_name(tokens)
        args = without_redirects(args)
        if name in BOUNDED_CMDS or name not in READ_CMDS | {"rg", "ag"}:
            continue
        paths = positional_args(name, args)
        for path in paths:
            found = why_generated(path, working_dir)
            if found:
                return deny("Refused: `%s %s` opens %s - a generated or vendored file is not worth its "
                            "tokens. Read the source it is built from, or a bounded slice with `sed -n "
                            "'A,Bp' %s`." % (name, path, found, path))
        if name in GREP_FAMILY and is_recursive(args):
            walked = walks_vendored_tree(args, paths, working_dir)
            if walked:
                return deny("Refused: a recursive `%s` over %s walks vendored and generated files (vendor/, "
                            "node_modules/, _ide_helper.php at 20-28k lines). Limit it with `--include='*.php'` "
                            "or add the exclusions: `%s`, or name the directory you actually mean."
                            % (name, walked, EXCLUDE_FLAGS))
    return 0


def main():
    try:
        event = json.load(sys.stdin)
    except Exception:                                        # noqa: BLE001 - an unreadable event stops nobody
        return 0
    tool = (event.get("tool_name") or "").lower()
    try:
        if "editor" in tool:
            return check_editor(event)
        if any(word in tool for word in ("terminal", "bash", "shell", "exec", "cmd", "run")):
            return check_terminal(event)
    except Exception:                                        # noqa: BLE001 - fail open, like every guard here
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
