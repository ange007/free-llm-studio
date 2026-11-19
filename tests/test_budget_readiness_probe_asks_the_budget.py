"""LOW 5 (parity review): `may_start(grant=False)` (the readiness probe of `review/sweeps`) skipped the run budget, so the probe said yes and the real start
refused. The probe now asks the same budget check, read-only: it answers the same sentence and parks nothing, records nothing, starts no run."""
import pytest

import rigcore.common.parked as parked
import rigcore.common.runstate as runstate

ALIAS = "room-abc12345-T"
ROWS = [{"task": "T", "project": "P", "created": 1000.0, "keyed": ALIAS}]
TEXT = "---\ntitle: T\nlane: code\n---\nbody\n"
NO_ROOM_READ = "кімнати не прочитались - місця не відомі"       # what may_start answers once past the budget check, with the canvas stubbed to fail


def _post(spend):
    def post(url, token, alias, since, timeout):
        return {"ok": True, "columns": ["spend", "key_alias"], "rows": [[spend, alias]]}, ""
    return post


@pytest.fixture
def world(tmp_path, monkeypatch):
    import importlib

    import rigcore.admission as admission
    importlib.reload(admission)                  # a bridge fixture of an earlier test (conftest `free_project`) may have left `may_start` replaced on it
    for name in ("runs", "goals"):
        (tmp_path / name).mkdir()
    monkeypatch.setenv("AUTODISPATCH_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("RIG_GOAL_DIR", str(tmp_path / "goals"))
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "3")
    monkeypatch.setattr(admission, "task_file_state", lambda project, task, fresh=False: ({}, TEXT, False))
    monkeypatch.setattr(admission._parked, "load_rows", lambda folder: ROWS)
    monkeypatch.setattr(admission._budget, "_spend_route", lambda: ("http://spend.test/spend-window", "token"))
    monkeypatch.setattr(admission._quiesce, "quiesce_hold_refusal", lambda: "")
    monkeypatch.setattr(admission, "task_done_refusal", lambda *a, **k: "")
    monkeypatch.setattr(admission, "owner_waiting", lambda: [])
    monkeypatch.setattr(admission, "parked_hold", lambda *a, **k: ("", ""))
    monkeypatch.setattr(admission, "_canvas_rows", lambda: (_ for _ in ()).throw(OSError("no canvas")))
    return tmp_path, admission


def test_the_probe_says_what_the_real_start_says_over_the_ceiling_and_parks_nothing(world, monkeypatch):
    tmp, admission = world
    runstate.ensure_run("P", "T", TEXT)
    monkeypatch.setattr(admission._budget, "_route_post", _post(4.0))
    ok, why = admission.may_start(["P"], "T", replaces="cid", grant=False)
    assert ok is False and "run budget of $3.00 reached" in why
    assert parked.read_parks(str(tmp / "goals")) == {}                      # read-only: no park
    assert runstate.read_run("P", "T")["status"] == "running"
    assert runstate.read_run("P", "T").get("usage") in (None, {})            # ... and no usage written
    ok, why = admission.may_start(["P"], "T", replaces="cid")               # the real start parks, as ever
    assert ok is False and "run budget of $3.00 reached" in why
    assert parked.read_parks(str(tmp / "goals"))["P/T"]["kind"] == "budget"


def test_the_probe_starts_no_run_for_a_task_that_has_none(world, monkeypatch):
    tmp, admission = world
    monkeypatch.setattr(admission._budget, "_route_post", _post(4.0))
    ok, why = admission.may_start(["P"], "T", replaces="cid", grant=False)
    assert runstate.read_run("P", "T") == {}
    assert why == NO_ROOM_READ                                              # no run, nothing to budget: the probe goes on to the places


def test_the_probe_under_the_ceiling_goes_on_to_the_places(world, monkeypatch):
    _tmp, admission = world
    runstate.ensure_run("P", "T", TEXT)
    monkeypatch.setattr(admission._budget, "_route_post", _post(1.0))
    assert admission.may_start(["P"], "T", replaces="cid", grant=False)[1] == NO_ROOM_READ
