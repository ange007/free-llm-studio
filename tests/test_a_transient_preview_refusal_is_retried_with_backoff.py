"""A preview that sk-run refused for a reason of the moment is raised again with a backoff, across passes; one refused for good keeps its
one retry per head. Live 2026-10-18: pie-js-43 (room e6690f6b), green and review-approved on an auto-merge project, stood unmerged for
hours - its preview was `refused` with no reason recorded, the one retry per head (`rebuild_tried_head`) was spent, and it merged only
after the operator set the preview back to `wanted` by hand.

rigcore.preview: `preview_result` (sk-run's answer) -> `preview_note_failure` (why / kind / tries / retry_at on the card's preview) ->
`preview_merge_check` (the automerge condition) -> `rigcore.merge.policy.automerge_track_failure` (the standing owner card names the reason).
"""
import types

import pytest

import conftest  # noqa: F401
from rigcore.merge import policy

HEAD = "c16b71e216fa08aca7a5f7dc0c281e805476e758"
NOW = 1_000_000.0


def _wire(bridge, monkeypatch, state="wanted", extra=None, replies=None):
    """A card with a preview at `state`, the clock at NOW, and serverkit answering `replies` in order."""
    import rigcore.preview as m
    store = {"preview": dict({"project": "components/pie-js", "state": state, "stack": "pie-js-pv-24bb6d41",
                              "tree": "24bb6d41-7b60-4c04", "head": HEAD}, **(extra or {}))}
    clock = [NOW]
    calls, logs = [], []
    monkeypatch.setattr(m, "time", types.SimpleNamespace(time=lambda: clock[0], strptime=m.time.strptime))
    monkeypatch.setattr(m._records, "card_load", lambda cid: store)
    monkeypatch.setattr(m, "_make_room", lambda cid, pv: False)
    monkeypatch.setattr(m, "card_refresh", lambda cid: None)
    monkeypatch.setattr(m._notify, "card_note", lambda *a, **k: None)
    monkeypatch.setattr(m._git, "branch_head", lambda cid, project: HEAD)
    monkeypatch.setattr(m._common, "log", lambda tag, text="": logs.append("%s %s" % (tag, text)))
    monkeypatch.setattr(m.requests, "get", lambda *a, **k: types.SimpleNamespace(status_code=200))      # the probe of an up preview

    def fake_set(cid, new, extra=None, drop=()):
        for key in drop:
            store["preview"].pop(key, None)
        store["preview"].update(dict(extra or {}, state=new))

    def fake_call(tool, args, timeout=0):
        calls.append((tool, dict(args)))
        return (replies or []).pop(0)

    monkeypatch.setattr(m, "_preview_set", fake_set)
    monkeypatch.setattr(m._serverkit, "sk_call", fake_call)
    return types.SimpleNamespace(m=m, store=store, clock=clock, calls=calls, logs=logs)


def _denied(text):
    return {"output": "DENIED: " + text, "exit_code": 2}


BUSY = "host memory low: 310MB available, need 900MB. The collector already freed what it could - this run would take the host down"
UP = {"output": "PREVIEW: p from /x, as the temporary stack pie-js-pv-24bb6d41\nURL: http://10.0.0.5:8401\nEXPIRES: 2099-01-01T00:00:00Z\n",
      "exit_code": 0}


@pytest.mark.parametrize("state,text,kind", [
    ("refused", "host memory low: 310MB available, need 900MB", "transient"),
    ("refused", "another heavy run has been holding this host for 15 minutes; try again", "transient"),
    ("refused", "no free port in 8400-8449", "transient"),
    ("refused", "cannot take the port lock", "transient"),
    ("refused", "3 previews already stand (PREVIEW_MAX) and none is finished - not raising a new one", "transient"),
    ("refused", "", "transient"),
    ("refused", "some reason nobody has met", "transient"),
    ("refused", "'pie-js' declares no demo: write compose.demo.yaml in it", "permanent"),
    ("refused", "bad app name 'Pie JS'", "permanent"),
    ("refused", "worktree id 'x' matches 0 trees - be exact", "permanent"),
    ("refused", "no tree of 'pie-js' under /root/.worktrees/x", "permanent"),
    ("refused", "/x/compose.demo.yaml was not accepted (the reason is above)", "permanent"),
    ("refused", "unknown project 'nope'", "permanent"),
    ("failed", "", "permanent"),
    ("lost", "serverkit returned no result", "transient"),
    ("lost", "", "transient"),
])
def test_a_refusal_is_classified_by_what_sk_run_said(bridge, state, text, kind):
    import rigcore.preview as m
    assert m.preview_kind({"state": state, "reason": text}) == kind


