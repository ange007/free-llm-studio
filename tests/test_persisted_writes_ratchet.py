"""Guard: every persisted store is written through `rigcore.common.filestore`, not by a private write.

docs/TASKS/proposed/rig-core-2026-10-07-every-store-gets-one-entry-and-exit-point.md, step 0. Each script used to carry
its own "tmp + replace" (or a plain truncating `open(..., "w")`), with its own failure default; a torn file then read as `{}`
and the next writer saved that `{}` over the real data. `filestore.py` is the one place that may do the write.

This is a RATCHET, not a ban: `tests/persisted-writes-ratchet.json` holds, per file, how many direct persistence calls it
still makes (open for write/append/create, `json.dump`/`yaml.dump` to a file, `write_text`/`write_bytes`, `os.replace`/
`os.rename`, `tempfile.mkstemp`, `fcntl.flock`). The test fails when a count rises or a file with a count appears that
is not in the baseline, and it fails when a count FALLS without the baseline being lowered, so the number only goes down.
Regenerate after fixing a file: `PERSISTED_WRITES_RATCHET_WRITE=1 pytest tests/test_persisted_writes_ratchet.py`.

Python is counted by the AST. A shell script is counted by line: a `>`, `>>`, `tee` or `sed -i` whose target is under /etc,
/var/lib or /opt/stacks (a regex, so it errs towards counting; a count that is a false positive is simply in the baseline).
Scope: `devtools-stacks/**`, the gateway of the pinned core (`core/litellm`, `core/lib`, `core/systemd`) and `rig/mcp/**`; one-off `rig/*.py` patch scripts are out.
"""
# slot-test: reads every source file
import ast
import json
import os
import re

import conftest

BASELINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "persisted-writes-ratchet.json")
ROOTS = ("devtools-stacks", "core/litellm", "core/lib", "core/systemd", os.path.join("rig", "mcp"))   # core/*: the gateway, which sat in devtools-stacks before the pin
OWNERS = {
    "devtools-stacks/rig-core/rigcore/common/filestore.py",     # the one module that may write; gateway_store and envfile import it
    "core/lib/filestore.py",                                    # the same file, in the core it is a shared copy of
}
SKIP_DIRS = {"__pycache__", "node_modules", ".git", ".venv"}
NOT_RUN_HERE = {"core/litellm/model-audit", "core/litellm/ollama-watchdog"}     # core files this rig never installs (rig-ship CORE_NOT_SHIPPED)
MODE_RE = re.compile(r"[rwaxbtU+]{1,4}")    # a file mode, not a URL or a path that happens to be an argument
WRITE_FLAGS = set("wax+")


def _is_python(path):
    if path.endswith(".py"):
        return True
    if os.path.splitext(path)[1]:
        return False
    try:
        with open(path, "rb") as handle:
            first = handle.readline(200)
    except OSError:
        return False
    return first.startswith(b"#!") and b"python" in first


def _dotted(node):
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def _mode_of(call, position):
    for keyword in call.keywords:
        if keyword.arg == "mode":
            return keyword.value
    return call.args[position] if len(call.args) > position else None


KERNEL_MARK = "# kernel-interface:"     # on the call's line, then the reason: a sysfs/procfs control file has no tmp + rename
KERNEL_ROOTS = ("/sys/", "/proc/")


def _kernel_interface(node, lines):
    """A write onto a kernel control file (/sys, /proc) is not a store write: the kernel takes the bytes whole and a rename onto
    it is impossible. Recognised by a literal path under /sys/ or /proc/, or by `# kernel-interface: <why>` on the call's own
    line (a path built at run time). Nothing else is exempt, so a real store never leaves the count this way."""
    first = node.args[0] if node.args else None
    if isinstance(first, ast.Constant) and isinstance(first.value, str) and first.value.startswith(KERNEL_ROOTS):
        return True
    return 0 < node.lineno <= len(lines) and KERNEL_MARK in lines[node.lineno - 1]


def _writes(tree, lines=()):
    """How many direct persistence calls the module makes (`lines`: the source lines, for the kernel-interface mark)."""
    count = 0
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or _kernel_interface(node, lines):
            continue
        name = _dotted(node.func)
        tail = name.rsplit(".", 1)[-1]
        if name in ("open", "io.open", "codecs.open", "os.fdopen") or tail == "open":
            # open(path, mode), io.open, codecs.open, os.fdopen(fd, mode): mode is the 2nd argument; `Path(..).open(mode)` the 1st
            mode = _mode_of(node, 0 if isinstance(node.func, ast.Attribute) and name == "open" else 1)
            if (isinstance(mode, ast.Constant) and isinstance(mode.value, str) and MODE_RE.fullmatch(mode.value)
                    and WRITE_FLAGS & set(mode.value)):
                count += 1
        elif name in ("json.dump", "yaml.dump", "yaml.safe_dump"):
            if len(node.args) >= 2 or any(k.arg in ("fp", "stream") for k in node.keywords):
                count += 1
        elif tail in ("write_text", "write_bytes") and "." in name:
            count += 1
        elif name in ("os.replace", "os.rename", "tempfile.mkstemp", "fcntl.flock"):
            count += 1
    return count


