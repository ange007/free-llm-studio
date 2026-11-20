"""Rig code names no project of the owner (2026-11-20, owner: free-llm and free-llm-studio are published for people whose projects are not ours).

A project is found by what is in it (`.freellm/toolchain`, its files, `.freellm/branch`), never by its name or by the directory it stands in. This RATCHET
scans the rig's code - `devtools-stacks/rig-core`, `devtools-stacks/host-scripts`, `devtools-stacks/app-host-scripts`, `rig/` (tracked text files; not tests, docs, task
files, `attic`, `applied`) - for the owner's project names and for the project-path prefixes `libs/` and `components/`, and counts per file and word how
often each occurs. `tests/owner-project-names-ratchet.json` holds what is still there. The test fails when a count rises, when a file with a hit appears
that is not in the baseline, and when a count FALLS without the baseline being lowered (so it only shrinks). Regenerate after removing hits:
`python3 tests/test_no_owner_project_names_in_rig_code_2026_11_20.py --write`.

The deny list is small and explicit (the projects the rig's own fixtures and examples are made of). A new one is added here with a regenerated baseline;
a new hit in rig code is removed by reading the fact from the project (`packspec`, `basebranch`, a setting), not by adding it to the baseline.
"""
# slot-test: reads every source file
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASELINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "owner-project-names-ratchet.json")
SCOPE = ("devtools-stacks/rig-core", "devtools-stacks/host-scripts", "devtools-stacks/app-host-scripts", "rig")
SKIP = ("/tests/", "/attic/", "/applied/", "/__pycache__/", ".bak", "/docs/")
WORDS = {
    "libs/": r"(?<![\w.-])libs/",
    "components/": r"(?<![\w.-])components/",
    "kontrl": r"(?<![\w-])kontrl(?![\w])",
    "vicus": r"(?<![\w-])vicus(?![\w])",
    "pie-js": r"(?<![\w-])pie-js(?![\w])",
    "vue-block-builder": r"vue-block-builder",
}
TEXT = (".py", ".sh", ".json", ".js", ".html", ".css", ".toml", ".service", ".timer", ".md", ".txt", ".conf", ".example", ".yaml", ".yml", "")


def _files():
    done = subprocess.run(["git", "ls-files", "-z", "--"] + list(SCOPE), cwd=ROOT, capture_output=True, check=True)
    for rel in sorted(p for p in done.stdout.decode("utf-8").split("\0") if p):
        if any(mark in "/" + rel for mark in SKIP) or os.path.splitext(rel)[1] not in TEXT:
            continue
        yield rel


def counts():
    """{file: {word: how often}} of the deny list in the rig's code."""
    out = {}
    for rel in _files():
        try:
            with open(os.path.join(ROOT, rel), encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except OSError:
            continue
        found = {word: len(re.findall(pattern, text)) for word, pattern in WORDS.items()}
        found = {word: n for word, n in found.items() if n}
        if found:
            out[rel] = found
    return out


def test_rig_code_names_no_project_of_the_owner_and_the_baseline_only_shrinks():
    with open(BASELINE, encoding="utf-8") as handle:
        base = json.load(handle)
    now = counts()
    rose, fell = [], []
    for rel in sorted(set(now) | set(base)):
        for word in sorted(set(now.get(rel, {})) | set(base.get(rel, {}))):
            have, was = now.get(rel, {}).get(word, 0), base.get(rel, {}).get(word, 0)
            if have > was:
                rose.append("%s: %r %d (baseline %d)" % (rel, word, have, was))
            elif have < was:
                fell.append("%s: %r %d (baseline %d)" % (rel, word, have, was))
    assert not rose, ("rig code names a project of the owner or a project-path prefix: read it from the project instead (packspec, basebranch, a setting): "
                      + "; ".join(rose[:12]))
    assert not fell, ("a hit is gone: lower the baseline (python3 tests/test_no_owner_project_names_in_rig_code_2026_11_20.py --write): " + "; ".join(fell[:12]))


def test_the_deny_list_finds_what_it_names():
    probe = "x = 'components/a' ; y = 'libs/b'; z = 'pie-js kontrl vicus vue-block-builder'; ok = 'mylibs/c lib/d mykontrl'"
    got = {word: len(re.findall(pattern, probe)) for word, pattern in WORDS.items()}
    assert got == {"libs/": 1, "components/": 1, "kontrl": 1, "vicus": 1, "pie-js": 1, "vue-block-builder": 1}


if __name__ == "__main__" and "--write" in sys.argv:
    with open(BASELINE, "w", encoding="utf-8") as handle:
        json.dump(counts(), handle, indent=1, sort_keys=True)
        handle.write("\n")
    print("wrote", BASELINE)
