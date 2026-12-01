"""The contract has one level number and one table (design 2026-10-25-self-update-from-release-tags, s1).

docs/contract.md section 0 names the level and the `version` of every file in it. Each producer's own constant must equal the table, and
so must every consumer that checks it: the usage.json v1/v2 disagreement between the rig's and the core's copy was exactly a doc that
nobody compared with the code. Pure file reads.
"""
import os
import re

import conftest

ROOT = conftest.REPO_ROOT


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


def _table(text):
    """Section 0's rows -> {file: (version, [source path, ...])}; a source is a backticked path in the producer or consumer cell."""
    block = text.split("## 0. The contract level", 1)[1].split("\n## ", 1)[0]
    rows = {}
    for line in block.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 4 and re.fullmatch(r"\d+", cells[1]):
            rows[cells[0].replace("`", "")] = (int(cells[1]), re.findall(r"`([\w./-]+/[\w./-]+)`", cells[2] + " " + cells[3]))
    return rows


# the constant each source file states, by path: the first number a producer or a consumer writes after the name
CONSTANT = {
    "core/litellm/model-usage-json": r"^CONTRACT_VERSION = (\d+)",
    "devtools-stacks/host-scripts/litellm-usage-push": r"^CONTRACT_VERSION=(\d+)",
    "core/litellm/model-guard": r'^        "version": (\d+),',
    "devtools-stacks/rig-core/rigcore/audit/config.py": r"^CONTRACT_VERSION = (\d+)",
    "core/litellm/model-health": r"^VERSION = (\d+)",
    "core/litellm/model-watch": r"^REPORT_VERSION = (\d+)",
    "devtools-stacks/host-scripts/model-watch-notify": r"^CONTRACT_VERSION = (\d+)",
}
EXTRA = {("model-watch report", "devtools-stacks/host-scripts/litellm-usage-push"): r"^REPORT_CONTRACT_VERSION=(\d+)"}


def _constant(path, pattern):
    found = re.findall(pattern, _read(path), re.M)
    assert found, "%s states no constant like %s" % (path, pattern)
    return int(found[0])


def test_the_table_names_every_file_of_the_contract_with_a_version():
    rows = _table(_read("docs/contract.md"))
    assert {k: v[0] for k, v in rows.items()} == {"usage.json": 2, "guard.json": 1, "health.json": 2, "model-watch report": 2}


def test_every_producer_and_consumer_states_the_version_the_table_does():
    rows = _table(_read("docs/contract.md"))
    checked = 0
    for name, (version, sources) in rows.items():
        assert sources or name == "health.json", name
        for path in sources:
            pattern = CONSTANT[path]
            if name == "model-watch report" and path.endswith("litellm-usage-push"):
                pattern = EXTRA[(name, path)]
            assert _constant(path, pattern) == version, "%s: %s says another version than docs/contract.md section 0" % (name, path)
            checked += 1
    assert checked == 8


def test_the_manifest_carries_the_level_and_the_doc_says_the_same_level():
    manifest = _read("release.toml")
    level = int(re.search(r"^contract\s*=\s*(\d+)", manifest, re.M).group(1))
    assert re.search(r"\*\*level %d\*\*" % level, _read("docs/contract.md"))


def test_the_cores_copy_states_the_same_usage_version_once_the_pin_carries_the_table():
    core = _read("core/docs/contract.md")
    if "## 0. The contract level" not in core:
        import pytest
        pytest.skip("the pinned core has no level table yet: task free-llm-core-2026-10-26-contract-md-carries-the-level-table")
    # The core states its own side: the same files and versions, its sources core-relative (`litellm/...`); the rig's table adds the `core/`
    # prefix and the rig's own readers, which the core cannot name.
    ours, theirs = _table(_read("docs/contract.md")), _table(core)
    assert set(theirs) == set(ours), (sorted(theirs), sorted(ours))
    for name, (version, sources) in theirs.items():
        assert version == ours[name][0], (name, version, ours[name][0])
        assert {"core/" + s for s in sources} <= set(ours[name][1]), (name, sources, ours[name][1])
