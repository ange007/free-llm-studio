"""Guard: the panel reads a store through the store's owner, not by opening and parsing it itself.

docs/TASKS/proposed/rig-core-2026-10-07-every-store-gets-one-entry-and-exit-point.md, step 10. `review-server` and the
`rigcore/panel/*` modules used to carry about 170 private reads (`open(`, `json.load`, `yaml.safe_load`, `os.listdir`): six walks of
`*.goal.json`, four of `state.json`, a dozen of the gateway mirror, each with its own failure default. A reader that parses a store
its own way is a panel that can disagree with the bridge. Now a store is read by `filestore` (`read_json`, `read_status`,
`read_text`, `names`, `iter_json`), `rigcore.panel.stores`, or the owner module (`records`, `taskfile`, `envfile`, `settings`).

A RATCHET like `test_persisted_writes_ratchet`: `tests/persisted-reads-ratchet.json` holds, per file, how many direct reads it still
makes. The test fails when a count rises, when a file with a count appears that is not in the baseline, and when a count FALLS
without the baseline being lowered. What is left counted is not a store: a response body (`json.load(response)`) or a directory
walk of a git tree. Regenerate after fixing a file: `PERSISTED_READS_RATCHET_WRITE=1 pytest tests/test_persisted_reads_ratchet.py`.

Scope: `devtools-stacks/host-scripts/review-server` and `devtools-stacks/rig-core/rigcore/panel/**`. The owner modules are not scanned.
"""
# slot-test: reads every source file
import ast
import json
import os

import conftest
from test_persisted_writes_ratchet import MODE_RE, SKIP_DIRS, WRITE_FLAGS, _dotted, _is_python, _mode_of

BASELINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "persisted-reads-ratchet.json")
TARGETS = ("devtools-stacks/host-scripts/review-server", "devtools-stacks/rig-core/rigcore/panel")
OWNER_ALIASES = {"_fs", "fs", "filestore", "_taskfile", "taskfile", "envfile", "_settings"}   # `_fs.read_text` is the owner's call


def _reads(tree):
    """How many direct reads of a file or a directory the module makes."""
    count = 0
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = _dotted(node.func)
        tail = name.rsplit(".", 1)[-1]
        if name in ("open", "io.open", "codecs.open") or (tail == "open" and name.startswith("Path")):
            mode = _mode_of(node, 1)
            if mode is None or (isinstance(mode, ast.Constant) and isinstance(mode.value, str)
                                and MODE_RE.fullmatch(mode.value) and not WRITE_FLAGS & set(mode.value)):
                count += 1
        elif name in ("json.load", "yaml.safe_load", "yaml.load", "os.listdir", "os.scandir", "glob.glob", "glob.iglob"):
            count += 1
        elif tail in ("read_text", "read_bytes") and "." in name and name.split(".")[0] not in OWNER_ALIASES:
            count += 1
    return count


def _files(base):
    if os.path.isfile(base):
        return [base]
    out = []
    for folder, dirs, names in os.walk(base):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        out += [os.path.join(folder, name) for name in sorted(names)]
    return out


def scan(root=None):
    """`{file: direct reads}` under `root` (the repo by default; a checkout of an older commit for a before-and-after count)."""
    root = root or conftest.REPO_ROOT
    found = {}
    for target in TARGETS:
        for path in _files(os.path.join(root, *target.split("/"))):
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            if not _is_python(path):
                continue
            try:
                with open(path, encoding="utf-8") as handle:
                    tree = ast.parse(handle.read(), filename=rel)
            except (OSError, SyntaxError, ValueError):
                continue
            n = _reads(tree)
            if n:
                found[rel] = n
    return found


def test_panel_reads_only_go_down():
    found = scan()
    if os.environ.get("PERSISTED_READS_RATCHET_WRITE"):
        with open(BASELINE, "w", encoding="utf-8") as handle:
            json.dump({"total": sum(found.values()), "files": found}, handle, indent=0, sort_keys=True)
            handle.write("\n")
    with open(BASELINE, encoding="utf-8") as handle:
        baseline = json.load(handle)["files"]
    rose = ["%s: %d, baseline %d" % (rel, n, baseline.get(rel, 0)) for rel, n in found.items() if n > baseline.get(rel, 0)]
    fell = ["%s: %d, baseline %d" % (rel, found.get(rel, 0), n) for rel, n in baseline.items() if found.get(rel, 0) < n]
    assert not rose, ("a direct read of a store in the panel (use filestore.read_json / read_status / read_text / names / iter_json, "
                      "rigcore.panel.stores, or the store's owner module):\n  " + "\n  ".join(rose))
    assert not fell, ("fewer direct reads than the baseline - lower tests/persisted-reads-ratchet.json "
                      "(PERSISTED_READS_RATCHET_WRITE=1):\n  " + "\n  ".join(fell))
