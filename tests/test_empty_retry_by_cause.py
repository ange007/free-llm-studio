"""`cause.decide` and `ladder.retry_lane`: an empty room is retried on the next rung ONCE, never by a clock (design 6.2, 2026-10-15).

An empty has its own counter (`editsig`), never moves `model_failures`/`ladder_state` (a recorded failure on the strong rung would say `split` and send the
task to the splitter), and never takes the paid rung. The retry's start lane is `ladder.retry_lane`, asked first by the dispatcher's `attempt_lane`.
"""
import json
import time

import conftest  # noqa: F401
from rigcore.common import cause, editsig, ladder, parked

NOW = 5_000_000.0


def decide(kind, gate="none", **ledger):
    return cause.decide_end(kind, gate, ledger, NOW)


# ------------------------------------------------------------------------------------------------------- retry_lane

def test_the_first_empty_on_the_code_lane_retries_on_strong_and_an_empty_on_strong_is_the_owners():
    assert ladder.retry_lane("code", "strong", 1) == "strong"
    assert ladder.retry_lane("litellm_proxy/code-fb2", "strong", 1) == "strong"
    assert ladder.retry_lane("strong", "strong", 1) == ""
    assert ladder.retry_lane("reasoning", "reasoning", 1) == "" and ladder.retry_lane("reasoning", "strong", 1) == ""
    assert ladder.retry_lane("code", "strong", 2) == "", "a second empty for the file version is the owner's"


def test_an_empty_never_takes_the_paid_or_the_last_chance_rung():
    assert ladder.retry_lane("code", ladder.LAST_CHANCE_LANE, 1) == ""
    assert ladder.retry_lane("code", ladder.PAID_LANE, 1) == ""
    assert ladder.retry_lane(ladder.LAST_CHANCE_LANE, "strong", 1) == ""
    assert ladder.retry_lane(ladder.PAID_LANE, "strong", 1) == ""
    assert ladder.retry_lane("code", "", 1) == ""


def test_lanes_that_resolve_to_the_same_links_collapse():
    code = [("code", "svc-a"), ("code-fb1", "svc-b")]
    assert ladder.links_collapsed(code, [("strong", "svc-b"), ("strong-fb1", "svc-a")]) is True
    assert ladder.links_collapsed(code, [("strong", "svc-c")]) is False
    assert ladder.links_collapsed(code, []) is True, "no strong links at all: a retry would be no attempt"
    assert ladder.links_collapsed([], [("strong", "svc-c")]) is False


# ------------------------------------------------------------------------------------------------------- decide

def test_the_first_empty_is_one_retry_with_no_clock():
    got = decide(cause.EMPTY, empties=1, top_rung=False)
    assert got["action"] == cause.RETRY_RUNG and got["park_kind"] == ""


def test_a_second_empty_an_empty_on_the_top_rung_or_collapsed_lanes_are_the_owners():
    for ledger in (dict(empties=2), dict(empties=1, top_rung=True), dict(empties=1, collapsed=True)):
        got = decide(cause.EMPTY, **ledger)
        assert got["action"] == cause.OWNER and got["park_kind"] == cause.PARK_EMPTY
    assert "same links" in decide(cause.EMPTY, empties=1, collapsed=True)["why"]


def test_work_and_a_green_gate_is_nobodys_failure_and_a_red_one_is_a_fix_round_then_the_next_rung():
    assert decide(cause.COMMITTED, cause.OK)["action"] == cause.NONE
    for gate in cause.GATE_FIX:
        assert decide(cause.COMMITTED, gate)["action"] == cause.FIX_ROUND
        assert decide(cause.COMMITTED, gate, fix_spent=True)["action"] == cause.NEXT_RUNG


def test_a_named_test_that_is_missing_is_a_note_once_and_a_park_on_a_second_head():
    assert decide(cause.COMMITTED, cause.NAMED_TEST_MISSING, check_heads=1)["action"] == cause.FIX_ROUND
    two = decide(cause.COMMITTED, cause.NAMED_TEST_MISSING, check_heads=2)
    assert two["action"] == cause.OWNER and two["park_kind"] == cause.PARK_CHECK_UNMEASURABLE


