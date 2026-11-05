"""The owner card of a tripped breaker ends its sentence whole (2026-11-05, efi).

The card read "...(af96b177f452), база стала червоною - нові паді": the reason was built whole and then cut to 200 characters by `panel.rooms` /
`state.model` (and to 300 by `policy.automerge_hold`) in the middle of a word. Now the hold text is built to fit `cause.WHY_SHOWN`: at most
`BREAKER_HOLD_NAMES` failure names that fit, then "and N more", else the count; the task is shortened at a word. The full list stays in the
notice and in the store (`breaker_listed`).
"""
import importlib

import pytest

import conftest  # noqa: F401

TASK = "efi-a11y-aria-on-wrapper-div-s2-text-native-control-aria-improvements"
PACK_SMOKE = "vue3 unit/build/pack-smoke.spec.ts > the tarball > holds the build and the three documents, nothing else"
BADGE = "vue3 unit/inputs/bootstrap-next-adapters.spec.ts > bootstrap-vue-next adapters > the checkbox group renders the option badge (html)"


def _m(name):
    return importlib.import_module("rigcore." + name)


def _trip(failures, task=TASK):
    return {"project": "components/vue-edit-form-inputs", "kind": "red", "task": task, "sha": "af96b177f4520000", "failures": failures}


@pytest.mark.parametrize("lang", ["en", "uk"])
def test_the_recorded_card_text_fits_and_names_no_half_failure(bridge, monkeypatch, lang):
    monkeypatch.setattr(_m("common.i18n"), "lang", lambda: lang)
    breaker, cause = _m("merge.breaker"), _m("common.cause")
    text = breaker.breaker_hold_text(_trip([PACK_SMOKE, BADGE, "a third one", "a fourth"]))
    assert len(text) <= cause.WHY_SHOWN
    assert TASK in text and "af96b177f452" in text
    assert text.endswith(("merge button)", "«злити»)")), "the sentence runs to its end: " + text
    # a failure name is either whole or absent
    for name in (PACK_SMOKE, BADGE):
        assert name in text or name[:30] not in text
    assert breaker.breaker_hold_text(_trip([])) and "{" not in breaker.breaker_hold_text(_trip([]))


def test_names_that_fit_are_listed_then_and_n_more(bridge, monkeypatch):
    monkeypatch.setattr(_m("common.i18n"), "lang", lambda: "en")
    breaker = _m("merge.breaker")
    text = breaker.breaker_hold_text(_trip(["alpha one", "beta two", "gamma three", "delta four"], task="short task"))
    assert "alpha one, beta two and 2 more" in text
    one = breaker.breaker_hold_text(_trip(["alpha one"], task="short task"))
    assert "new failures: alpha one;" in one and "more" not in one


def test_when_no_name_fits_the_count_is_said(bridge, monkeypatch):
    monkeypatch.setattr(_m("common.i18n"), "lang", lambda: "en")
    breaker, cause = _m("merge.breaker"), _m("common.cause")
    text = breaker.breaker_hold_text(_trip([PACK_SMOKE * 3, BADGE * 3]))
    assert "2 new failures" in text and PACK_SMOKE[:20] not in text and len(text) <= cause.WHY_SHOWN


def test_a_very_long_task_is_shortened_at_a_word(bridge, monkeypatch):
    monkeypatch.setattr(_m("common.i18n"), "lang", lambda: "en")
    breaker, cause = _m("merge.breaker"), _m("common.cause")
    task = " ".join("wordnumber%d" % i for i in range(40))
    text = breaker.breaker_hold_text(_trip(["x"], task=task))
    assert len(text) <= cause.WHY_SHOWN
    assert "…" in text and "wordnumber3" in text


def test_the_full_list_stays_in_the_store_and_the_notice(bridge, monkeypatch, tmp_path):
    monkeypatch.setattr(_m("common.i18n"), "lang", lambda: "en")
    said = []
    monkeypatch.setattr(_m("notify"), "say_all", said.append)
    breaker = _m("merge.breaker")
    folder = str(tmp_path)
    merge = {"cid": "af96b177", "task": TASK, "sha": "af96b177f452" + "0" * 28}
    assert breaker.breaker_trip("p", [merge], "red", [PACK_SMOKE, BADGE, "c", "d", "e", "f"], folder=folder)
    assert len(breaker.breaker_tripped(["p"], folder)["failures"]) == 6
    assert PACK_SMOKE in said[0] and "(+1)" in said[0]


def test_an_automerge_hold_reason_is_cut_at_a_word_not_in_one(bridge):
    policy, cause = _m("merge.policy"), _m("common.cause")
    row = {}
    why = " ".join("sentence%03d" % i for i in range(80))
    assert policy.automerge_hold(row, "k", "breaker", why)
    kept = row["automerge_blocked"]["why"]
    assert len(kept) <= cause.WHY_SHOWN and kept.endswith("…")
    assert kept[:-1].split()[-1].startswith("sentence") and len(kept[:-1].split()[-1]) == len("sentence000")
