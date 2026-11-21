"""rig-sweep-2026-11-19: a room the canvas cannot delete is given up after a few tries.

`room-superseded-close` offered room 42180d83 for deletion twice an hour for a week (300 attempts, each answered with HTTP 500). `run_stale` now counts
the refusals of one room (`roomgc.DeleteRefused`: the panel failed and the room is not working), and after `rooms.stale_delete_tries` of the same cause at the
same record lists it once as undeletable, tells the owner once and stops offering it until its record changes. Other reasons to keep a room are not
counted. Tier 1, no network.
"""
import datetime

import pytest

import conftest
import rigcore.common.budgets as budgets
import rigcore.common.roomgc as roomgc
import rigcore.common.settings as settings
import rigcore.superseded as sup

NOW = 1_800_000_000.0
H = 24.0
TRIES = 3
BAD = "42180d83-7027-4380-89f1-4f87a09ea244"
OTHER = "0ther000-7027-4380-89f1-4f87a09ea244"
HTTP_500 = "the panel refused the delete: HTTP Error 500: Internal Server Error"


def _stamp(hours_ago):
    return datetime.datetime.fromtimestamp(NOW - hours_ago * 3600, datetime.timezone.utc).isoformat()


def room(cid, task="t1"):
    """An idle paused attempt whose task is done: ended by `task_done`."""
    return {"id": cid, "execution_status": "paused", "created_at": _stamp(100), "updated_at": _stamp(48),
            "tags": {"task": task, "project": "p"}}


class Sweep:
    def __init__(self, answers):
        self.answers, self.offered, self.told, self.state, self.goals = answers, [], [], {}, {}

    def abandon(self, cid):
        self.offered.append(cid)
        answer = self.answers.get(cid)
        if answer:
            raise answer if isinstance(answer, Exception) else answer(HTTP_500)

    def run(self, rooms=None, apply=True):
        kept = []
        rooms = [room(BAD)] if rooms is None else rooms
        ended, skipped = sup.run_stale(rooms, self.goals, NOW, H, lambda r: "in done/", {}, set(), lambda r: False, self.abandon, apply=apply,
                                       kept=kept, refused=self.state, tries=TRIES, give_up=lambda item, why, n: self.told.append((item[0], why, n)))
        return ended, kept


def test_the_limit_is_a_registered_count_with_the_default_of_the_table():
    assert TRIES == budgets.STALE_DELETE_TRIES == settings.get("rooms.stale_delete_tries")
    assert budgets.TABLE["STALE_DELETE_TRIES"][0] == "count"


def test_a_room_the_panel_always_refuses_is_offered_n_times_then_listed_once_and_left_alone():
    sweep = Sweep({BAD: roomgc.DeleteRefused})
    lists = [sweep.run()[1] for _ in range(TRIES + 6)]
    assert sweep.offered == [BAD] * TRIES
    assert [len(kept) for kept in lists] == [1] * TRIES + [0] * 6, "the room is listed on each try and, once, as undeletable - then silent"
    assert "cannot be deleted" in lists[TRIES - 1][0][-1] and HTTP_500 in lists[TRIES - 1][0][-1]
    assert sweep.told == [(BAD[:8], HTTP_500, TRIES)], "one notice, on giving up"


def test_a_room_given_up_is_offered_again_when_its_record_changes():
    sweep = Sweep({BAD: roomgc.DeleteRefused})
    for _ in range(TRIES + 2):
        sweep.run()
    sweep.goals[BAD] = {"outcome": "done"}
    for _ in range(TRIES + 2):
        sweep.run()
    assert sweep.offered == [BAD] * (2 * TRIES) and len(sweep.told) == 2


def test_a_delete_that_later_succeeds_is_done_and_clears_the_count():
    sweep = Sweep({BAD: roomgc.DeleteRefused})
    sweep.run()
    sweep.run()
    sweep.answers.clear()
    ended, kept = sweep.run()
    assert [item[0] for item in ended] == [BAD[:8]] and kept == [] and sweep.state == {}