def test_a_rig_fault_is_a_notice_and_a_merge_refused_for_another_reason_stays_the_owners_card():
    assert decide(cause.COMMITTED, cause.RIG_UNMEASURED)["action"] == cause.NOTICE
    refused = decide(cause.COMMITTED, cause.MERGE_REFUSED_OTHER)
    assert refused["action"] == cause.OWNER and refused["park_kind"] == "", "a card, not a park"


def test_superseded_and_deferred_have_no_mark_no_hold_no_card():
    assert decide(cause.SUPERSEDED)["action"] == cause.NONE
    assert decide(cause.DEFERRED)["action"] == cause.WAIT_LOOK


def test_unknown_is_read_again_until_24_hours_with_the_watcher_up_and_the_clock_stands_still_when_it_is_down():
    assert decide(cause.UNKNOWN, watcher_up=True, unknown_since=NOW - 3600)["action"] == cause.REREAD
    late = decide(cause.UNKNOWN, watcher_up=True, unknown_since=NOW - cause.UNREAD_PARK_S - 1)
    assert late["action"] == cause.OWNER and late["park_kind"] == cause.PARK_UNREAD
    assert decide(cause.UNKNOWN, watcher_up=True, unknown_since=NOW - cause.UNREAD_PARK_S - 1, paused_s=7200)["action"] == cause.REREAD
    assert decide(cause.UNKNOWN, watcher_up=False, unknown_since=NOW - 10 * cause.UNREAD_PARK_S)["action"] == cause.NOTICE


def test_the_caps_turn_a_retry_or_a_fix_round_into_the_owners_turn():
    per_version = decide(cause.EMPTY, empties=1, version_rooms=cause.ATTEMPTS_PER_SIG)
    assert (per_version["action"], per_version["park_kind"]) == (cause.OWNER, cause.PARK_ATTEMPTS)
    per_day = decide(cause.COMMITTED, cause.RED, day_rooms=cause.ATTEMPTS_PER_DAY)
    assert (per_day["action"], per_day["park_kind"]) == (cause.OWNER, cause.PARK_ATTEMPTS_DAY)
    assert decide(cause.COMMITTED, cause.OK, day_rooms=99)["action"] == cause.NONE, "nothing starts, nothing is capped"


def test_the_empty_reason_names_the_rooms_and_the_claim_against_the_tree():
    rooms = [{"cid": "6296c655", "claim": "updated package.json"}, {"cid": "aaaa1111", "claim": ""}]
    text = cause.empty_reason(rooms)
    assert "6296c655, aaaa1111" in text and "clean" in text
    assert "updated package.json" in cause.empty_reason(rooms[:1])


# ------------------------------------------------------------------------------------------------------- the gate

def test_the_gate_is_read_from_the_check_fields_never_from_the_merge_why_sentence():
    base = {"check_cmd": "pytest t", "review_verdict": "ok", "merge_ok": False}
    refused = dict(base, check_green=True, merge_why="consumer check unverified: not measured")
    assert cause.gate_of(refused) == cause.MERGE_REFUSED_OTHER, "an 'unverified' consumer check is the owner's, never a fix round"
    assert cause.gate_of(dict(base, check_green=False)) == cause.RED
    assert cause.gate_of(dict(base, review_verdict="changes", check_green=True)) == cause.REVIEW_CHANGES
    assert cause.gate_of(dict(base, check_green=True, merge_ok=True)) == cause.OK
    assert cause.gate_of({}) == cause.NO_GATE
    assert cause.gate_of({"merge_ok": False}) == cause.NO_GATE and cause.gate_of({"merge_ok": False, "review_verdict": ""}) == cause.NO_GATE, "a merge not yet possible is not a refusal for the owner"


def test_a_named_test_missing_needs_the_code_the_gate_sets_and_a_check_that_is_not_a_stage_0_runs_or_measures():
    unmeasured = {"check_cmd": "pytest t", "check_state": "unmeasured", "check_cause": cause.NAMED_TEST_MISSING}
    assert cause.gate_of(unmeasured) == cause.NAMED_TEST_MISSING
    assert cause.gate_of(dict(unmeasured, check_expect="runs")) == cause.RIG_UNMEASURED
    assert cause.gate_of(dict(unmeasured, check_expect="measures")) == cause.RIG_UNMEASURED
    assert cause.gate_of({"check_cmd": "pytest t", "check_state": "unmeasured"}) == cause.RIG_UNMEASURED, "a retired tree is the rig's"


