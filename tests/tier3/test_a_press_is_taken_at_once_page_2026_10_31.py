"""Tier 3: an owner's press says whether the bridge has taken it (owner report 2026-10-31: "the rooms do not react to my actions").

A decision the panel posted and the bridge has not claimed yet reads «рішення прийнято, rig ще не взяв його…»; the moment the bridge claims it
(`rigcore.presses`, the rename to `.taking`) it reads «зливаю…». /api/inbox carries it as `taken` in the row's reason, the inbox's rig line and
the task page's next step draw it through cards.js. Real review-server, real decision files (the fixtures of test_inbox_page).
"""
import json
import os
import time

import conftest
from test_inbox_page import MERGE, _context, _serve

TASK = "foundation-test-13-app-kernel-startup-crash"
QUEUED, TAKEN = "рішення прийнято, rig ще не взяв його…", "зливаю…"


def _post(rs, taken):
    """The panel's decision for MERGE, as the bridge would find it: posted, or claimed (taken)."""
    os.makedirs(rs.REVIEW_DIR, exist_ok=True)
    for name in (MERGE + ".decision.json", MERGE + ".decision.json.taking"):
        if os.path.exists(os.path.join(rs.REVIEW_DIR, name)):
            os.remove(os.path.join(rs.REVIEW_DIR, name))
    path = os.path.join(rs.REVIEW_DIR, MERGE + ".decision.json" + (".taking" if taken else ""))
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"cid": MERGE, "id": "1-a", "action": "merge"}, fh)
    os.utime(path, (time.time() - 5, time.time() - 5))
    rs._CACHE.clear()


def _inbox_row(page):
    got = page.evaluate("async () => (await (await fetch('/api/inbox')).json())")
    return next(r for r in (got.get("rig") or []) + (got.get("stopped") or []) if r["task"] == TASK)


def test_the_inbox_says_a_press_is_received_then_taken(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    conftest.tier2.list_project("libs/foundation")
    _post(rs, taken=False)
    context, page = _context(browser, "desk", "light")
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(base_url + "/inbox", wait_until="networkidle", timeout=20000)
    page.wait_for_selector("#rig", state="attached", timeout=10000)
    row = _inbox_row(page)
    assert row["state"] == "deciding" and row["reason"]["vars"]["taken"] is False, row
    assert page.locator(".kind-merge").count() == 0, "a decided task is the rig's, not a card"
    assert QUEUED in page.locator("#rig").text_content()
    _post(rs, taken=True)
    page.reload(wait_until="networkidle")
    page.wait_for_selector("#rig", state="attached", timeout=10000)
    assert _inbox_row(page)["reason"]["vars"]["taken"] is True
    text = page.locator("#rig").text_content()
    assert TAKEN in text and QUEUED not in text, text
    context.close()
    assert not errors, errors


def test_the_task_page_says_it_too(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    conftest.tier2.list_project("libs/foundation")
    _post(rs, taken=False)
    context, page = _context(browser, "p390", "dark")
    page.goto(base_url + "/task?cid=" + MERGE, wait_until="networkidle", timeout=20000)
    page.wait_for_selector("#next .callout", timeout=10000)
    assert QUEUED in page.inner_text("#next")
    _post(rs, taken=True)
    page.reload(wait_until="networkidle")
    page.wait_for_selector("#next .callout", timeout=10000)
    assert TAKEN in page.inner_text("#next")
    context.close()
