"""Tier 3: a refused owner's action is a red line on its card, on /inbox and on the task page (owner report 2026-10-31).

The card the refusal belongs to says «злити» не виконано, when and why, in the danger colour, until the card's state moves on; the toast is
unchanged. Rendered by a real browser against the real review-server (the fixtures of test_inbox_page)."""
import json
import os
import time

from test_inbox_page import MERGE, _context, _open, _serve

TEXT = "Злиття НЕ відбулось - гілка `task/foundation-13` лишилась як була. • libs/foundation: не злилось (hint: Diverging branches)"


def _refuse(rs):
    os.makedirs(rs.REVIEW_DIR, exist_ok=True)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - 300)) + ".000000Z"
    with open(os.path.join(rs.REVIEW_DIR, MERGE + ".decision.result"), "w", encoding="utf-8") as fh:
        json.dump({"cid": MERGE, "id": "1-a", "action": "merge", "state": "refused", "text": TEXT, "at": stamp, "results": []}, fh)
    rs._CACHE.clear()


def test_the_inbox_card_says_its_refused_merge_in_red(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    _refuse(rs)
    context, page = _context(browser, "desk", "dark")
    errors = _open(page, base_url)
    line = page.locator(".kind-merge [data-refused]")
    assert line.count() == 1
    text = line.inner_text()
    assert "«злити» не виконано" in text and "Diverging" in text and "5 хв тому" in text, text
    color = page.eval_on_selector(".kind-merge [data-refused]", "el => getComputedStyle(el).color")
    bad = page.evaluate("() => { const p = document.createElement('span'); p.style.color = 'var(--bad)'; document.body.appendChild(p);"
                        " const c = getComputedStyle(p).color; p.remove(); return c; }")
    assert color == bad, (color, bad)
    assert page.locator(".kind-ask [data-refused]").count() == 0, "only the card whose action was refused"
    context.close()
    assert not errors, errors


def test_the_task_page_card_says_it_too(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    _refuse(rs)
    context, page = _context(browser, "p390", "light")
    page.goto(base_url + "/task?cid=" + MERGE, wait_until="networkidle", timeout=20000)
    page.wait_for_selector("#next [data-refused]", timeout=10000)
    assert "Diverging" in page.inner_text("#next [data-refused]")
    context.close()
