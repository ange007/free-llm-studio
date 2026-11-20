"""Every setting that can run in shadow has a row in the operator handbook's shadow register (docs/OPERATOR.md section 8).

Owner, 2026-10-27: "are all these mechanisms described for future agents?" - they were scattered over a 2,800-line handbook, two had no line at
all, and one decision date had passed unnoticed. The register is the one list; this test keeps a new shadow from skipping it."""
import glob
import os
import re

import conftest  # noqa: F401 - puts rigcore on the path

import rigcore.common.settings as registry

OPERATOR = os.path.join(conftest.REPO_ROOT, "docs", "OPERATOR.md")


def _register():
    text = open(OPERATOR, encoding="utf-8").read()
    start = text.index("## 8. Shadow modes and pending switches")
    return text[start:]


def test_every_setting_with_a_shadow_option_has_a_row_in_the_register():
    register = _register()
    shadowed = [s.key for s in registry.SETTINGS if "shadow" in (getattr(s, "options", None) or ())]
    assert shadowed, "the registry has settings with a shadow option (consumer_checks, tasks.queue_check)"
    missing = [key for key in shadowed if not re.search(r"^\| `%s` \|" % re.escape(key), register, re.M)]
    assert not missing, "add a row to docs/OPERATOR.md section 8 for: %s" % ", ".join(missing)


def _policy_shadows():
    """The policy keys whose reader has a shadow state, found in the core's readers (`core/litellm`), not listed here:
    a module with `INFO = "<key>"` and a `STATES = ("shadow", "apply")` word list (`room_start`, 2026-11-20: a block with no `shadow` option in the settings registry),
    a `<NAME>_MODES = (..., "shadow", ...)` list (`outcome_rank`), a backticked `*_shadow` policy key (`measured_rating_shadow`)."""
    found = {}
    for path in glob.glob(os.path.join(conftest.REPO_ROOT, "core", "litellm", "**", "*.py"), recursive=True):
        text = open(path, encoding="utf-8").read()
        where = os.path.relpath(path, conftest.REPO_ROOT)
        info = re.search(r'^INFO = "(\w+)"', text, re.M)
        if info and re.search(r'^STATES = \("shadow", "apply"\)', text, re.M):
            found[info.group(1)] = where
        for name in re.findall(r'^([A-Z][A-Z_]*)_MODES = \([^)]*"shadow"[^)]*\)', text, re.M):
            found[name.lower()] = where
        for key in re.findall(r"`([a-z][a-z_]*_shadow)`", text):
            found[key] = where
    return found


def test_every_policy_key_with_a_shadow_state_has_a_row_in_the_register():
    register, found = _register(), _policy_shadows()
    assert {"room_start", "outcome_rank", "measured_rating_shadow"} <= set(found), "the finder lost a known policy shadow: %s" % sorted(found)
    missing = ["%s (%s)" % (key, where) for key, where in sorted(found.items()) if not re.search(r"^\| `%s`[^|]*\|" % re.escape(key), register, re.M)]
    assert not missing, "add a row to docs/OPERATOR.md section 8 (Switched when it is removed) for the policy key: %s" % ", ".join(missing)


def test_every_row_says_when_it_is_decided():
    rows = [line for line in _register().split("Switched (kept for the record)")[0].splitlines() if line.startswith("| `")]
    assert rows
    for row in rows:
        cells = [cell.strip() for cell in row.strip().strip("|").split("|")]
        assert len(cells) == 8 and cells[-1], "a register row has 8 cells and a decide date or rule: %s" % row[:80]
