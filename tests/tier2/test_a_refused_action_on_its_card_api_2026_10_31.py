"""Tier 2: a refused owner's action is on its card in `GET /api/inbox` and `GET /api/dash/task-page` (owner report 2026-10-31).

The bridge's `reviews/<cid>.decision.result` (state `refused`) reaches the merge card as `refused` through one reader
(`rigcore.panel.decisions.refusals_all` / `last_refusal`) on both pages; a result that is not a refusal does not.
"""
import json
import os
import time

from conftest import add_conversation, get_json, list_project

MERGE = "dddddddd-1111-2222-3333-444444444444"
TASK = "foundation-test-13-app-kernel-startup-crash"
TEXT = "Злиття НЕ відбулось - гілка `task/foundation-13` лишилась як була. • libs/foundation: не злилось (hint: Diverging branches)"


def _iso(epoch):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(epoch)) + ".000000Z"


def _fixtures(rs, tmp_path, state="refused"):
    list_project("libs/foundation")
    root = tmp_path / "projects" / "libs/foundation" / "docs" / "TASKS"
    root.mkdir(parents=True, exist_ok=True)
    (root / (TASK + ".md")).write_text("---\nseverity: minor\n---\n\n# %s\n\n- [ ] one\n- [ ] two\n" % TASK, encoding="utf-8")
    now = time.time()
    add_conversation(MERGE, "finished", tags={"task": TASK, "project": "libs/foundation", "mergeok": "true", "mergewhy": "умови виконані",
                                              "branch": "task/foundation-13"}, created_at=_iso(now - 3 * 3600), updated_at=_iso(now - 3600))
    os.makedirs(rs.REVIEW_DIR, exist_ok=True)
    with open(os.path.join(rs.REVIEW_DIR, MERGE + ".decision.result"), "w", encoding="utf-8") as fh:
        json.dump({"cid": MERGE, "id": "1-a", "action": "merge", "state": state, "text": TEXT, "at": _iso(now - 120), "results": []}, fh)
    rs._CACHE.clear()


def test_the_inbox_merge_card_carries_the_refusal(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _fixtures(rs, tmp_path)
    status, body = get_json(base_url, "/api/inbox")
    assert status == 200, body
    card = next(c for c in body["cards"] if c["room"] == MERGE)
    assert card["kind"] == "merge" and card["refused"]["action"] == "merge" and card["refused"]["state"] == "refused"
    assert "Diverging" in card["refused"]["text"] and "`" not in card["refused"]["text"]


def test_the_task_page_card_carries_the_same_refusal(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _fixtures(rs, tmp_path)
    status, page = get_json(base_url, "/api/dash/task-page?cid=" + MERGE)
    assert status == 200, page
    assert page["next"] and page["next"]["refused"]["text"].startswith("Злиття НЕ відбулось")


def test_an_answer_that_is_not_a_refusal_is_not_on_the_card(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _fixtures(rs, tmp_path, state="queued")
    _status, body = get_json(base_url, "/api/inbox")
    card = next(c for c in body["cards"] if c["room"] == MERGE)
    assert "refused" not in card