@pytest.mark.parametrize("other", [roomgc.Kept, lambda text: roomgc.Kept("its tree could not be saved: disk full")])
def test_another_reason_to_keep_the_room_is_retried_and_ends_the_count(other):
    sweep = Sweep({BAD: roomgc.DeleteRefused})
    sweep.run()
    sweep.run()
    sweep.answers[BAD] = other
    for _ in range(TRIES + 3):
        sweep.run()
    assert sweep.offered.count(BAD) == 2 + TRIES + 3 and sweep.told == [] and sweep.state == {}


def test_a_working_room_refused_with_kept_is_never_given_up():
    sweep = Sweep({BAD: lambda text: roomgc.Kept("the panel refused the delete: a room is working on this task")})
    for _ in range(TRIES * 3):
        sweep.run()
    assert sweep.offered == [BAD] * (TRIES * 3) and sweep.told == [] and sweep.state == {}


def test_a_different_cause_restarts_the_count():
    sweep = Sweep({BAD: roomgc.DeleteRefused})
    sweep.run()
    sweep.run()
    sweep.answers[BAD] = lambda text: roomgc.DeleteRefused("the panel refused the delete: HTTP Error 502: Bad Gateway")
    sweep.run()
    sweep.run()
    assert sweep.told == [] and sweep.state[BAD[:8]]["n"] == 2
    sweep.run()
    assert len(sweep.told) == 1 and sweep.offered == [BAD] * 5


def test_one_given_up_room_does_not_stop_the_others_and_a_room_gone_from_the_canvas_drops_out():
    sweep = Sweep({BAD: roomgc.DeleteRefused})
    both = [room(BAD), room(OTHER)]
    for _ in range(TRIES + 2):
        sweep.run(both)
    assert sweep.offered.count(OTHER) == TRIES + 2 and sweep.offered.count(BAD) == TRIES
    sweep.run([room(OTHER)])
    assert BAD[:8] not in sweep.state


def test_a_dry_run_offers_the_room_and_counts_nothing():
    sweep = Sweep({BAD: roomgc.DeleteRefused})
    for _ in range(TRIES + 2):
        ended, _kept = sweep.run(apply=False)
        assert [item[0] for item in ended] == [BAD[:8]]
    assert sweep.offered == [] and sweep.state == {} and sweep.told == []


def test_the_script_counts_only_a_refusal_that_is_not_the_panels_working_answer(tmp_path, monkeypatch):
    import os
    module = conftest._load_module_from_path(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "room-superseded-close"),
                                             "room_superseded_close_refused_2026_11_21", {})
    monkeypatch.setattr(module, "save_before_delete", lambda cid: ([], ""))
    monkeypatch.setattr(module, "live_status", lambda cid: None)
    for said, kind in (("HTTP Error 500: Internal Server Error", module._roomgc.DeleteRefused), (module._working.WORKING_WHY, module._roomgc.Kept)):
        monkeypatch.setattr(module, "panel_room", lambda action, cid, said=said: said)
        with pytest.raises(module._roomgc.Kept) as raised:
            module.end_room(BAD)
        assert type(raised.value) is kind and said in str(raised.value)
    told = []
    monkeypatch.setattr(module, "tell", lambda severity, kind, text, title="": told.append((severity, kind, text, title)))
    module.tell_undeletable((BAD[:8], "p", "t1", "task_done", "x"), HTTP_500, TRIES)
    assert len(told) == 1 and told[0][1] == "stale-delete-refused-" + BAD[:8] and BAD[:8] in told[0][2]


def test_an_unrelated_field_written_to_the_record_between_passes_does_not_reset_the_count():
    sweep = Sweep({BAD: roomgc.DeleteRefused})
    for turn in range(TRIES + 3):
        sweep.goals[BAD] = {"last_seen": turn, "nudges": turn, "branch": "b"}
        sweep.run()
    assert sweep.offered == [BAD] * TRIES and len(sweep.told) == 1


def test_a_change_of_status_or_a_mark_that_the_room_changed_resets_the_count():
    sweep = Sweep({BAD: roomgc.DeleteRefused})
    for _ in range(TRIES + 1):
        sweep.run()
    errored = dict(room(BAD), execution_status="error")
    for _ in range(TRIES + 1):
        sweep.run([errored])
    assert sweep.offered == [BAD] * (2 * TRIES) and len(sweep.told) == 2
    sweep.goals[BAD] = {"superseded_by": "abc12345"}
    sweep.run([errored])
    assert sweep.offered.count(BAD) == 2 * TRIES + 1
