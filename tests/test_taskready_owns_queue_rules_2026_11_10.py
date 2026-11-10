"""rig-tasks-2026-11-10-the-readiness-check-owns-acceptance-severity-and-length: `rigcore.common.taskready` decides, once, what a task needs for the queue beyond its paths and its
check: an `acceptance:` (`no_acceptance`), a known `severity:` (`bad_severity`) and a length under the setting `tasks.max_words` (`too_long`). The dispatcher's `judge_task` and the panel's
`taskedit` ask it (`queue_gaps`, `too_long`) and keep no second copy of a rule; the number is in the settings registry, not in the dispatcher's knobs."""
import json
import os
import re

import conftest

import rigcore.common.settings as settings
import rigcore.common.taskfile as taskfile
import rigcore.common.taskready as ready

PKG = os.path.join(conftest.RIGCORE_PKG_ROOT, "rigcore")


def _read(*parts):
    with open(os.path.join(PKG, *parts), encoding="utf-8") as handle:
        return handle.read()


def _codes(root, body="# T\n\nDo it.\n", **fields):
    base = [("id", "demo-1-t"), ("project", "demo")]
    base += [(name, value) for name, value in fields.items() if value is not None]
    text = taskfile.render_task(base, body)
    return [item["code"] for item in ready.check_ready(str(root), taskfile.parse(text)[0], taskfile.split(text)[1], split_above_h=6, max_words_setting=50)]


def test_a_task_with_a_check_and_no_acceptance_is_not_ready(tmp_path):
    assert "no_acceptance" in _codes(tmp_path, severity="major")
    assert "no_acceptance" not in _codes(tmp_path, severity="major", acceptance="tests/test_x.py::test_it passes")
    assert "no_acceptance" in _codes(tmp_path, severity="major", acceptance="   ")


def test_an_unknown_or_missing_severity_is_not_ready(tmp_path):
    assert "bad_severity" in _codes(tmp_path, acceptance="tests/test_x.py::test_it passes")
    assert "bad_severity" in _codes(tmp_path, severity="urgentish", acceptance="tests/test_x.py::test_it passes")
    assert "bad_severity" not in _codes(tmp_path, severity="major", acceptance="tests/test_x.py::test_it passes")
    assert "bad_severity" not in _codes(tmp_path, severity=taskfile.SEVERITIES[0], acceptance="tests/test_x.py::test_it passes")


def test_a_task_over_the_length_setting_is_too_long_and_a_short_one_is_not(tmp_path):
    ok = dict(severity="major", acceptance="tests/test_x.py::test_it passes")
    assert "too_long" in _codes(tmp_path, body="# T\n\n" + "word " * 80, **ok)
    assert "too_long" not in _codes(tmp_path, body="# T\n\n" + "word " * 20, **ok)
    assert ready.too_long(51, 50) and not ready.too_long(50, 50)
    assert _codes(tmp_path, body="# T\n\nshort\n", **ok) == []


def test_the_three_are_refusals_not_notes_and_have_words_in_both_languages():
    for code in ("no_acceptance", "bad_severity", "too_long"):
        assert code in ready.RULES and code not in ready.WARNINGS, code
        for language in ("en", "uk"):
            with open(os.path.join(PKG, "i18n", language + ".json"), encoding="utf-8") as handle:
                assert json.load(handle).get("panel.taskready." + code), (code, language)


def test_the_length_is_a_registered_setting_the_dispatcher_no_longer_keeps():
    entry = settings.BY_KEY[ready.WORDS_SETTING]
    assert entry.default == 6000 and ready.max_words() >= 1
    assert not re.search(r"^MAX_WORDS\b", _read("dispatcher", "knobs.py"), re.M), "the dispatcher's knob is gone: the registry owns the number"
    assert "MAX_WORDS" not in _read("dispatcher", "eligibility.py")
    for language in ("en", "uk"):
        with open(os.path.join(PKG, "i18n", language + ".json"), encoding="utf-8") as handle:
            names = json.load(handle)
        assert names.get("common.settings.tasks.max_words.label") and names.get("common.settings.tasks.max_words.hint"), language


def test_the_dispatcher_and_the_panel_take_the_rules_from_the_check():
    eligibility, edit = _read("dispatcher", "eligibility.py"), _read("panel", "taskedit.py")
    assert "_taskready.too_long(" in eligibility and "_taskready.queue_gaps(" in eligibility
    assert not re.search(r"_taskfile\.severity\(severity\)", eligibility), "judge_task keeps no severity rule of its own"
    assert 'not fields.get("acceptance")' not in eligibility
    assert "_taskready.queue_gaps(" in edit and 'str(changes.get("acceptance")' not in edit, "taskedit keeps no acceptance rule of its own"


def test_queue_gaps_names_what_the_front_matter_lacks_in_order():
    assert ready.queue_gaps({}) == ["no_acceptance", "bad_severity"]
    assert ready.queue_gaps({"acceptance": "x", "severity": "major"}) == []
    assert ready.queue_gaps({"acceptance": ["one", "two"], "severity": "nonsense"}) == ["bad_severity"]
