"""rig-autodispatch writes its last decision as JSON beside its journal (`/var/lib/rig-autodispatch/last.json`), so the
panel's Now page (`GET /api/now`) can say why nothing moves without parsing the journal. Small on purpose: the first
refusal (as a code and the rig's own sentence), the lanes in use, and the pool with its held reasons grouped.
"""
import json
import os


def _last(ad):
    with open(ad.LAST, encoding="utf-8") as fh:
        return json.load(fh)


def test_the_first_refusal_is_the_decision_and_it_carries_a_code(autodispatch):
    ad = autodispatch
    ad.say_line("mode: on (the conf says on)")
    ad.say_line("refusing: every lane this may use is taken (3 of 2)")
    ad.say_line("refusing: a later refusal does not replace it")
    ad.write_last(0)
    got = _last(ad)
    assert (got["decision"], got["code"], got["mode"]) == ("refused", "lanes_full", "on")
    assert got["why"] == "every lane this may use is taken (3 of 2)" and got["rc"] == 0 and got["at"] > 0


def test_each_known_refusal_has_its_own_code_and_an_unknown_one_is_just_refused(autodispatch):
    codes = {}
    for text, code in (("the switch is off. Nothing else was read.", "switch_off"),
                       ("the failure breaker is tripped (since x)", "breaker"),
                       ("already opened 4 room(s) today (cap 4): a", "day_cap"),
                       ("this scheduler's last attempt failed 2 min ago", "cooloff"),
                       ("something odd nobody foresaw", "refused")):
        autodispatch._LAST.clear()
        autodispatch.say_line("refusing: " + text)
        codes[text] = autodispatch._LAST["code"]
        assert codes[text] == code, text


def test_idle_dry_and_dispatched_are_decisions_too(autodispatch):
    for line, decision in (("nothing to dispatch: every open task is held", "idle"),
                           ("DRY RUN: would dispatch a/b (high, x). Nothing was sent.", "dry"),
                           ("dispatched: room abcd1234 on a/b", "dispatched")):
        autodispatch._LAST.clear()
        autodispatch.say_line(line)
        assert autodispatch._LAST["decision"] == decision


def test_a_tick_that_refused_before_reading_the_pool_keeps_the_last_pool(autodispatch):
    ad = autodispatch
    ad._LAST.clear()
    ad._LAST.update(pool={"open": 40, "eligible": 2}, eligible=[{"project": "p", "task": "t"}],
                    held=[{"project": "p", "why": "busy", "count": 3, "tasks": []}])
    ad.write_last(0)
    first = _last(ad)
    ad._LAST.clear()
    ad.say_line("refusing: the failure breaker is tripped")
    ad.write_last(0)
    got = _last(ad)
    assert got["code"] == "breaker" and got["pool"] == first["pool"] and got["held"] == first["held"]
    assert got["pool_from"] == first["at"], "the page can say the pool is older than the decision"


def test_writing_it_never_fails_the_tick(autodispatch, tmp_path):
    ad = autodispatch
    blocker = tmp_path / "a-file"
    blocker.write_text("x")
    ad.STATE_DIR, ad.LAST = str(blocker / "sub"), str(blocker / "sub" / "last.json")
    ad.write_last(0)          # the directory cannot be made: no exception
    assert not os.path.exists(ad.LAST)
