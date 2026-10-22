"""Tier 2: the real review-server reads the bridge's rooms ledger (`room-burn.jsonl` in the snapshot directory) and
`/api/inbox` shows a task with more than three empty rooms a day as a rig problem, counted in `gaveup`. (`dash_tasks` is
cached for two minutes, so each case has its own server.)"""
import time

from conftest import get_json, list_project
from rigcore.common import roomburn

PROJECT, TASK = "libs/php-foundation", "pf-03-auth-billing-tariff-have-almost-no-tests"


def _ledger(rs, tmp_path, empty):
    list_project(PROJECT)
    root = tmp_path / "projects" / PROJECT / "docs" / "TASKS"
    root.mkdir(parents=True, exist_ok=True)
    (root / (TASK + ".md")).write_text("---\nseverity: minor\n---\n\n# %s\n\n- [ ] one\n" % TASK, encoding="utf-8")
    snaps = tmp_path / "snaps"
    snaps.mkdir()
    rs.SNAP_DIR = str(snaps)
    for i in range(empty):
        roomburn.note(str(snaps), "opened", "heir-%d" % i, "pred", PROJECT, TASK, time.time() - 600 * i)
        roomburn.note(str(snaps), "empty", "heir-%d" % i, "pred", PROJECT, TASK, time.time() - 600 * i)


def test_four_empty_rooms_today_are_a_rig_problem_on_the_inbox(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _ledger(rs, tmp_path, 4)
    _status, body = get_json(base_url, "/api/inbox")
    card = next(c for c in body["cards"] if c["task"] == TASK)
    assert (card["kind"], card["group"], card["state"]) == ("gaveup", "gaveup", "gaveup")
    assert card["reason"] == {"code": "empty_rooms", "vars": {"rooms": 4, "opened": 4}}
    assert (body["count"], body["gaveup"]) == (0, 1)


def test_three_empty_rooms_today_are_still_the_rigs_own_trouble(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _ledger(rs, tmp_path, 3)
    _status, body = get_json(base_url, "/api/inbox")
    assert body["cards"] == [] and body["gaveup"] == 0
    assert [(r["task"], r["state"]) for r in body["rig"]] == [(TASK, "queued")]
