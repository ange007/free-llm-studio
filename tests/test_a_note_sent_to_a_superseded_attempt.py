"""review-server: a note sent to a superseded attempt says ok and goes nowhere
(rig-panel-2026-09-28-a-note-sent-to-a-superseded-attempt-says-ok-and-goes-nowhere).

Measured 2026-09-28 16:47: `/api/tasks` listed vicus-web-50 under cid dd27b3bd, the first attempt.
Its canvas conversation had been deleted, and room 40b95573 had continued the task on the same
branch on 2026-09-27 (actions.log: "room branch continues prior attempt", 40b95573, "continuing
vicus-web-50's own branch (previous attempt dd27b3bd)"). `POST /api/send {cid: dd27b3bd, note}`
answered `{ok: true}`, and the bridge then retried `POST /conversations/dd27b3bd.../events -> 404`
every minute while the note sat in data/reviews/, because `take_reviews()`'s per-file exception
handler used to `continue` on *any* failure without ever removing or moving the file.

Three acceptance items, three groups of tests below:
  1. `/api/tasks` names a task's latest attempt, never a superseded one - `_reidentify_to_latest_
     attempt()` (review-server).
  2. `/api/send` and the room actions on a cid whose conversation is confirmed gone refuse, naming
     the task's own later attempt - `conversation_confirmed_gone()` / `_latest_open_attempt_cid()`
     (review-server), exercised through the real HTTP handler.
  3. `take_reviews()` (bridge.py) gives up on a review file whose conversation returns 404 instead of
     retrying it forever, moving it into `data/reviews/failed/` and saying so once.
"""
import http.client
import io
import json
import os
import threading
import time
import urllib.error

import pytest

import conftest


# ---------------------------------------------------------------------------
# Acceptance 1: /api/tasks names the latest attempt (review-server, unit-level).
# ---------------------------------------------------------------------------

def test_reidentify_swaps_the_card_to_the_later_continuation(review_server, tmp_path):
    """A card built from the older, superseded attempt (dd27b3bd) must be re-pointed at the newer
    room that actually continued its branch (40b95573), once `latest_attempt()` says so - identity
    fields only; the card's diff/branch data is the branch's own, unaffected."""
    rs = review_server
    old_row = {"cid": "dd27b3bd", "workdir": "/old", "execution_status": "", "state": "gone",
               "left": 0, "top": False}
    new_row = {"cid": "40b95573", "workdir": "/new", "execution_status": "running", "state": "working",
               "left": 12345, "top": True, "branch": "task/vicus-web-50-abc"}

    def fake_latest_attempt(task):
        assert task == "vicus-web-50"
        return "40b95573"

    def fake_raw_rows():
        return [("40b95573", {}, 0, 0)]

    def fake_item_of(cid, row, created, updated):
        assert cid == "40b95573"
        return dict(new_row)

    rs.latest_attempt = fake_latest_attempt
    rs.raw_rows = fake_raw_rows
    rs.item_of = fake_item_of

    card = dict(old_row, project="vicus", projects=["vicus"], task="vicus-web-50",
                branch="task/vicus-web-50-abc")
    rs._reidentify_to_latest_attempt(card)

    assert card["cid"] == "40b95573", "the card must now name the later attempt"
    assert card["workdir"] == "/new"
    assert card["execution_status"] == "running"
    assert card["state"] == "working"


def test_reidentify_leaves_the_card_alone_when_it_is_already_the_recommended_attempt(review_server):
    rs = review_server
    rs.latest_attempt = lambda task: "aaaa1111"
    card = {"cid": "aaaa1111", "project": "vicus", "projects": ["vicus"], "task": "x",
            "branch": "task/x", "workdir": "/here"}
    rs._reidentify_to_latest_attempt(card)
    assert card["cid"] == "aaaa1111"
    assert card["workdir"] == "/here"


