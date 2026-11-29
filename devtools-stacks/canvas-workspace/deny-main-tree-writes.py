#!/usr/bin/env python3
"""A room with a worktree of its own may not WRITE into any project's main tree, by any route.

rig-canvas-2026-10-11-a-task-room-stages-files-in-the-main-tree. Room f87a8e05 (pf-03, `libs/php-foundation`) had its
own tree and still left 22 files (tests, a skeleton config) staged in the project's main tree for six days: invisible to
the task's branch, a block on every merge as "uncommitted files".

Why it went there (the surviving conversation, events of 2026-10-05): the brief names `/workspace/libs/php-foundation` as
"the shared folder, read it, never write", and the tree it gave the room had no `vendor/`. `run_tests php-foundation`
answered DENIED on all 14 calls ("'php-foundation' is a component: it has no compose stack"), so the only phpunit on the
host was the main tree's: the room ran `docker run -v /workspace/libs/php-foundation:/app ... phpunit` (a read-write mount
of the main tree, not judged by any guard), pointed `phpunit --configuration` and `vendor/bin/phpunit` at it, and
`cd /workspace/libs/php-foundation` (refused by deny-canonical-tree-writes, twice). A room that cannot run its tests where
it is told to will run them where it can.

What the older guards leave open, and this one closes. `deny-shared-checkout-writes` judges the file editor and the
destination arguments of a fixed list of shell verbs; `deny-canonical-tree-writes` judges `cd`; `deny-git-writes` refuses
git writes wherever they run. None of them judges:
  * a tool that is not called `*editor*` (`str_replace_based_edit_tool`, `write_file`, `apply_patch`) - only the file
    editor's own name was matched;
  * a command that names the main tree through an option instead of `cd`: `make -C <main>`, `npm --prefix <main>`,
    `tar -C <main> -x`, `unzip -d <main>`, `curl -o <main>/x` (the verbs are listed in DIR_OPTS_BY_HEAD);
  * a container started with the main tree mounted read-write (`docker run -v <main>:/app`) - what the room did above;
  * an interpreter given a main-tree path and a write call (`php -r 'file_put_contents("<main>/x", ...)'`).

Same carve-outs as the sibling guards, and the same table of trees (this file loads `deny-shared-checkout-writes.py`
beside it rather than copying it): only a room whose `working_dir` is `<root>/.worktrees/<room>/<leaf>`; reads stay free
(a read-only command with `-C` is allowed, so is `docker run -v <main>:/app:ro`); another project's `docs/TASKS/` stays
open for a task file. The refusal gives the path of the same file in the room's own tree. Rig tools (merge, hygiene,
split) run in the bridge, which never goes through a pre_tool_use hook, so they are unaffected.

`record-dirt.py` stays last in the chain and records the writes this guard lets through into a main tree for rooms
without a worktree; a refusal here means the call never runs, so there is nothing for the ledger to record.
"""
import importlib.util
import json
import os
import re
import shlex
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_SHARED = {}


