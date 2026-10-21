"""Tier 3 (2026-10-21, the owner): Потребує мене says who acts. A task the rig gave up on is a card that says what was tried, with the buttons that
take it on (try again from a clean base, lift the park, split, open the file, close); the tasks of a project the owner paused sit in their own fold with
the true reason, not in "У роботі rig"; and an umbrella of a split is listed with its stages, saying which stages it waits for. Real browser, real
review-server; the project's pause and the park are the files the rig itself writes."""
import json
import time

import test_inbox_page as inbox_page
from test_inbox_page import OPEN_ALL, _context

PARKED = "pie-js-30-parked-after-six-rooms"
UMBRELLA = "kontrl-61-six-feature-specs-red"
STAGES = (UMBRELLA + "-s1-first", UMBRELLA + "-s2-second")


def _world(rs, tmp_path):
    rs.MIRROR, rs.AUTODISPATCH_STATE = str(tmp_path / "mirror"), str(tmp_path / "autodispatch")
    rs.STATE_DIR = str(tmp_path / "panel-state")
    for folder in (rs.MIRROR, rs.AUTODISPATCH_STATE):
        import os
        os.makedirs(folder, exist_ok=True)
    inbox_page._task(tmp_path, "pie-js", PARKED)
    for index, cid in enumerate(("aaaaaaaa-1111-2222-3333-444444444401", "aaaaaaaa-1111-2222-3333-444444444402")):
        inbox_page._room(cid, "finished", {"task": PARKED, "project": "pie-js", "outcome": "done", "reviewverdict": "changes", "reviewrounds": "1"}, (2 + index) * 3600)
    inbox_page._park(rs, tmp_path, "pie-js", PARKED)
    inbox_page._task(tmp_path, "kontrl", UMBRELLA, front="blocked_on: \"split into %s, %s (rig-autodispatch 2026-10-12)\"\n" % STAGES)
    inbox_page._task(tmp_path, "kontrl", STAGES[0])
    inbox_page._task(tmp_path, "kontrl", STAGES[1], front="depends_on: %s\n" % STAGES[0])
    holds = tmp_path / "run-snapshots" / "task-holds.json"
    now = time.time()
    holds.write_text(json.dumps({"kontrl/*": {"project": "kontrl", "task": "*", "who": "owner", "why": "an outside agent works there", "since": now,
                                              "until": now + 3650 * 86400, "indefinite": True}}), encoding="utf-8")
    rs._CACHE.clear()


def test_a_parked_task_is_a_card_with_what_was_tried_and_a_paused_project_has_its_own_fold(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    context, page = _context(browser, "desk", "light")
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(base_url + "/inbox", wait_until="networkidle", timeout=20000)
    page.wait_for_selector(".pcard.kind-gaveup", timeout=10000)
    card = page.locator(".pcard.kind-gaveup")
    assert card.count() == 1 and PARKED in card.inner_text() and inbox_page.AUDIT_HOLD in card.inner_text()
    page.evaluate(OPEN_ALL)
    assert "що пробували · кімнат: 2" in card.inner_text() and "рев'ю: changes ×1" in card.inner_text()
    assert card.locator(".tried a[href*='/task?cid=aaaaaaaa']").count() == 2, "each room, opened from the card"
    buttons = card.locator("button[data-a]").evaluate_all("els => els.map(e => e.dataset.a)")
    assert buttons == ["scratch", "continue", "clear", "split", "open", "close"], buttons
    assert "Рішень: 0 · rig здався: 1" in page.inner_text("#sub")
    stopped = page.locator("#stopped")
    assert stopped.get_attribute("hidden") is None and "Rig тут нічого не робить · 3" in stopped.inner_text()
    assert "Проєкт на паузі, доки його не відновлять" in stopped.inner_text() and "an outside agent works there" in stopped.inner_text()
    assert "kontrl" in stopped.inner_text() and page.locator("#rig").get_attribute("hidden") is not None, "nothing of it is the rig's"
    kids = page.locator("#g-stopped .prow.kid")
    assert kids.count() == 2 and all(stage in stopped.inner_text() for stage in STAGES)
    assert "s1, s2" in stopped.inner_text(), "the umbrella says which stages it waits for"
    context.close()
    assert not errors, errors