def test_reidentify_never_swaps_across_a_different_branch(review_server):
    """A different branch is `fold_task_attempts()`'s own job (cross-branch legacy duplicates) -
    this function must never touch a card whose recommended attempt sits on a different branch."""
    rs = review_server
    rs.latest_attempt = lambda task: "zzzz9999"
    rs.raw_rows = lambda: [("zzzz9999", {}, 0, 0)]
    rs.item_of = lambda cid, row, created, updated: {"cid": "zzzz9999", "branch": "task/some-other-branch"}
    card = {"cid": "aaaa1111", "project": "vicus", "projects": ["vicus"], "task": "x",
            "branch": "task/x", "workdir": "/here"}
    rs._reidentify_to_latest_attempt(card)
    assert card["cid"] == "aaaa1111"


# ---------------------------------------------------------------------------
# Acceptance 2: the gone-conversation refusal, at the individual helpers.
# ---------------------------------------------------------------------------

def test_latest_open_attempt_cid_reads_the_raw_goal_record(review_server):
    rs = review_server
    os.makedirs(rs.SNAP_DIR, exist_ok=True)
    with open(os.path.join(rs.SNAP_DIR, "dd27b3bd.goal.json"), "w", encoding="utf-8") as fh:
        json.dump({"task": "vicus-web-50", "project": "vicus", "branch": "task/vicus-web-50-abc"},
                  fh)
    with open(os.path.join(rs.SNAP_DIR, "40b95573.goal.json"), "w", encoding="utf-8") as fh:
        json.dump({"task": "vicus-web-50", "project": "vicus", "branch": "task/vicus-web-50-abc"},
                  fh)
    rs.latest_attempt = lambda task: "40b95573"

    assert rs._latest_open_attempt_cid("dd27b3bd") == "40b95573"


def test_latest_open_attempt_cid_empty_when_it_is_its_own_recommended_attempt(review_server):
    rs = review_server
    os.makedirs(rs.SNAP_DIR, exist_ok=True)
    with open(os.path.join(rs.SNAP_DIR, "40b95573.goal.json"), "w", encoding="utf-8") as fh:
        json.dump({"task": "vicus-web-50", "project": "vicus", "branch": "task/vicus-web-50-abc"},
                  fh)
    rs.latest_attempt = lambda task: "40b95573"

    assert rs._latest_open_attempt_cid("40b95573") == ""


def test_latest_open_attempt_cid_empty_with_no_goal_record_at_all(review_server):
    assert review_server._latest_open_attempt_cid("nosuchcid") == ""


def test_conversation_confirmed_gone_true_only_on_404(review_server):
    rs = review_server

    def raise_404(path, timeout=60):
        raise urllib.error.HTTPError(path, 404, "Not Found", None, None)

    def raise_500(path, timeout=60):
        raise urllib.error.HTTPError(path, 500, "Server Error", None, None)

    def raise_timeout(path, timeout=60):
        raise TimeoutError("timed out")

    rs.canvas = raise_404
    assert rs.conversation_confirmed_gone("dd27b3bd") is True

    rs.canvas = raise_500
    assert rs.conversation_confirmed_gone("dd27b3bd") is False, "a 500 is not 'gone'"

    rs.canvas = raise_timeout
    assert rs.conversation_confirmed_gone("dd27b3bd") is False, "a transient failure is not 'gone'"

    rs.canvas = lambda path, timeout=60: {"execution_status": "running"}
    assert rs.conversation_confirmed_gone("dd27b3bd") is False


# ---------------------------------------------------------------------------
# Acceptance 2, end to end: the real HTTP handler refuses instead of answering ok.
# ---------------------------------------------------------------------------

