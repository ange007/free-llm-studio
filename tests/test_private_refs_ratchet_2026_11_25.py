"""Private references in rig/, devtools-stacks/ and tests/ can only fall (2026-11-25, public-release plan).

`rig/publish-audit.py` has the one table of private-reference patterns (this network's addresses, container ids, `pct` calls, hypervisor
paths, operator mails, room uuids, mDNS names), each with its verifier. This RATCHET imports that table (no second copy) and counts the hits per
tracked file and per kind over `rig/`, `devtools-stacks/` and `tests/`. `tests/private-refs-ratchet-2026-11-25.json` holds the counts of
the day it was written. The test fails when a count rises, or when a file that matched nothing starts to match. A count that falls is
fine; lower the baseline so the gain cannot be lost again:

    python3 tests/test_private_refs_ratchet_2026_11_25.py --update      (or: PRIVATE_REFS_RATCHET_UPDATE=1 python3 -m pytest <this file>)

The way down is per directory, each its own task (rig: host names come from rigconf, not literals; tests: documentation addresses such as
192.0.2.x and placeholder ids). Excluded from the count: this baseline and the audit's own pattern files (they hold the patterns and their fixtures).
"""
# slot-test: reads every tracked file of rig/, devtools-stacks/ and tests/
import importlib.util
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BASELINE = os.path.join(HERE, "private-refs-ratchet-2026-11-25.json")
SCOPE = ("rig", "devtools-stacks", "tests")
EXCLUDED = {"tests/private-refs-ratchet-2026-11-25.json", "rig/publish-audit.py", "rig/publish-audit.sh"}
MAX_BYTES = 2_000_000


def _audit():
    path = os.path.join(ROOT, "rig", "publish-audit.py")
    spec = importlib.util.spec_from_file_location("publish_audit_for_ratchet", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _tracked(root):
    done = subprocess.run(["git", "ls-files", "-z", "--"] + list(SCOPE), cwd=root, capture_output=True, check=True)
    return sorted(p for p in done.stdout.decode("utf-8").split("\0") if p)


def counts(root=ROOT):
    """{file: {kind: hits}} for the tracked files that match at least one private-reference pattern."""
    audit = _audit()
    out = {}
    for rel in _tracked(root):
        if rel in EXCLUDED or rel.endswith(audit.SKIP_SUFFIX):
            continue
        path = os.path.join(root, rel)
        try:
            if not os.path.isfile(path) or os.path.getsize(path) > MAX_BYTES:
                continue
            with open(path, encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except OSError:
            continue
        found = {}
        for _rel, _number, label, _masked in audit.scan_text(rel, text, audit.PRIVATE):
            found[label] = found.get(label, 0) + 1
        if found:
            out[rel] = found
    return out


def compare(base, now):
    """The files and kinds whose count rose; a clean file that starts to match has a baseline of 0."""
    rose = []
    for rel in sorted(now):
        for label in sorted(now[rel]):
            was = base.get(rel, {}).get(label, 0)
            if now[rel][label] > was:
                rose.append("%s: %s %d (baseline %d)" % (rel, label, now[rel][label], was))
    return rose


def _load():
    with open(BASELINE, encoding="utf-8") as handle:
        return json.load(handle)


def _write(data):
    with open(BASELINE, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=1, sort_keys=True, ensure_ascii=False)
        handle.write("\n")


def totals(data):
    out = {scope: 0 for scope in SCOPE}
    for rel, kinds in data.items():
        out[rel.split("/", 1)[0]] += sum(kinds.values())
    return out


def test_private_references_in_rig_devtools_stacks_and_tests_do_not_rise():
    now = counts()
    if os.environ.get("PRIVATE_REFS_RATCHET_UPDATE"):
        _write(now)
        return
    rose = compare(_load(), now)
    assert not rose, ("private references rose (or a clean file started to match); use a documentation address (192.0.2.x) or a placeholder id, "
                      "read hosts from rigconf, do not raise the baseline: " + "; ".join(rose[:15]))


def _repo(tmp_path, body):
    repo = tmp_path / "repo"
    (repo / "rig").mkdir(parents=True)
    (repo / "rig" / "tool.sh").write_text(body, encoding="utf-8")
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
    for args in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@example.org", "commit", "-qm", "x"]):
        subprocess.run(["git", "-C", str(repo)] + args, check=True, capture_output=True, env=env)
    return repo


def test_a_fixture_that_adds_one_lan_address_fails_and_a_documentation_address_does_not(tmp_path):
    lan = ".".join(["192", "168", "7", "9"])                  # built at run time: this file stays clean for the audit
    clean = _repo(tmp_path, "echo hello\n")
    assert counts(str(clean)) == {} and compare({}, counts(str(clean))) == []
    dirty = tmp_path / "dirty"
    dirty.mkdir()
    one = _repo(dirty, "echo hello\ncurl http://%s/\n" % lan)
    now = counts(str(one))
    assert now == {"rig/tool.sh": {"this network": 1}}
    assert compare({}, now) == ["rig/tool.sh: this network 1 (baseline 0)"]          # a clean file starts to match
    assert compare({"rig/tool.sh": {"this network": 1}}, now) == []                    # as recorded: passes
    two = dict(now, **{"rig/tool.sh": {"this network": 2}})
    assert compare({"rig/tool.sh": {"this network": 1}}, two)                          # one more: fails
    doc = tmp_path / "doc"
    doc.mkdir()
    assert counts(str(_repo(doc, "curl http://192.0.2.9/\n"))) == {}


def test_the_baseline_is_the_audits_table_and_covers_the_three_directories():
    base = _load()
    assert set(totals(base)) == set(SCOPE)
    assert all(n > 0 for kinds in base.values() for n in kinds.values())
    assert not (set(base) & EXCLUDED)


if __name__ == "__main__":
    if "--update" in sys.argv[1:]:
        fresh = counts()
        _write(fresh)
        print("baseline written:", totals(fresh), "files:", len(fresh))
    else:
        print(__doc__)
