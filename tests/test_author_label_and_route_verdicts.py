"""rig-review-2026-10-13-author-model-label-is-wrong-in-20-of-27-rounds and
rig-model-2026-10-13-rate-author-routes-by-first-round-review-verdicts.

The author of a reviewed head is the model that served the turns since the previous round landed, not the room's whole-run
dominant model (right in 7 of 27 rounds); the reviewer must differ from every model with a real share of those turns; and the
first landed round of each task is filed per author route, with a shadow demotion mark for a route that is clearly low.
"""
import contextlib
import importlib
import json
import sys

import conftest
import pytest
from test_reviewer_independence import INDEX, TIERS, _stub_landing

BEFORE = "d2bdbf93"        # installed line before this change: the author label was the whole-room dominant model
NEM = "nvidia_nim/nvidia/nemotron-3-super-120b-a12b"
KIMI = "nvidia_nim/moonshotai/kimi-k3"
T0 = 1_760_000_000.0


def at(offset):
    """A spend-log `startTime` string `offset` seconds after T0."""
    import datetime
    return datetime.datetime.fromtimestamp(T0 + offset, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.123000+00:00")


def calls(model, offsets, ok=True):
    return [{"served": model, "t": at(o), "ok": ok} for o in offsets]


# a room that ran 10 turns on nemotron, was reviewed at T0+1000, then ran 6 turns on kimi (and 3 failed kimi calls)
ROWS = calls(NEM, range(0, 1000, 100)) + calls(KIMI, range(1100, 1700, 100)) + calls(KIMI, [1750, 1760, 1770], ok=False)
SECOND = {"review_rounds_history": [{"round": 1, "at": T0 + 1000, "verdict": "changes"}]}


@contextlib.contextmanager
def old_rigcore(tmp_path):
    """rigcore as it stood at BEFORE, imported fresh; path and module cache restored afterwards."""
    saved = list(sys.path)
    try:
        conftest.load_rigcore_at(BEFORE, tmp_path)
    except AssertionError as error:                                  # the base commit is not in this checkout
        pytest.skip(str(error))
    try:
        yield importlib
    finally:
        sys.path[:] = saved
        conftest._purge_rigcore()


@pytest.fixture
def ind(bridge):
    import rigcore.review.independence as module
    return module


@pytest.fixture
def rr(bridge):
    import rigcore.review.routerating as module
    return module


# ------------------------------------------------------------------------------------ the label

def test_the_author_is_who_served_the_turns_since_the_last_round(ind):
    served = ind.author_served("c1", SECOND, TIERS, rows_fn=lambda alias: ROWS, now=T0 + 2000)
    assert (served["model"], served["source"], served["calls"]) == (KIMI, "spend", 6)
    assert served["shares"] == {KIMI: 1.0}
    # what the label used to say: the whole run's dominant model
    assert ind.dominant_model(ind.served_counts(ROWS))[0] == NEM


def test_a_first_round_reads_the_whole_room_and_a_mixed_window_carries_both_shares(ind):
    served = ind.author_served("c1", {}, TIERS, rows_fn=lambda alias: ROWS, now=T0 + 2000)
    assert served["model"] == NEM and served["shares"] == {NEM: 0.625, KIMI: 0.375}


def test_a_window_with_no_call_falls_back_to_the_whole_room_and_says_so(ind):
    served = ind.author_served("c1", SECOND, TIERS, rows_fn=lambda alias: calls(NEM, range(0, 900, 100)), now=T0 + 2000)
    assert (served["model"], served["source"]) == (NEM, "spend, whole room")


def test_a_void_round_does_not_close_the_window(ind):
    row = {"review_rounds_history": [{"round": 1, "at": T0 + 1000, "verdict": "changes"},
                                     {"round": 2, "at": T0 + 1500, "verdict": "none", "void": True}]}
    assert ind.last_round_at(row) == T0 + 1000
    assert ind.last_round_at({}) is None


def test_a_spend_time_is_read_with_z_an_offset_or_none_at_all(ind):
    assert ind.spend_epoch("2026-10-18T10:00:00Z") == ind.spend_epoch("2026-10-18T12:00:00+02:00") == ind.spend_epoch("2026-10-18T10:00:00")
    assert ind.spend_epoch("garbage") is None and ind.spend_epoch(None) is None and ind.spend_epoch(5) == 5.0


def test_rows_with_no_time_never_count_in_a_window(ind):
    assert ind.served_counts([{"served": "m", "ok": True}], since=1.0) == {}
    assert ind.served_counts([{"served": "m", "ok": True}]) == {"m": 1}


def test_the_old_label_was_the_whole_room_dominant_model(tmp_path):
    """Regression: before the change a room that switched from nemotron to kimi after round 1 was labelled nemotron."""
    with old_rigcore(tmp_path) as importlib:
        old = importlib.import_module("rigcore.review.independence")
        assert old.author_model("c1", SECOND, TIERS, rows_fn=lambda alias: ROWS) == (NEM, "spend")


def answering(ind, pick):
    """The model that answers a pick: the chain reader when the head is not who answers (d9d87f6f0, efec8b9ca: the reviewer room walks past an author head)."""
    return ind.canonical(pick.get("chain_reader") or pick["model"], INDEX)


def test_the_reviewer_differs_from_every_model_with_a_real_share(ind):
    alone = ind.choose_reviewer_lane(NEM, TIERS, INDEX)
    assert alone["lane"] == "strong" and alone["model"] == KIMI
    mixed = ind.choose_reviewer_lane(NEM, TIERS, INDEX, also_authors=[KIMI])
    assert answering(ind, mixed) != ind.canonical(KIMI, INDEX) and mixed["same_model"] is False
    # the same model under the other lane's spelling is still the author
    assert answering(ind, ind.choose_reviewer_lane("kimi-k3", TIERS, INDEX, also_authors=[NEM])) != ind.canonical(KIMI, INDEX)


def test_pick_for_task_judges_independence_by_the_served_mix_and_returns_the_shares(ind):
    pick = ind.pick_for_task("c1", {}, tiers=TIERS, index=INDEX, rows_fn=lambda alias: ROWS)
    assert pick["author_model"] == NEM and pick["author_shares"] == {NEM: 0.625, KIMI: 0.375}
    assert answering(ind, pick) != ind.canonical(KIMI, INDEX) and not pick["same_model"] and pick["author_source"] == "spend"
    small = calls(NEM, range(0, 1000, 100)) + calls(KIMI, [1100])        # 9% kimi: below the share that makes an author
    assert ind.pick_for_task("c1", {}, tiers=TIERS, index=INDEX, rows_fn=lambda alias: small)["model"] == KIMI


def test_a_round_records_the_shares_and_the_dominant_one(bridge):
    _stub_landing(bridge)
    bridge.module.save_goal("a1", {"branch": "task/x", "projects": ["demo"], "task": "t"})
    pick = {"lane": "strong", "model": "m", "author_model": NEM, "same_model": False, "reason": "independent",
            "author_source": "spend", "author_shares": {NEM: 0.625, KIMI: 0.375}}
    bridge.module.land_review_round("a1", "strong", bridge.module.VERDICT_OK, [], "t", pick=pick)
    entry = bridge.module.recall_goal("a1")["review_rounds_history"][0]
    assert entry["author_shares"] == {NEM: 0.625, KIMI: 0.375} and entry["author_share"] == 0.625
    assert entry["author_source"] == "spend"


# ------------------------------------------------------------------------------------ the first-round filing

def pick_of(model=NEM, source="spend"):
    return {"lane": "strong", "model": "m", "author_model": model, "same_model": False, "reason": "independent",
            "author_source": source, "author_shares": {model: 1.0}}


def test_the_first_landed_round_is_filed_once_with_its_route_and_check(bridge):
    _stub_landing(bridge)
    bridge.module.save_goal("f1", {"branch": "task/x", "projects": ["demo"], "task": "t", "check_cmd": "pytest -q"})
    findings = [{"severity": "major", "where": "app/a.py:11", "what": "divides by zero"}]
    bridge.module.land_review_round("f1", "strong", bridge.module.VERDICT_CHANGES, findings, "t", pick=pick_of())
    first = bridge.module.recall_goal("f1")["first_round_review"]
    assert first["verdict"] == "changes" and first["served"] == NEM and first["check"] is True and first["share"] == 1.0
    assert first["route"] == "nemotron3super120ba12b"
    bridge.module.land_review_round("f1", "strong", bridge.module.VERDICT_OK, [], "t", pick=pick_of(KIMI))
    row = bridge.module.recall_goal("f1")
    assert row["review_rounds"] == 2 and row["first_round_review"]["verdict"] == "changes" and row["first_round_review"]["served"] == NEM


def test_a_guessed_author_a_void_round_or_a_broken_base_is_not_filed(rr):
    entry = {"verdict": "changes", "at": T0}
    assert not rr.note_first_round({"review_rounds": 1}, entry, pick_of(source="lane head"))
    assert not rr.note_first_round({"review_rounds": 1}, dict(entry, void=True), pick_of())
    assert not rr.note_first_round({"review_rounds": 1}, dict(entry, base_broken=True), pick_of())
    assert not rr.note_first_round({"review_rounds": 1}, dict(entry, verdict="diagnosis"), pick_of())
    assert not rr.note_first_round({"review_rounds": 2}, entry, pick_of())            # an heir's carried count
    assert not rr.note_first_round({"review_rounds": 1}, entry, None)
    prow = {"review_rounds": 1, "check_read": True}
    assert rr.note_first_round(prow, entry, pick_of()) and prow["first_round_review"]["check"] is False
    prow = {"review_rounds": 1}
    rr.note_first_round(prow, entry, pick_of())
    assert prow["first_round_review"]["check"] is None                                 # the task file was never read


# ------------------------------------------------------------------------------------ the store and the guard

def rows_for(route, oks, check, rooms=6, start=0):
    """len(oks) first-round rows for `route` spread over `rooms` rooms; oks is a string of o (ok) and c (changes)."""
    return [{"id": "r%d" % ((start + i) % rooms), "task": "t%d-%s" % (start + i, route), "at": T0 - i * 3600.0,
             "verdict": "ok" if v == "o" else "changes", "route": route, "served": route, "check": check}
            for i, v in enumerate(oks)]


def test_wilson_bound_separates_the_measured_cases(rr):
    assert rr.wilson_upper(1, 14) < 0.35 < rr.wilson_upper(7, 9)
    assert rr.wilson_upper(0, 10) < 0.35 and rr.wilson_upper(0, 0) == 1.0 and rr.wilson_upper(0, 4) > 0.35


def test_a_clearly_low_route_is_marked_in_its_stratum_only(rr):
    rows = rows_for("slow", "occcccccccccc", False) + rows_for("slow", "ooooo", True, start=50) \
        + rows_for("fine", "ooooocooooooc", False, start=100)
    doc = rr.summarize(rr.merge_rows(rows, [], T0), T0)
    assert doc["demote"] == {"check": [], "no-check": ["slow"]}
    assert doc["routes"]["slow"]["no-check"]["n"] == 13 and doc["routes"]["slow"]["no-check"]["ok"] == 1
    assert doc["routes"]["slow"]["all"]["n"] == 18 and doc["routes"]["fine"]["no-check"]["ok_rate"] > 0.8
    assert doc["mode"] == "shadow"


def test_too_few_rounds_or_rooms_never_mark_a_route(rr):
    few = rr.summarize(rows_for("r", "cccccccc", False), T0)                       # 8 rounds
    assert few["demote"]["no-check"] == []
    one_room = rr.summarize(rows_for("r", "cccccccccccc", False, rooms=5), T0)      # 12 rounds in 5 rooms
    assert one_room["routes"]["r"]["no-check"]["rooms"] == 5 and one_room["demote"]["no-check"] == []
    unknown = rr.summarize(rows_for("r", "cccccccccccc", None), T0)                  # check never read: counted in all only
    assert unknown["routes"]["r"]["all"]["n"] == 12 and unknown["demote"] == {"check": [], "no-check": []}


def test_rows_older_than_the_window_do_not_count_and_an_heirs_copy_is_one_row(rr):
    old = rows_for("r", "cccccccccccc", False)
    for row in old:
        row["at"] -= 40 * 86400
    assert rr.summarize(old, T0)["routes"] == {}
    parent = rows_for("r", "c", False)
    heir = [dict(parent[0], id="heir0000")]
    assert len(rr.merge_rows(parent, heir, T0)) == 1


def test_an_older_record_is_rebuilt_from_its_first_round_with_the_spend_author(rr):
    rec = {"task": "t1", "check_cmd": "x", "review_rounds_history": [
        {"round": 1, "at": T0, "verdict": "changes", "author_model": "lane-name-guess"}]}
    row = rr.row_from_record("abcdef0123", rec, lambda cid, r, until: {"model": NEM, "share": 0.9})
    assert (row["route"], row["verdict"], row["check"], row["src"], row["id"]) == ("nemotron3super120ba12b", "changes", True, "spend", "abcdef01")
    assert rr.row_from_record("abcdef0123", rec, lambda *a: None) is None          # the spend log cannot say: no row
    assert rr.row_from_record("abcdef0123", rec) is None                           # the lane label is never trusted
    void = {"task": "t", "review_rounds_history": [{"round": 1, "at": T0, "verdict": "none", "void": True}]}
    assert rr.row_from_record("c", void, lambda *a: {"model": "m"}) is None
    kept = {"task": "t1", "first_round_review": {"verdict": "ok", "at": T0, "route": "kimik3", "served": KIMI, "check": False}}
    assert rr.row_from_record("c", kept)["route"] == "kimik3"


def test_the_planners_read_point_is_empty_in_shadow_and_with_a_stale_file(rr, tmp_path):
    path = str(tmp_path / "route-verdicts.json")
    assert rr.demoted_routes("no-check", path, now=T0) == []                          # no file
    rows = rows_for("slow", "occcccccccccc", False)
    rr.save_verdict_store(rr.summarize(rows, T0, mode="shadow"), path)
    assert rr.demoted_routes("no-check", path, now=T0) == []
    rr.save_verdict_store(rr.summarize(rows, T0, mode="enforce"), path)
    assert rr.demoted_routes("no-check", path, now=T0 + 3600) == ["slow"]
    assert rr.demoted_routes("check", path, now=T0 + 3600) == [] and rr.demoted_routes("other", path, now=T0 + 3600) == []
    assert rr.demoted_routes("no-check", path, now=T0 + 3 * 86400) == []              # stale: no evidence
    assert json.load(open(path))["thresholds"] == {"min_rounds": 10, "min_rooms": 6, "wilson_upper_below": 0.35}


def test_a_route_is_matched_by_its_canonical_name_across_spellings(rr, tmp_path):
    path = str(tmp_path / "rv.json")
    route = rr.route_of(NEM, INDEX)
    rr.save_verdict_store(rr.summarize(rows_for(route, "occcccccccccc", False), T0, mode="enforce"), path)
    assert rr.is_demoted("nvidia/nemotron-3-super-120b-a12b:free", "no-check", path, INDEX, now=T0)
    assert not rr.is_demoted(KIMI, "no-check", path, INDEX, now=T0)


# ------------------------------------------------------------------------------------ the spend log from a process with no key

def test_a_process_without_the_management_key_gets_the_author_from_the_panel(ind, monkeypatch):
    """Measured 2026-10-18: every live pick said "per lane head" - the bridge container holds no management key, so its spend
    read failed. The rows now come from the panel's `/api/room-served`."""
    monkeypatch.setattr(ind, "fetch_spend_rows", lambda alias, days=3, call=None: None)
    monkeypatch.setattr(ind, "fetch_spend_rows_via_panel", lambda cid, days=3, get=None: ROWS)
    monkeypatch.setattr(ind, "room_alias", lambda cid, row: "room-c1-t")
    served = ind.author_served("c1", SECOND, TIERS, now=T0 + 2000)
    assert (served["model"], served["source"]) == (KIMI, "spend")


def test_the_panel_read_sends_the_room_and_the_token_and_survives_a_refusal(ind, monkeypatch, tmp_path):
    token = tmp_path / "panel-token"
    token.write_text("secret-value\n")
    monkeypatch.setattr(ind._config, "PANEL_BASE_URL", "http://panel.test:8099/")
    monkeypatch.setattr(ind._config, "PANEL_TOKEN_FILE", str(token))
    seen = []

    def get(url, headers):
        seen.append((url, headers))
        return {"rows": ROWS}

    assert ind.fetch_spend_rows_via_panel("c1c1c1c1-aaaa", days=5, get=get) == ROWS
    assert seen[0][0] == "http://panel.test:8099/api/room-served?cid=c1c1c1c1-aaaa&days=5"
    assert seen[0][1] == {"X-Panel-Token": "secret-value"}

    def refuse(url, headers):
        raise OSError("401")

    assert ind.fetch_spend_rows_via_panel("c1", get=refuse) is None
    assert ind.fetch_spend_rows_via_panel("c1", get=lambda u, h: {"error": "x"}) is None
    monkeypatch.setattr(ind._config, "PANEL_BASE_URL", "")
    assert ind.fetch_spend_rows_via_panel("c1", get=get) is None                      # no panel configured


def test_spend_rows_for_reads_directly_when_it_can_and_through_the_panel_when_it_cannot(ind, monkeypatch):
    monkeypatch.setattr(ind, "fetch_spend_rows", lambda alias, days=3, call=None: [{"served": "direct"}] if alias == "a" else None)
    monkeypatch.setattr(ind, "fetch_spend_rows_via_panel", lambda cid, days=3, get=None: [{"served": "panel"}])
    assert ind.spend_rows_for("c", {}, "a") == [{"served": "direct"}]
    assert ind.spend_rows_for("c", {}, "b") == [{"served": "panel"}]
    assert ind.spend_rows_for("c", {}, "") == [{"served": "panel"}]
    monkeypatch.setattr(ind, "fetch_spend_rows", lambda alias, days=3, call=None: [])   # a room with no call is an answer, not a miss
    assert ind.spend_rows_for("c", {}, "b") == []


def test_the_panel_route_answers_from_the_record_only_and_refuses_what_it_cannot_serve(ind, tmp_path, monkeypatch):
    monkeypatch.setattr(ind, "room_alias", lambda cid, row: "room-%s-%s" % (cid[:8], row.get("task")))
    cid = "abcdef01-2345-6789-abcd-ef0123456789"
    (tmp_path / ("%s.goal.json" % cid)).write_text(json.dumps({"task": "t1", "projects": ["demo"]}))
    gateway_rows = {"data": [{"model": NEM, "startTime": at(5), "metadata": {"status": "success"}},
                             {"model": KIMI, "startTime": at(9), "metadata": {"status": "failure"}}], "total_pages": 1}
    asked = []

    def call(query, timeout=0):
        asked.append(query)
        return gateway_rows

    body, code = ind.room_served_answer(cid, "3", str(tmp_path), call=call)
    assert code == 200 and body == {"rows": [{"served": NEM, "t": at(5), "ok": True, "lane": ""}, {"served": KIMI, "t": at(9), "ok": False, "lane": ""}]}
    assert "key_alias=room-abcdef01-t1" in asked[0]                                    # derived from the record, not from the caller
    assert ind.room_served_answer("../etc/passwd", "3", str(tmp_path))[1] == 400
    assert ind.room_served_answer("deadbeef-0000", "3", str(tmp_path))[1] == 404
    assert ind.room_served_answer(cid, "junk", str(tmp_path), call=call)[1] == 200      # a bad `days` is the default

    def down(query, timeout=0):
        raise OSError("gateway down")

    assert ind.room_served_answer(cid, "3", str(tmp_path), call=down)[1] == 502


def test_review_server_wires_the_panel_route(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    assert rs.room_served_answer("not a cid", "3")[1] == 400
    source = open(conftest.REVIEW_SERVER_PATH, encoding="utf-8").read()
    assert 'parts.path == "/api/room-served"' in source
