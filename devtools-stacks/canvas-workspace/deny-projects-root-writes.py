#!/usr/bin/env python3
"""Refuse creating or writing a FILE directly in the projects root.

Audit 2026-11-25: `/opt/data/projects` held files no rule had ever forbidden (a route dump, a `test_setup/` scratch
directory, a `node_modules/`). The root is a tree of project directories and nothing else; the sibling guard
(`deny-project-root-ops.py`) stops a project directory being moved or deleted, but nothing stopped a new file or scratch
directory appearing next to the projects. The tree is two-way cloud-synced, so a stray file there propagates to every machine.

Refused: a path DIRECTLY under a projects root (each of ROOTS) whose name is not an existing directory, as the target of
  * the file editor / a write-file / patch tool (`create`, `write`, `insert`, `str_replace`, `edit`, `append`, ...);
  * a shell redirection (`>`, `>>`, `&>`), `tee`, `touch`, `truncate`, `dd of=`, `curl -o`, `wget -O`;
  * the destination of `cp`, `mv`, `install`, `ln`, `rsync`, `scp` (also `-t DIR`; a plain-file copy INTO the root itself);
  * a python/node/ruby/perl/php one-liner that names such a path next to a write call (best effort).
Not refused: anything inside a project (`<root>/<project>/...`), inside `<root>/.worktrees/<room>/...`, reading the root, `mkdir`
(a new project directory is allowed, AGENTS.md "A new project"), and a path into an existing top-level directory. The list of
registered projects is read from the tree each time - no project name is written here. A relative path is resolved against the
call's working directory, a `cd` earlier in the command line included.

No relief valve (same reason as deny-project-root-ops.py). Rig-side calls never reach a pre_tool_use hook.
"""
import importlib.util
import json
import os
import posixpath
import re
import shlex
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import canvasroots  # noqa: E402 - the one list of the tree's spellings, beside the hooks
ROOTS = canvasroots.shared_roots()

_SIBLING = {}