def test_a_failed_build_is_transient_only_when_its_lines_name_the_network(bridge):
    import rigcore.preview as m
    assert m.preview_kind({"state": "failed", "errors": ["error TS2304: Cannot find name 'x'"]}) == "permanent"
    assert m.preview_kind({"state": "failed", "errors": ["failed to solve: dial tcp: i/o timeout"]}) == "transient"
    assert m.preview_kind({"state": "failed", "errors": ["Error response: TLS handshake timeout"]}) == "transient"
    assert m.preview_kind({"state": "failed", "errors": ["npm ERR! code ECONNRESET"]}) == "transient"
    assert m.preview_kind({"state": "failed", "errors": ["toomanyrequests: You have reached your pull rate limit"]}) == "transient"
    assert m.preview_kind({"state": "failed", "kind": "transient"}) == "transient", "the recorded kind wins"


def test_the_backoff_is_five_fifteen_forty_five_minutes_then_hourly(bridge):
    import rigcore.preview as m
    assert [m.preview_backoff_s(n) for n in (1, 2, 3, 4, 5, 20)] == [300, 900, 2700, 3600, 3600, 3600]


def test_a_refusal_records_its_reason_logs_it_and_schedules_the_next_try(bridge, monkeypatch):
    w = _wire(bridge, monkeypatch, replies=[_denied(BUSY)])
    w.m.card_build_preview("cid-1")
    pv = w.store["preview"]
    assert pv["state"] == "refused" and "host memory low" in pv["why"] and pv["why"] == pv["reason"]
    assert pv["kind"] == "transient" and pv["tries"] == 1 and pv["retry_at"] == NOW + 300
    assert any("host memory low" in line and "transient" in line and "next try in" in line for line in w.logs), w.logs


def test_a_permanent_refusal_records_its_reason_and_no_retry_time(bridge, monkeypatch):
    w = _wire(bridge, monkeypatch, replies=[_denied("'pie-js' declares no demo: write compose.demo.yaml in it")])
    w.m.card_build_preview("cid-1")
    pv = w.store["preview"]
    assert pv["state"] == "refused" and "declares no demo" in pv["why"] and pv["kind"] == "permanent"
    assert "retry_at" not in pv and "tries" not in pv


def test_a_lost_answer_is_recorded_with_a_reason_and_is_transient(bridge, monkeypatch):
    w = _wire(bridge, monkeypatch, replies=[None])
    w.m.card_build_preview("cid-1")
    pv = w.store["preview"]
    assert pv["state"] == "lost" and pv["why"] and pv["kind"] == "transient" and pv["retry_at"] == NOW + 300


def test_the_preview_cap_is_a_transient_refusal_with_its_reason(bridge, monkeypatch):
    import rigcore.preview as m                # the real _make_room, over a cap that nothing can free
    store = {"preview": {"project": "p", "state": "wanted", "stack": "s-new", "head": HEAD}}
    monkeypatch.setattr(m._records, "card_load", lambda cid: store)
    monkeypatch.setattr(m, "_running_previews", lambda: [{"cid": "a", "stack": "s-a", "finished": False, "at": "1"}])
    monkeypatch.setattr(m._config, "PREVIEW_MAX", 1)
    monkeypatch.setattr(m, "card_refresh", lambda cid: None)
    monkeypatch.setattr(m._common, "log", lambda *a, **k: None)

    def fake_set(cid, new, extra=None, drop=()):
        for key in drop:
            store["preview"].pop(key, None)
        store["preview"].update(dict(extra or {}, state=new))

    monkeypatch.setattr(m, "_preview_set", fake_set)
    assert m._make_room("cid-2", store["preview"]) is True
    pv = store["preview"]
    assert pv["state"] == "refused" and pv["kind"] == "transient" and "PREVIEW_MAX" in pv["why"] and pv["retry_at"] > 0


def test_consecutive_transient_failures_of_one_head_lengthen_the_wait_and_a_success_clears_it(bridge, monkeypatch):
    w = _wire(bridge, monkeypatch, replies=[_denied(BUSY)] * 4 + [UP])
    waits = []
    for _ in range(4):
        w.store["preview"]["state"] = "wanted"
        w.m.card_build_preview("cid-1")
        waits.append(w.store["preview"]["retry_at"] - NOW)
    assert waits == [300, 900, 2700, 3600]
    w.store["preview"]["state"] = "wanted"
    w.m.card_build_preview("cid-1")
    pv = w.store["preview"]
    assert pv["state"] == "up" and not any(k in pv for k in ("why", "kind", "tries", "retry_at", "reason"))


def test_a_moved_head_starts_the_backoff_again(bridge, monkeypatch):
    w = _wire(bridge, monkeypatch, replies=[_denied(BUSY)] * 2)
    w.m.card_build_preview("cid-1")
    w.store["preview"].update(state="wanted", head="d" * 40)
    w.m.card_build_preview("cid-1")
    assert w.store["preview"]["tries"] == 1 and w.store["preview"]["retry_at"] == NOW + 300


# ---- the automerge condition -------------------------------------------------------------------------------------------------------------

ROW = {"branch": "task/x"}


def test_the_live_case_a_refusal_with_no_reason_and_a_spent_retry_is_raised_again(bridge, monkeypatch):
    """pie-js-43: `refused`, no reason, `rebuild_tried_head` already this head. It must not stay spent."""
    w = _wire(bridge, monkeypatch, state="refused", extra={"rebuild_tried_head": HEAD}, replies=[UP])
    ok, why = w.m.preview_merge_check("cid-1", "components/pie-js", ROW)
    assert ok is True, why
    assert [c[0] for c in w.calls] == ["serve_for"]