# ------------------------------------------------------------------------------------------------------- the ladder is not touched

def test_an_empty_never_moves_the_ladder(tmp_path):
    """Two empties for a file version are counted in the empties store; no goal record changes, so `ladder_end` never says `split`."""
    folder = str(tmp_path)
    editsig.observe(folder, "demo", "t1", "h1", now=1)
    editsig.note_empty(folder, "demo", "t1", "aaaaaaaa-1", "said x", now=2, lane="code")
    editsig.note_empty(folder, "demo", "t1", "bbbbbbbb-2", "said x", now=3, lane="strong")
    rows = [{"_cid": "aaaaaaaa-1", "task": "t1", "project": "demo", "created": "2026-10-14T10:00:00Z", "model_ladder": {"lanes": ["code", "strong"]}},
            {"_cid": "bbbbbbbb-2", "task": "t1", "project": "demo", "created": "2026-10-14T11:00:00Z", "model_ladder": {"lanes": ["code", "strong"]}}]
    assert parked.ladder_end(rows, "demo", "t1") == ("", "")
    assert parked.newest_rejected(rows, "demo", "t1") is None
    assert [f for f in tmp_path.iterdir() if f.name.endswith(".goal.json")] == []


# ------------------------------------------------------------------------------------------------------- attempt_lane

def test_the_dispatcher_starts_the_retry_of_an_empty_room_on_the_strong_rung(review_server, tmp_path, monkeypatch):
    rs = review_server
    task = tmp_path / "small.md"
    task.write_text("Fix the label on the checkout page.", encoding="utf-8")
    snaps = tmp_path / "snaps"
    snaps.mkdir()
    monkeypatch.setattr(rs, "SNAP_DIR", str(snaps))
    monkeypatch.setattr(rs, "litellm_key", lambda: "k")
    monkeypatch.setattr(rs._gateway, "litellm_tiers", lambda url=None, key=None: [{"alias": "code"}, {"alias": "strong"}, {"alias": "plan", "costs": True}])
    rows = [{"_cid": "aaaaaaaa-1111", "task": "t1", "projects": ["demo"], "created": "2026-10-14T10:00:00Z"}]
    monkeypatch.setattr(rs._parked, "load_rows", lambda folder: rows)
    editsig.observe(str(snaps), "demo", "t1", "h1", now=1)
    assert rs.attempt_lane("demo", "t1", str(task))[0] == "code", "no empty on record: the first rung"
    editsig.note_empty(str(snaps), "demo", "t1", "aaaaaaaa-1111", "claim", now=2, lane="code")
    lane, why = rs.attempt_lane("demo", "t1", str(task))
    assert lane == "strong" and "left nothing" in why
    editsig.note_empty(str(snaps), "demo", "t1", "bbbbbbbb-2222", "claim", now=3, lane="strong")
    rows.append({"_cid": "bbbbbbbb-2222", "task": "t1", "projects": ["demo"], "created": "2026-10-14T11:00:00Z"})
    assert rs.attempt_lane("demo", "t1", str(task))[0] == "code", "a second empty is the owner's (a park holds the task); the ladder says nothing new"
    monkeypatch.setattr(rs._gateway, "litellm_tiers", lambda url=None, key=None: [{"alias": "code"}])
    editsig.observe(str(snaps), "demo", "t2", "h", now=1)
    rows.append({"_cid": "cccccccc-3333", "task": "t2", "projects": ["demo"], "created": "2026-10-14T12:00:00Z"})
    editsig.note_empty(str(snaps), "demo", "t2", "cccccccc-3333", "", now=2, lane="code")
    assert rs.attempt_lane("demo", "t2", str(task))[0] == "code", "a strong lane the gateway does not serve is never chosen"


def test_a_cleared_on_resets_the_empty_counter_so_the_retry_is_the_first_again(tmp_path):
    folder = str(tmp_path)
    editsig.observe(folder, "demo", "t1", "h1", now=1)
    editsig.note_empty(folder, "demo", "t1", "aaaaaaaa", "", now=10, lane="code")
    editsig.cleared_used(folder, "demo", "t1", "2026-10-15", now=time.time())
    assert editsig.empties_in(editsig.read_sig_store(folder, editsig.SIGS_FILE)["demo/t1"]) == 0
    json.dumps(editsig.read_sig_store(folder, editsig.CLEARED_FILE))