@pytest.fixture
def live_server(review_server):
    """The real `Handler` class, listening on an ephemeral localhost port - the only way to prove
    `do_POST` itself refuses, not just the helper functions it calls."""
    from http.server import ThreadingHTTPServer
    rs = review_server
    os.makedirs(rs.REVIEW_DIR, exist_ok=True)
    # `rooms_state()` reads `CANVAS_URL` from `os.environ` the first time it is asked, and
    # `conftest.load_review_server()` only holds that env var during the module's own `exec_module`
    # call, restoring the real environment right after - by the time a request actually arrives here
    # (a later tick, in a background thread) that read would see the real process environment, not
    # the fixture's. Set directly instead of relying on the env var to still be there.
    rs.rooms_present = lambda: True
    server = ThreadingHTTPServer(("127.0.0.1", 0), rs.Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server, rs
    finally:
        server.shutdown()
        thread.join(timeout=5)


def _post(server, path, payload, token):
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
    body = json.dumps(payload).encode("utf-8")
    conn.request("POST", path, body=body,
                 headers={"Content-Type": "application/json", "X-Panel-Token": token})
    resp = conn.getresponse()
    data = json.loads(resp.read().decode("utf-8"))
    conn.close()
    return resp.status, data


def test_api_send_refuses_an_empty_note_to_a_gone_conversation_without_delivering_it(live_server):
    """The task's own dry-run recipe: an EMPTY note, a cid whose conversation is gone. Proves the
    refusal fires *before* the pre-existing "nothing to send" guard would otherwise have masked it,
    and that nothing is ever written to REVIEW_DIR."""
    server, rs = live_server
    token = rs.panel_token()
    cid = "dd27b3bd111f47b5bb4aab18eb4e6c30"[:8] + "-111f-47b5-bb4a-ab18eb4e6c30"

    with open(os.path.join(rs.SNAP_DIR, cid + ".goal.json"), "w", encoding="utf-8") as fh:
        json.dump({"task": "vicus-web-50", "project": "vicus",
                   "branch": "task/vicus-web-50-abc"}, fh)
    with open(os.path.join(rs.SNAP_DIR, "40b95573aaaabbbb.goal.json"), "w", encoding="utf-8") as fh:
        json.dump({"task": "vicus-web-50", "project": "vicus",
                   "branch": "task/vicus-web-50-abc"}, fh)

    def raise_404(path, timeout=60):
        raise urllib.error.HTTPError(path, 404, "Not Found", None, None)
    rs.canvas = raise_404
    rs.latest_attempt = lambda task: "40b95573aaaabbbb"
    # task_by_cid() needs a raw hit to resolve `cid` -> `task` at all, or /api/send answers "no such
    # task" (400) before ever reaching the gone-conversation check - not what this test is about.
    rs.task_by_cid = lambda c: ({"cid": cid, "branch": "task/vicus-web-50-abc", "title": "x"}
                                if str(c).startswith(cid[:8]) else None)

    status, body = _post(server, "/api/send", {"cid": cid, "note": ""}, token)

    assert body.get("ok") is False, body
    assert "40b95573" in (body.get("error") or ""), body
    assert not os.path.exists(os.path.join(rs.REVIEW_DIR, "%s.json" % cid)), (
        "an empty note must never be written to disk for delivery")


def test_api_send_still_works_normally_for_a_live_conversation(live_server):
    """Guard against over-refusing: a live conversation's own /api/send must be unaffected."""
    server, rs = live_server
    token = rs.panel_token()
    cid = "aaaaaaaa-1111-2222-3333-444444444444"

    rs.canvas = lambda path, timeout=60: {"execution_status": "running"}
    rs.task_by_cid = lambda c: ({"cid": cid, "branch": "task/x", "title": "a live task"}
                                if str(c).startswith(cid[:8]) else None)

    status, body = _post(server, "/api/send", {"cid": cid, "note": "looks good"}, token)

    assert body.get("ok") is True, body
    assert os.path.exists(os.path.join(rs.REVIEW_DIR, "%s.json" % cid))


def test_api_dash_room_requeue_refuses_a_gone_conversation_naming_the_later_attempt(live_server):
    server, rs = live_server
    token = rs.panel_token()
    cid = "dd27b3bd-111f-47b5-bb4a-ab18eb4e6c30"

    def raise_404(path, timeout=60):
        raise urllib.error.HTTPError(path, 404, "Not Found", None, None)
    rs.canvas = raise_404
    rs._latest_open_attempt_cid = lambda c: "40b95573" if c == cid else ""
    called = []
    rs._release_stuck_room = lambda c, caller=None: called.append(c) or (True, "")

    status, body = _post(server, "/api/dash/room", {"action": "requeue", "cid": cid}, token)

    assert body.get("ok") is False, body
    assert "40b95573" in (body.get("error") or ""), body
    assert called == [], "the release must never run once the conversation is confirmed gone"


# ---------------------------------------------------------------------------
# Acceptance 3: take_reviews() (bridge.py) gives up on a 404'd conversation instead of retrying
# forever.
# ---------------------------------------------------------------------------

def test_take_reviews_moves_a_review_file_to_failed_on_a_404_and_does_not_retry(tmp_path):
    """Reproduces the exact measured shape: `POST /conversations/<cid>/events -> 404 Conversation
    not found`, raised by `send_message()` (`oh_post`'s own RuntimeError text carries the status
    code) while a plain review note is being applied. The file must move to `data/reviews/failed/`
    and never be reprocessed on the next tick - the old code's `continue` (with no `os.remove`, no
    move) left it in place, retried on every call to `take_reviews()`."""
    module, router = conftest.load_bridge(tmp_path)
    cid = "dd27b3bd"
    review_path = os.path.join(module.REVIEW_DIR, "%s.json" % cid)
    os.makedirs(module.REVIEW_DIR, exist_ok=True)
    with open(review_path, "w", encoding="utf-8") as fh:
        json.dump({"cid": cid, "branch": "task/vicus-web-50-abc", "title": "vicus-web-50",
                   "comments": [], "note": "looks good, ship it"}, fh)

    def gone_events(body):
        raise RuntimeError("POST /conversations/%s/events -> 404 Conversation not found" % cid)

    router.routes["oh_post:/conversations/%s/goal" % cid] = (
        lambda body: (_ for _ in ()).throw(RuntimeError("POST /conversations/%s/goal -> 404 Conversation not found" % cid)))
    router.routes["oh_post:/conversations/%s/events" % cid] = gone_events

    done = module.take_reviews()

    assert done == 0, "a file moved aside was not applied, so it must not count as done"
    assert not os.path.exists(review_path), "the review file must be gone from the top-level directory"
    failed_path = os.path.join(module.REVIEW_DIR, "failed", "%s.json" % cid)
    assert os.path.exists(failed_path), "expected the file moved into reviews/failed/"

    # A second tick must not find anything left to retry - the whole reason this exists.
    done_again = module.take_reviews()
    assert done_again == 0
    assert os.path.exists(failed_path), "the failed/ copy must not be touched again either"


def test_take_reviews_still_retries_a_transient_failure(tmp_path):
    """Guard against over-reacting: a failure that is not a 404 (a timeout, a 500) must still be
    retried on the next tick, exactly as before - only a confirmed-gone conversation gives up."""
    module, router = conftest.load_bridge(tmp_path)
    cid = "eeee4444"
    review_path = os.path.join(module.REVIEW_DIR, "%s.json" % cid)
    os.makedirs(module.REVIEW_DIR, exist_ok=True)
    with open(review_path, "w", encoding="utf-8") as fh:
        json.dump({"cid": cid, "branch": "task/x", "title": "x", "comments": [], "note": "a note"},
                  fh)

    router.routes["oh_post:/conversations/%s/goal" % cid] = (
        lambda body: (_ for _ in ()).throw(RuntimeError("POST /conversations/%s/goal -> 503 Service Unavailable" % cid)))
    router.routes["oh_post:/conversations/%s/events" % cid] = (
        lambda body: (_ for _ in ()).throw(RuntimeError("POST /conversations/%s/events -> 503 Service Unavailable" % cid)))

    module.take_reviews()

    assert os.path.exists(review_path), "a transient failure must leave the file for the next tick"
    assert not os.path.exists(os.path.join(module.REVIEW_DIR, "failed", "%s.json" % cid))
