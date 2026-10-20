"""The consumers sentence a library room reads follows the rig setting `consumer_checks` (off | shadow | on), and one rule says what a library room is."""
import importlib
import io
import os

import conftest

DS = os.path.join(conftest.REPO_ROOT, "devtools-stacks")


# Other tests purge `rigcore.*` from sys.modules, so every module is looked up when it is used, never bound at import.
def _mod(name):
    return importlib.import_module("rigcore." + name)


def _set(monkeypatch, value):
    settings = _mod("common.settings")
    real = settings.get
    monkeypatch.setattr(settings, "get", lambda key, project=None: value if key == "consumer_checks" else real(key, project))


def test_the_setting_is_a_registered_choice_defaulting_to_off():
    item = _mod("common.settings").BY_KEY["consumer_checks"]
    assert item.default == "off" and item.options == ("off", "shadow", "on")
    for lang in ("en", "uk"):
        text = io.open(os.path.join(DS, "rig-core", "rigcore", "i18n", lang + ".json"), encoding="utf-8").read()
        for part in ("label", "hint", "choice.off", "choice.shadow", "choice.on"):
            assert "common.settings.consumer_checks." + part in text, (lang, part)


def test_off_and_shadow_say_the_rig_does_not_run_the_consumers_and_only_on_says_the_gate_does(monkeypatch):
    prompts = _mod("common.prompts")
    for value in ("off", "shadow", "bogus"):
        _set(monkeypatch, value)
        assert prompts.consumers_rule() == prompts.CONSUMERS_RULE_PENDING
        assert "does not run them yet" in prompts.consumers_rule()
        assert "name which importing projects" in prompts.consumers_rule()
    _set(monkeypatch, "on")
    assert prompts.consumers_rule() == prompts.CONSUMERS_RULE_GATED
    assert "proves this change" in prompts.consumers_rule()


def test_the_reviewer_may_raise_a_visible_break_of_an_importing_project_but_asks_for_no_suite(monkeypatch):
    prompts, brief = _mod("common.prompts"), _mod("review.brief")
    _set(monkeypatch, "off")
    text = brief.build("master", "task/x", ["libs/@foundation"], "it works", "green")
    assert prompts.CONSUMERS_RULE_PENDING in text and "MAY raise a finding" in text
    assert "does not name the importing projects" in text and "Do not ask the room to run their suites" in text
    _set(monkeypatch, "on")
    text = brief.build("master", "task/x", ["libs/@foundation"], "it works", "green")
    assert prompts.CONSUMERS_RULE_GATED in text and "Do not ask for their suites to be run." in text and "MAY raise" not in text


def test_one_predicate_says_what_a_library_room_is(monkeypatch):
    prompts, brief, checkplan = _mod("common.prompts"), _mod("review.brief"), _mod("common.checkplan")
    assert checkplan.is_library_room("libs/@foundation") and checkplan.is_library_room("components/pie-js", "lib")
    assert not checkplan.is_library_room("kontrl") and not checkplan.is_library_room("components/pie-js", "app")
    # the reviewer's brief and the worker's task block agree on a mixed tree: the main project decides
    _set(monkeypatch, "off")
    rule = prompts.CONSUMERS_RULE_PENDING
    assert rule not in brief.build("master", "task/x", ["kontrl", "libs/@foundation"], "it works", "green")
    assert rule in brief.build("master", "task/x", ["libs/@foundation", "kontrl"], "it works", "green")
    assert rule not in brief.build("master", "task/x", ["libs/@foundation"], "it works", "green", tools="app")