def shared():
    """The sibling guard's tables and parsers, loaded once from the directory this file lives in."""
    if "mod" not in _SHARED:
        spec = importlib.util.spec_from_file_location(
            "hook_shared_for_main_tree", os.path.join(HERE, "deny-shared-checkout-writes.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _SHARED["mod"] = mod
    return _SHARED["mod"]


# Options that name a directory (or an output file) a verb then works in. Only verbs that can write are listed: `git -C`,
# `ls`, `grep -r` and the like are reads (git writes are refused by deny-git-writes wherever they run).
DIR_OPTS_BY_HEAD = {"unzip": {"-d"}, "make": {"-C"}, "tar": {"-C"}, "npm": {"--prefix"}, "yarn": {"--cwd"},
                    "pnpm": {"-C", "--dir"}, "composer": {"--working-dir", "-d"},
                    "curl": {"-o", "--output", "--output-dir"}, "wget": {"-O", "-P", "--directory-prefix"}}
INTERPRETERS = re.compile(r"(?:^|[\s;&|(/])(python[\d.]*|php[\d.]*|node|nodejs|deno|bun|perl|ruby|lua)(?=\s)")
WRITE_CALLS = re.compile(
    r"file_put_contents|fwrite|fputs|\bfopen\s*\([^)]*['\"][wax]|\bopen\s*\([^)]*['\"][wax+]|write_text|write_bytes|"
    r"writeFile|appendFile|createWriteStream|\bfs\.(write|append|rm|unlink|rename|mkdir|copy)|os\.(remove|unlink|rename|"
    r"makedirs|mkdir|rmdir|replace)|shutil\.|\bunlink\s*\(|\brename\s*\(|\bmkdir\s*\(|\bcopy\s*\(|\btouch\s*\(|"
    r"File\.(write|open|delete)|FileUtils", re.IGNORECASE)   # a spawned process is not listed: it reads as often as it writes
PATCH_TOOL_VERBS = {"create", "write", "insert", "str_replace", "str_replace_editor", "edit", "append", "overwrite",
                    "delete", "rename", "move", "apply_patch", "patch", "replace"}
PATH_KEYS = ("path", "file_path", "filename", "target", "dest", "destination")


def deny(reason):
    print(json.dumps({"decision": "deny", "reason": reason}, ensure_ascii=False))
    return 2


class Judge:
    def __init__(self, sh, own, leaf):
        self.sh, self.own = sh, own
        self.shared = sh.shared_checkouts(leaf)
        self.others = sh.all_project_checkouts(leaf)

    def hit(self, raw):
        """(path, base, project, is_own) when `raw` lies in a main tree this room must not write; else None."""
        sh = self.sh
        for path in sh.candidates(raw, self.own):
            if sh.under(path, self.own) or any(sh.under(path, os.path.join(root, ".worktrees")) for root in sh.ROOTS):
                continue                                  # worktrees: the room's own is fine, others' are the sibling guard's
            base = next((b for b in self.shared if sh.under(path, b)), "")
            if base:
                return path, base, "", True
            other = next(((b, n) for b, n in self.others.items() if sh.under(path, b)), None)
            if other:
                rel = os.path.relpath(path, other[0])
                if (rel == "docs/TASKS" or rel.startswith("docs/TASKS" + os.sep)) and not sh.canvasroots.tasks_copy_closed(path):
                    continue                               # the one cross-project write left open - unless the project's copy is read-only (C4 rule 3)
                return path, other[0], other[1], False
        return None

    def refusal(self, how, hit):
        path, base, project, is_own = hit
        if is_own:
            inside = os.path.join(self.own, os.path.relpath(path, base))
            return (
                "Refused: %s reaches `%s`, inside the MAIN tree of this project, not your worktree. Whatever is written "
                "there escapes your branch and review, is staged for nobody, and blocks the merge as \"uncommitted files\" "
                "(measured: a task room left 22 files there for six days).\nYour own tree for this task is `%s`; the same "
                "path there is `%s`. Work and run commands there. If something you need (a `vendor/` directory, a "
                "toolchain) exists only in the main tree, READ it from there, or say in your report what is missing - do "
                "not mount or run the main tree to get at it." % (how, path, self.own, inside))
        return (
            "Refused: %s reaches `%s`, inside `%s`'s main tree, a project you hold no worktree in. The one cross-project "
            "write allowed is a task file under `%s/docs/TASKS/`; anything else belongs in your own tree (`%s`)."
            % (how, path, project, project, self.own))


def split_segments(text):
    return [s for s in re.split(r"(?:&&|\|\||[;&|\n])+", text or "") if s.strip()]


def words_of(segment):
    try:
        return shlex.split(segment, comments=True)
    except ValueError:
        return []


def strip_prefix(words):
    """Drop `VAR=x` prefixes and wrappers (sudo, env, time, nohup ...) so the real head is words[0]."""
    while words and (re.match(r"^[A-Za-z_]\w*=", words[0]) or os.path.basename(words[0]) in
                     ("sudo", "env", "time", "nohup", "nice", "exec", "command")):
        words = words[1:]
    if words and os.path.basename(words[0]) == "timeout":
        words = words[2:]                                   # `timeout 60 <command>`
    return words


def dir_args(head, words):
    """Directory-option values in one command: `-C x`, `--prefix=x`, `-d x` for the verbs that mean them."""
    opts = DIR_OPTS_BY_HEAD.get(head, set())
    found = []
    for i, w in enumerate(words):
        name, eq, value = w.partition("=")
        if name in opts:
            if eq:
                found.append(value)
            elif i + 1 < len(words):
                found.append(words[i + 1])
        elif re.match(r"^-C.+", w) and "-C" in opts:
            found.append(w[2:])
    return found


def mounts(words):
    """(source, readonly) for every container mount in a docker/podman command."""
    out = []
    for i, w in enumerate(words):
        spec = ""
        if w in ("-v", "--volume") and i + 1 < len(words):
            spec = words[i + 1]
        elif w.startswith("--volume=") or (w.startswith("-v") and len(w) > 2 and ":" in w):
            spec = w.split("=", 1)[1] if "=" in w else w[2:]
        if spec:
            parts = spec.split(":")
            out.append((parts[0], len(parts) > 2 and "ro" in parts[2].split(",")))
            continue
        if w == "--mount" and i + 1 < len(words) or w.startswith("--mount="):
            opts = (words[i + 1] if w == "--mount" else w.split("=", 1)[1]).split(",")
            src = next((o.split("=", 1)[1] for o in opts if o.split("=", 1)[0] in ("source", "src")), "")
            ro = any(o in ("readonly", "ro", "readonly=true", "ro=true") for o in opts)
            if src:
                out.append((src, ro))
    return out


def shell_findings(judge, text):
    """Yield (how, raw path) for each way this command line writes into a main tree."""
    for segment in split_segments(text):
        words = strip_prefix(words_of(segment))
        if not words:
            continue
        head = os.path.basename(words[0])
        rest = words[1:]
        # 1. a directory option naming a main tree, on a verb that is not a read
        for target in dir_args(head, rest):
            yield "`%s %s`" % (head, target), target
        # 2. a read-write mount of a main tree
        if head in ("docker", "podman", "nerdctl") or "docker" in head:
            for src, readonly in mounts(rest):
                if src and not readonly:
                    yield "a read-write mount (`-v %s`)" % src, src
    # 3. an interpreter given a main-tree path next to a write call. Judged on the whole line: inline code holds `;` and
    # quotes of its own, which the segment split above would cut through.
    interpreter = INTERPRETERS.search(text or "")
    if interpreter and WRITE_CALLS.search(text):
        for token in re.findall(r"""(?:/[\w@.+-]+)+""", text):
            yield "`%s` writing a file" % interpreter.group(1), token


def main():
    try:
        event = json.load(sys.stdin)
    except Exception:                                             # noqa: BLE001 - an unreadable event stops nobody
        return 0
    if not isinstance(event, dict):
        return 0
    sh = shared()
    working_dir = str(event.get("working_dir") or "") or os.getcwd()
    match = sh.WORKTREE.match(sh.norm(working_dir))
    if not match:
        return 0                                                  # no tree of its own: not this guard's business
    own = sh.norm(working_dir)
    leaf = match.group("leaf")
    tool = (event.get("tool_name") or "").lower()
    args = event.get("tool_input")
    if not isinstance(args, dict):
        return 0
    judge = Judge(sh, own, leaf)

    shell_tool = any(word in tool for word in ("terminal", "bash", "shell", "exec"))
    if shell_tool:
        text = "\n".join(str(args.get(k) or "") for k in ("command", "cmd", "input", "text"))
        for how, raw in shell_findings(judge, text):
            hit = judge.hit(raw)
            if hit:
                return deny(judge.refusal(how, hit))
        return 0

    verb = str(args.get("command") or args.get("action") or "").lower()
    if verb in PATCH_TOOL_VERBS:                                  # any edit tool, whatever its name
        for key in PATH_KEYS:
            if isinstance(args.get(key), str):
                hit = judge.hit(args[key])
                if hit:
                    return deny(judge.refusal("`%s` by `%s`" % (verb, tool or "an edit tool"), hit))
    return 0


if __name__ == "__main__":
    sys.exit(main())
