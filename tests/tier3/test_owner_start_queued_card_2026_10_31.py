"""Tier 3: an owner's start that met a full rig says so on its card (owner report 2026-10-31: "rooms don't react to my actions").

The card of the task whose «продовжити» was queued (`rigcore.common.ownerstarts`) carries a line «продовжити» у черзі (№1), N хв тому: наступний
вільний лейн - твій, until its lane comes; a queued start the door refused when its lane came is said in red like any refusal. Rendered by a real
browser against the real review-server (the fixtures of test_inbox_page)."""
import time

from test_inbox_page import FAILED, _context, _open, _serve


def _queue(rs, state="queued"):
    import rigcore.common.ownerstarts as ownerstarts
    ownerstarts.enqueue(rs.STATE_DIR, "/api/dash/room", {"action": "continue", "cid": FAILED}, {"ua": "Mozilla/5.0"}, now=time.time() - 300)
    if state == "refused":
        entry = ownerstarts.queued(rs.STATE_DIR)[0]
        ownerstarts.settle(rs.STATE_DIR, entry["id"], {"ok": False, "error": "its tree is gone"}, 409)
    rs._CACHE.clear()


def test_the_card_says_its_start_waits_for_the_next_free_lane(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    _queue(rs)
    context, page = _context(browser, "desk", "light")
    errors = _open(page, base_url)
    line = page.locator(".kind-gaveup [data-queued]")
    assert line.count() == 1
    text = line.inner_text()
    assert "у черзі (№1)" in text and "наступний вільний лейн - твій" in text and "5 хв тому" in text, text
    assert page.locator(".kind-ask [data-queued]").count() == 0, "only the card whose start waits"
    context.close()
    assert not errors, errors


def test_a_queued_start_refused_when_its_lane_came_is_red(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    _queue(rs, "refused")
    context, page = _context(browser, "p390", "dark")
    errors = _open(page, base_url)
    line = page.locator(".kind-gaveup [data-refused]")
    assert line.count() == 1 and "its tree is gone" in line.inner_text()
    context.close()
    assert not errors, errors
