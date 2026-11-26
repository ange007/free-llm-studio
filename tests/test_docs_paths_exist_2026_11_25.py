"""Every repository path the operator docs name exists (task rig-release-2026-11-25-docs-name-only-existing-paths).

Backticked paths that start with a top-level directory of the repository are extracted from the operator
docs and the READMEs, and each must exist in the working tree. A trailing `:<line>` or `::<test>` is
dropped first; paths with a glob, placeholder or shell character are patterns, not files, and are skipped.
"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOP = ("rig", "tests", "docs", "devtools-stacks", "core")
DOCS = (
    "docs/OPERATOR.md",
    "SETUP-NEW-RIG.md",
    "SETUP-NEW-RIG.uk.md",
    "SETUP-CORE.md",
    "README.md",
    "README.uk.md",
)
# Files created at run time (not in the repository) that a doc may name. Keep this short.
RUNTIME_CREATED = {
    # "docs/example/runtime-file": "created by <tool> on first run",
}

_PATH = re.compile(r"`((?:%s)/[^`\s]*)`" % "|".join(TOP))


def _named_paths(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        for no, line in enumerate(fh, 1):
            for m in _PATH.finditer(line):
                p = re.split(r"::|:\d", m.group(1))[0].rstrip(".,;)")
                if any(c in p for c in "*<>{}$|"):
                    continue
                yield no, p


def test_every_path_the_docs_name_exists():
    dead = []
    for rel in DOCS:
        for no, p in _named_paths(rel):
            if p in RUNTIME_CREATED:
                continue
            if not os.path.exists(os.path.join(ROOT, p)):
                dead.append("%s:%d: %s" % (rel, no, p))
    assert not dead, "docs name paths that do not exist:\n" + "\n".join(dead)