PERSISTED_PATH = r"(?:/etc/|/var/lib/|/opt/stacks/)"
SHELL_WRITE = re.compile(r"(?<![0-9&<])>>?\s*[\"']?[^\s\"'|;&)]*" + PERSISTED_PATH
                         + r"|\btee\b[^|;&]*" + PERSISTED_PATH + r"|\bsed\s+-i\b[^|;&]*" + PERSISTED_PATH)


def _is_shell(path):
    if path.endswith(".sh"):
        return True
    if os.path.splitext(path)[1]:
        return False
    try:
        with open(path, "rb") as handle:
            first = handle.readline(200)
    except OSError:
        return False
    return first.startswith(b"#!") and (b"bash" in first or b"/sh" in first)


def _shell_writes(text):
    """How many lines of a shell script write onto /etc, /var/lib or /opt/stacks with `>`, `>>`, `tee` or `sed -i`."""
    return sum(1 for line in text.splitlines() if not line.lstrip().startswith("#") and SHELL_WRITE.search(line))


def scan():
    found = {}
    for root in ROOTS:
        for folder, dirs, names in os.walk(os.path.join(conftest.REPO_ROOT, root)):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            for name in sorted(names):
                path = os.path.join(folder, name)
                rel = os.path.relpath(path, conftest.REPO_ROOT).replace(os.sep, "/")
                if rel in OWNERS or rel in NOT_RUN_HERE:
                    continue
                try:
                    if _is_python(path):
                        with open(path, encoding="utf-8") as handle:
                            source = handle.read()
                            count = _writes(ast.parse(source, filename=rel), source.splitlines())
                    elif _is_shell(path):
                        with open(path, encoding="utf-8", errors="replace") as handle:
                            count = _shell_writes(handle.read())
                    else:
                        continue
                except (OSError, SyntaxError, ValueError):
                    continue
                if count:
                    found[rel] = count
    return found


def test_persisted_writes_only_go_down():
    found = scan()
    if os.environ.get("PERSISTED_WRITES_RATCHET_WRITE"):
        with open(BASELINE, encoding="utf-8") as handle:
            why = json.load(handle).get("why") or {}                       # the reasons are kept: a regenerated file still says why
        with open(BASELINE, "w", encoding="utf-8") as handle:
            json.dump({"total": sum(found.values()), "files": found, "why": {k: v for k, v in why.items() if k in found}}, handle,
                      indent=0, sort_keys=True)
            handle.write("\n")
    with open(BASELINE, encoding="utf-8") as handle:
        baseline = json.load(handle)["files"]
    rose = ["%s: %d, baseline %d" % (rel, n, baseline.get(rel, 0)) for rel, n in found.items() if n > baseline.get(rel, 0)]
    fell = ["%s: %d, baseline %d" % (rel, found.get(rel, 0), n) for rel, n in baseline.items() if found.get(rel, 0) < n]
    assert not rose, ("a direct write to a store outside rigcore.common.filestore (use filestore.atomic_write / "
                      "write_json / update_json / append_jsonl):\n  " + "\n  ".join(rose))
    assert not fell, ("fewer direct writes than the baseline - lower tests/persisted-writes-ratchet.json "
                      "(PERSISTED_WRITES_RATCHET_WRITE=1):\n  " + "\n  ".join(fell))


def test_strict_every_counted_site_is_an_exception_with_its_reason():
    """Step 11: the guard is strict - a direct write is allowed only in `filestore` (OWNERS) or in a file the baseline names WITH a reason.
    A rig file's reason says why it may not use filestore (a stream, a create-only open, a tool that must run without the shared libraries,
    code in a sandbox with no filestore); a core file's names the core task that moves it. No reason, no exception."""
    with open(BASELINE, encoding="utf-8") as handle:
        data = json.load(handle)
    files, why = data["files"], data.get("why") or {}
    assert data["total"] == sum(files.values())
    assert sorted(k for k in files if not str(why.get(k, "")).strip()) == [], "a counted file without a reason in `why`"
    assert sorted(k for k in why if k not in files) == [], "a reason for a file that is no longer counted"
    core = [k for k in files if k.startswith("core/") and "free-llm-core-2026-11-10-the-core-tools-write-through-filestore" not in why[k]
            and "the core's copy" not in why[k]]
    assert core == [], "a core site waits for the core task (or is the core's copy of a rig exception), and says so"


def _count(source):
    return _writes(ast.parse(source), source.splitlines())


def test_a_kernel_control_file_is_not_a_store_but_a_real_store_still_counts():
    """cgroup/sysfs/procfs files take the bytes whole and cannot be renamed onto: a literal /sys or /proc path, or the mark on the
    call's line, leaves the count. A store path, a path under a similar name, or the mark on another line does not."""
    assert _count('open("/sys/fs/cgroup/x/memory.max", "w")') == 0
    assert _count('open("/proc/sys/vm/drop_caches", "w")') == 0
    assert _count('open(os.path.join(cg, name), "w")  # kernel-interface: cgroup control file') == 0
    assert _count('open("/var/lib/rig/state.json", "w")') == 1
    assert _count('open("/etc/sys/x", "w")') == 1
    assert _count('open(os.path.join(cg, name), "w")') == 1
    assert _count('# kernel-interface: elsewhere\nopen(path, "w")') == 1