def sibling():
    """deny-project-root-ops.py's parsers (wrappers, shells, option splitting, path resolution), loaded from this directory."""
    if "mod" not in _SIBLING:
        spec = importlib.util.spec_from_file_location("hook_sibling_for_root_writes", os.path.join(HERE, "deny-project-root-ops.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _SIBLING["mod"] = mod
    return _SIBLING["mod"]


EDIT_VERBS = {"create", "write", "insert", "str_replace", "str_replace_editor", "edit", "append", "overwrite", "apply_patch"}
EDIT_TOOL = re.compile(r"write|edit|create|patch", re.IGNORECASE)
PATH_KEYS = ("path", "file_path", "filename", "target", "dest", "destination")
COPY_VERBS = {"cp", "mv", "install", "ln", "rsync", "scp"}
PATH_VERBS = {"touch", "tee", "truncate"}
INTERPRETER = re.compile(r"(?:^|[\s;&|(/])(?:python[\d.]*|node(?:js)?|ruby|perl|php|deno|bun)(?=\s)")
WRITE_CALL = re.compile(
    r"file_put_contents|\bfopen\s*\([^)]*['\"][wax]|\bopen\s*\([^)]*['\"][wax+]|write_text|write_bytes|writeFile|appendFile|"
    r"createWriteStream|\bfs\.(?:write|append|copy)|shutil\.(?:copy|move)|\.mkdir|\btouch\b", re.IGNORECASE)
REDIRECT = re.compile(r"^\d*[<>]+&?$|^&>>?$")


def parse(text):
    """(words, redirect targets) for each simple command of `text`. Quotes are honoured; an unparseable line is skipped."""
    separators = sibling().SEPARATORS
    for line in (text or "").splitlines():
        try:
            lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
            lexer.whitespace_split = True
            lexer.commenters = ""
            tokens = list(lexer)
        except ValueError:
            continue
        words, targets, pending = [], [], None
        for token in tokens:
            if pending is not None:
                if pending and token and not re.match(r"^&?\d+$|^-$", token):
                    targets.append(token)                         # `2>&1`, `>&-` name no file
                pending = None
                continue
            if token in separators:
                if words or targets:
                    yield words, targets
                words, targets = [], []
            elif REDIRECT.match(token):
                pending = ">" in token                            # an input redirect (`<`) writes nothing
                if words and re.match(r"^\d+$", words[-1]):
                    words.pop()                                   # the fd number of `2>`
            else:
                words.append(token)
        if words or targets:
            yield words, targets


def strip_wrappers(words):
    wrappers = sibling().WRAPPERS
    words = list(words)
    while words and (re.match(r"^\w+=", words[0]) or posixpath.basename(words[0]).lstrip("\\") in wrappers):
        wrapper = posixpath.basename(words[0])
        words = words[1:]
        while words and words[0].startswith("-"):
            flag = words.pop(0)
            if wrapper in ("sudo", "doas") and flag in ("-u", "-g", "-h", "-p", "-C", "-r", "-t", "-U") and words:
                words.pop(0)
    return words


def root_set():
    return {sibling().norm(r) for r in ROOTS}


def stray(arg, cwd):
    """The path `arg` names when it is a new entry directly under a projects root (not an existing directory), else ''."""
    if not arg or "$" in arg or "`" in arg or arg.startswith(("/dev/", "-")) or any(c in arg for c in "*?["):
        return ""
    roots = root_set()
    for form in sibling().spellings(arg, cwd):
        parent, name = posixpath.dirname(form), posixpath.basename(form)
        if parent in roots and name and not os.path.isdir(form):
            return form
    return ""


def into_root(arg, cwd):
    return bool(arg) and "$" not in arg and "`" not in arg and sibling().resolve(arg, cwd) in root_set()


def judge_command(words, targets, cwd):
    """The stray path one simple command would create or write, or ''."""
    for target in targets:
        found = stray(target, cwd)
        if found:
            return found
    words = strip_wrappers(words)
    if not words:
        return ""
    s = sibling()
    head = posixpath.basename(words[0]).lstrip("\\")
    opts, paths = s.split_options(words[1:])
    flags = s.short_flags(opts)
    if head in PATH_VERBS:
        for p in paths:
            found = stray(p, cwd)
            if found:
                return found
    elif head in COPY_VERBS and paths:
        dest = paths[-1]
        for index, w in enumerate(words[1:]):
            if w in ("-t", "--target-directory") and index + 2 < len(words):
                dest = words[index + 2]
            elif w.startswith("--target-directory="):
                dest = w.split("=", 1)[1]
        recursive = any(c in flags for c in "rRa") or "--recursive" in opts or "--archive" in opts
        sources = [p for p in paths if p != dest]
        files_only = bool(sources) and all(os.path.isfile(s.resolve(p, cwd)) for p in sources)
        directory_in = not files_only and (recursive or (head == "mv" and bool(sources)
                                                          and all(os.path.isdir(s.resolve(p, cwd)) for p in sources)))
        found = "" if directory_in else stray(dest, cwd)            # a directory copied or moved in is a new project
        if found:
            return found
        if head in ("cp", "mv", "install", "rsync") and into_root(dest, cwd) and not recursive and len(paths) > 1:
            return posixpath.join(s.resolve(dest, cwd), posixpath.basename(paths[0].rstrip("/")))
    elif head == "dd":
        for w in words[1:]:
            found = stray(w[3:], cwd) if w.startswith("of=") else ""
            if found:
                return found
    elif head in ("curl", "wget"):
        flag_names = ("-o", "--output") if head == "curl" else ("-O", "--output-document")
        for index, w in enumerate(words[1:]):
            if w in flag_names and index + 2 < len(words):
                found = stray(words[index + 2], cwd)
                if found:
                    return found
    return ""


def judge_text(text, cwd, depth=0):
    if depth > 4:
        return ""
    s = sibling()
    for words, targets in parse(text):
        head = posixpath.basename(words[0]).lstrip("\\") if words else ""
        if head in ("cd", "pushd") and len(words) > 1:
            target = next((w for w in words[1:] if not w.startswith("-")), None)
            if target and "$" not in target and target != "~":
                cwd = s.resolve(target, cwd)
            continue
        if head in s.SHELLS and "-c" in words and words.index("-c") + 1 < len(words):
            found = judge_text(words[words.index("-c") + 1], cwd, depth + 1)
            if found:
                return found
            continue
        found = judge_command(words, targets, cwd)
        if found:
            return found
    return ""


def judge_code(text):
    """Best effort: a one-liner that names `<root>/<new name>` as a whole string next to a write call."""
    if not INTERPRETER.search(text) or not WRITE_CALL.search(text):
        return ""
    for root in root_set():
        for m in re.finditer(r"(?<![\w./:-])" + re.escape(root) + r"/([^/\s'\"`),;\]}]+)(?=['\"`),;\]}\s]|$)", text):
            if not os.path.isdir(posixpath.join(root, m.group(1))):
                return posixpath.join(root, m.group(1))
    return ""


def command_text(tool_input):
    parts = []
    for key in ("command", "cmd", "commands", "input", "text"):
        value = tool_input.get(key)
        if isinstance(value, str):
            parts.append(value)
        elif isinstance(value, list):
            parts.extend(str(item) for item in value)
    return "\n".join(parts)


def refusal(path):
    return json.dumps({"decision": "deny", "reason": (
        "Refused: this would create or write `%s`, a file directly in the projects root. The root holds project "
        "directories and nothing else; it is cloud-synced to every machine, so a stray file or scratch directory there "
        "stays and spreads.\n"
        "Write it instead: code and notes inside your own project tree (your working directory); a plan in "
        "`docs/plans/` of the project; throwaway files in `mktemp -d`, removed when you are done. A new project is a "
        "new directory (`mkdir`), not a loose file." % path)}, ensure_ascii=False)


def main():
    try:
        event = json.load(sys.stdin)
    except Exception:                                        # noqa: BLE001 - an unreadable event stops nobody
        return 0
    tool_input = event.get("tool_input")
    if not isinstance(tool_input, dict):
        return 0
    tool = (event.get("tool_name") or "").lower()
    cwd = sibling().norm(str(event.get("working_dir") or "") or os.getcwd())
    verb = str(tool_input.get("command") or tool_input.get("action") or "").lower()
    found = ""
    if verb not in EDIT_VERBS and any(word in tool for word in ("terminal", "bash", "shell", "exec", "cmd")):
        text = command_text(tool_input)
        if text.strip():
            found = judge_text(text, cwd) or judge_code(text)
    elif verb in EDIT_VERBS or (EDIT_TOOL.search(tool) and verb not in ("view", "read")):
        for key in PATH_KEYS:
            value = tool_input.get(key)
            found = stray(value, cwd) if isinstance(value, str) else ""
            if found:
                break
    if not found:
        return 0
    print(refusal(found))
    return 2


if __name__ == "__main__":
    sys.exit(main())
