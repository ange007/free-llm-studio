"""The ratchet on what the core-bound gateway files still say about this rig.

docs/research/2026-10-18-core-as-a-dependency-design.md (section 6, W0). The gateway files listed in
`rig/core-bound.txt` move to `free-llm`, and the core's CI refuses a key, a private address, a private
path, a project name, a call to `rig-notify` and a citation of a rig task id. Those greps are data in
`rig/core-greps`; this test counts every pattern in every core-bound file and compares the counts with
`tests/core-greps-ratchet.json`:

  * a count that RISES, in any file, fails: no new rig-only coupling in a file that is meant to leave;
  * a count that falls passes. Lower the baseline in the commit that lowered the count:
    `python3 tests/test_core_greps.py --update` (it refuses to raise anything);
  * a path in `rig/core-bound.txt` that does not exist fails, so the list cannot go stale;
  * a file added to the list, or a pattern added to `rig/core-greps`, starts at zero and so cannot arrive
    with matches in it. To baseline a new pattern for the first time: `--init` (writes the counts as they are).

The target of step 1a is every count at zero; the baseline then holds `{}`.
"""
# slot-test: reads every source file
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(HERE)
BOUND = os.path.join(REPO_ROOT, "rig", "core-bound.txt")
GREPS = os.path.join(REPO_ROOT, "rig", "core-greps")
BASELINE = os.path.join(HERE, "core-greps-ratchet.json")

# The checks the design names. Removing one of them from rig/core-greps is not a way to lower a count.
REQUIRED = ("key-shape", "private-address", "private-path", "rig-notify", "on-failure-hook", "task-id")

WHY = ("docs/research/2026-10-18-core-as-a-dependency-design.md W0: matches of each pattern of rig/core-greps in each "
       "file of rig/core-bound.txt (files and patterns with no match are not listed). A count may only fall: lower it "
       "in the commit that removes a match (python3 tests/test_core_greps.py --update), never raise it.")


def _lines(path):
    with io.open(path, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if line and not line.startswith("#"):
                yield line


def bound_files():
    return list(_lines(BOUND))


def patterns():
    """`{name: compiled regex}` from rig/core-greps: `<name> <regex>` per line, the regex being the rest of it."""
    found = {}
    for line in _lines(GREPS):
        name, _, regex = line.partition(" ")
        regex = regex.strip()
        assert regex and name not in found, "rig/core-greps: bad or repeated line %r" % line
        found[name] = re.compile(regex)
    return found


def measure():
    """`{pattern: {file: matches}}`, only for the non-zero ones. A listed file that is missing counts as nothing."""
    compiled = patterns()
    counts = {name: {} for name in compiled}
    for rel in bound_files():
        path = os.path.join(REPO_ROOT, *rel.split("/"))
        if not os.path.isfile(path):
            continue
        with io.open(path, encoding="utf-8", errors="replace", newline="") as fh:
            text = fh.read()
        for name, regex in compiled.items():
            n = sum(1 for _ in regex.finditer(text))
            if n:
                counts[name][rel] = n
    return counts


def load_baseline():
    with io.open(BASELINE, encoding="utf-8") as fh:
        return json.load(fh).get("counts", {})


def risen(now, baseline):
    """The `(pattern, file, was, now)` rows where a count is higher than its baseline (absent = 0)."""
    rows = []
    for name, per_file in now.items():
        for rel, n in per_file.items():
            was = baseline.get(name, {}).get(rel, 0)
            if n > was:
                rows.append((name, rel, was, n))
    return sorted(rows)


def write_baseline(counts):
    body = {"why": WHY, "counts": {name: dict(sorted(per.items())) for name, per in sorted(counts.items()) if per}}
    with io.open(BASELINE, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(body, indent=1, ensure_ascii=False, sort_keys=True) + "\n")


def totals(counts):
    return {name: (sum(per.values()), len(per)) for name, per in sorted(counts.items())}


def test_every_path_in_the_core_bound_list_exists():
    files = bound_files()
    assert len(files) == len(set(files)), "rig/core-bound.txt names a path twice"
    missing = [rel for rel in files if not os.path.isfile(os.path.join(REPO_ROOT, *rel.split("/")))]
    assert not missing, ("rig/core-bound.txt names files that are not there (renamed, deleted, or moved into the core: "
                         "remove the line in the same commit): %s" % ", ".join(missing))


def test_the_greps_the_design_names_are_all_there():
    names = set(patterns())
    assert not [n for n in REQUIRED if n not in names], "rig/core-greps lost a pattern the design names: %s" % (
        [n for n in REQUIRED if n not in names],)


def test_a_core_bound_file_gains_no_new_rig_coupling():
    rows = risen(measure(), load_baseline())
    assert not rows, (
        "core-bound files say more about this rig than the baseline (tests/core-greps-ratchet.json) allows. "
        "A file that moves to the core must not name rig-notify, a private path or address, a project of ours or a "
        "task id; say it in words, or take the value from a setting (hooks.env, see the design). Rises:\n%s" % "\n".join(
            "  %-16s %s: %d -> %d" % row for row in rows))


def test_the_baseline_names_only_listed_files_and_known_patterns():
    base = load_baseline()
    files, names = set(bound_files()), set(patterns())
    stale = sorted("%s %s" % (name, rel) for name, per in base.items() for rel in per if name not in names or rel not in files)
    assert not stale, ("tests/core-greps-ratchet.json holds counts for a pattern or a file that is no longer listed "
                       "(python3 tests/test_core_greps.py --update): %s" % ", ".join(stale))


def test_an_equal_or_lower_count_passes():
    base = {"p": {"a": 3, "b": 1}}
    assert risen({"p": {"a": 3}}, base) == [] and risen({"p": {"a": 2, "b": 1}}, base) == []
    assert risen({"p": {"a": 4}}, base) == [("p", "a", 3, 4)]
    assert risen({"q": {"a": 1}}, base) == [("q", "a", 0, 1)] and risen({"p": {"c": 1}}, base) == [("p", "c", 0, 1)]


def main(argv):
    now = measure()
    for name, (matches, files) in totals(now).items():
        print("%-16s %4d matches in %2d files" % (name, matches, files))
    if "--print" in argv:
        return 0
    if "--init" in argv:
        write_baseline(now)
        print("baseline written: %s" % BASELINE)
        return 0
    if "--update" in argv:
        rows = risen(now, load_baseline())
        if rows:
            print("refusing to raise a count:")
            for row in rows:
                print("  %-16s %s: %d -> %d" % row)
            return 1
        write_baseline(now)
        print("baseline lowered: %s" % BASELINE)
        return 0
    print("usage: test_core_greps.py --print | --update | --init")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