def test_a_transient_refusal_waits_for_its_time_then_tries_again_pass_after_pass(bridge, monkeypatch):
    w = _wire(bridge, monkeypatch, state="refused", replies=[_denied(BUSY), _denied(BUSY), _denied(BUSY), UP])
    ok, why = w.m.preview_merge_check("cid-1", "components/pie-js", ROW)       # pass 1: tries, refused again
    assert ok is False and "host memory low" in why and len(w.calls) == 1
    assert w.store["preview"]["retry_at"] == NOW + 300
    w.clock[0] = NOW + 120                                                       # a later pass inside the wait: no new build, says when
    ok, why = w.m.preview_merge_check("cid-1", "components/pie-js", ROW)
    assert ok is False and len(w.calls) == 1 and "host memory low" in why and "~3 хв" in why
    w.clock[0] = NOW + 301                                                       # due: the second try
    ok, why = w.m.preview_merge_check("cid-1", "components/pie-js", ROW)
    assert ok is False and len(w.calls) == 2 and w.store["preview"]["retry_at"] == NOW + 301 + 900
    w.clock[0] = NOW + 301 + 899
    w.m.preview_merge_check("cid-1", "components/pie-js", ROW)
    assert len(w.calls) == 2, "the 15 minute wait is not over"
    w.clock[0] = NOW + 301 + 901                                                 # the third try, 45 min after it
    w.m.preview_merge_check("cid-1", "components/pie-js", ROW)
    assert len(w.calls) == 3 and w.store["preview"]["retry_at"] == NOW + 301 + 901 + 2700
    w.clock[0] = NOW + 301 + 901 + 2701                                          # the fourth comes up
    ok, why = w.m.preview_merge_check("cid-1", "components/pie-js", ROW)
    assert ok is True and len(w.calls) == 4, why


def test_a_permanent_refusal_is_raised_again_once_per_head(bridge, monkeypatch):
    refusal = _denied("'pie-js' declares no demo: write compose.demo.yaml in it")
    w = _wire(bridge, monkeypatch, state="refused", replies=[refusal, refusal])
    ok, why = w.m.preview_merge_check("cid-1", "components/pie-js", ROW)
    assert ok is False and len(w.calls) == 1 and "declares no demo" in why
    w.clock[0] = NOW + 10 * 3600                                                 # however long it waits, the same head is not tried again
    ok, why = w.m.preview_merge_check("cid-1", "components/pie-js", ROW)
    assert ok is False and len(w.calls) == 1 and "declares no demo" in why
    monkeypatch.setattr(w.m._git, "branch_head", lambda cid, project: "e" * 40)  # a new head gets its one try
    w.m.preview_merge_check("cid-1", "components/pie-js", ROW)
    assert len(w.calls) == 2


def test_a_failed_build_on_the_code_is_raised_again_once_per_head(bridge, monkeypatch):
    broken = {"output": "error TS2304: Cannot find name 'x'\nthe demo did not build or start (exit 1)", "exit_code": 1}
    w = _wire(bridge, monkeypatch, state="failed", replies=[broken])
    ok, why = w.m.preview_merge_check("cid-1", "components/pie-js", ROW)
    assert ok is False and "TS2304" in why and w.store["preview"]["kind"] == "permanent"
    w.clock[0] = NOW + 99999
    w.m.preview_merge_check("cid-1", "components/pie-js", ROW)
    assert len(w.calls) == 1


def test_a_failed_build_that_timed_out_on_the_network_is_backed_off_not_spent(bridge, monkeypatch):
    hiccup = {"output": "failed to solve: dial tcp 1.2.3.4:443: i/o timeout\nthe demo did not build or start (exit 1)", "exit_code": 1}
    w = _wire(bridge, monkeypatch, state="failed", replies=[hiccup, UP])
    ok, _why = w.m.preview_merge_check("cid-1", "components/pie-js", ROW)
    assert ok is False and w.store["preview"]["kind"] == "transient"
    w.clock[0] = NOW + 400
    ok, why = w.m.preview_merge_check("cid-1", "components/pie-js", ROW)
    assert ok is True, why


def test_the_standing_owner_card_names_the_refusal_reason(bridge, monkeypatch):
    w = _wire(bridge, monkeypatch, state="refused", replies=[_denied(BUSY)])
    ok, why = w.m.preview_merge_check("cid-1", "components/pie-js", ROW)
    assert ok is False
    checks = [("прогін і рев'ю (ворота)", True, "ok"), ("прев'ю components/pie-js", ok, why)]
    row = {}
    policy.automerge_track_failure(row, "c16b71e:ok", checks, now=0)
    policy.automerge_track_failure(row, "c16b71e:ok", checks, now=policy.AUTOMERGE_BLOCK_AFTER_S)
    assert "host memory low" in row["automerge_blocked"]["why"] and "refused" in row["automerge_blocked"]["why"]
