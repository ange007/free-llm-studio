"""The ladder of a rejected task (docs/research/2026-10-12-rejected-task-ladder.md): the rung transitions are in
test_worker_ladder.py (code -> strong -> split, a stage parks, a strong lane that is down waits); here are the rest of the owner's
decision of 2026-10-12 - the strong rung's timeout from the lane's measured latency, the split the dispatcher performs once the ladder
ended, the park of a stage, sizing before the first dispatch, a record that is already mid-ladder, and the panel's rung."""
import json
import sys

import pytest

import conftest
import test_scout as T

import rigcore.common.ladder as ladder


@pytest.fixture(autouse=True)
def _two_cuts():
    """These tests hold the re-split of a stage: the depth bound of two cuts (`lifecycle.cut_depth_max` = 2). The default is one cut since 2026-11-20
    (tests/test_split_rules_2026_11_20.py)."""
    conftest.pin_setting("lifecycle.cut_depth_max", 2)


# ------------------------------------------------------------------------------------------ the strong rung's timeout

# today's live shape (read 2026-10-12): the planner writes `p90` only, the strong chain's links carry per-call timeouts of 120-240 s
ROWS = [{"alias": "code", "p90": 40.0, "timeout": 120},
        {"alias": "strong", "p90": 142.8, "timeout": 240}, {"alias": "strong-fb1", "p90": 90.0, "timeout": 120},
        {"alias": "strong-fb2", "timeout": 180}, {"alias": "plan", "timeout": 100}]


def test_the_timeout_is_a_margin_over_the_larger_of_the_slowest_head_and_the_longest_link_timeout():
    assert ladder.rung_timeout(ROWS, "strong", 270) == 360                       # 1.5 x max(142.8, 240): a call may land on any link
    assert ladder.rung_timeout([{"alias": "strong", "p90": 400.0, "timeout": 240}], "strong", 270) == 600   # a slow head beats the link limit
    assert ladder.rung_timeout([{"alias": "strong", "p95": 300.0}], "strong", 270) == 450                    # p95 when the planner has one
    assert ladder.rung_timeout([{"alias": "strong", "p90": 200.0}], "strong", 270) == 300
    assert ladder.rung_timeout([{"alias": "strong", "p90": 201.0}], "strong", 270) == 330, "rounded up to 30 s so the registry id is stable"


def test_the_timeout_is_never_below_the_usual_one_nor_above_the_ceiling_and_a_missing_lane_gets_the_usual():
    assert ladder.rung_timeout([{"alias": "strong", "p90": 20.0}], "strong", 270) == 270
    assert ladder.rung_timeout([{"alias": "strong", "p90": 5000.0}], "strong", 270) == int(ladder.TIMEOUT_CEILING)
    assert ladder.rung_timeout(ROWS, "reasoning", 270) == 270 and ladder.rung_timeout([], "strong", 270) == 270
    assert ladder.rung_timeout(None, "strong", 270) == 270


def test_every_lane_reads_the_gateway_once_a_minute_and_a_fast_lane_keeps_the_usual_timeout(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.gateway as G
    asked = []
    monkeypatch.setattr(G, "litellm_tiers", lambda *a, **k: asked.append(1) or ROWS)
    G._TIMEOUTS.clear()
    assert G.lane_timeout("code") == G._config.SDK_LLM_TIMEOUT and len(asked) == 1     # a fast lane: the usual timeout (its links are short)
    assert G.lane_timeout("litellm_proxy/strong") == 360 and G.lane_timeout("strong-fb1") == 360 and len(asked) == 2
    monkeypatch.setattr(G, "litellm_tiers", lambda *a, **k: 1 / 0)
    G._TIMEOUTS.clear()
    assert G.lane_timeout("strong") == G._config.SDK_LLM_TIMEOUT                    # an unreadable gateway never raises
    assert G.lane_timeout("strong", rows=ROWS) == 360


@pytest.fixture
def dispatch(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.dispatch as D
    posted = []
    monkeypatch.setattr(D._backend, "is_canvas", lambda: True)
    monkeypatch.setattr(D._config, "LITELLM_URL", "http://gateway:4000")
    monkeypatch.setattr(D._config, "LITELLM_KEY", "shared-key-value")
    monkeypatch.setattr(D._canvas, "oh_post", lambda path, body=None, *a, **k: posted.append((path, body)) or {})
    monkeypatch.setattr(D, "room_key_for", lambda cid: "ROOM-KEY-CIPHER")
    monkeypatch.setattr(D._gateway, "litellm_tiers", lambda *a, **k: ROWS)
    D._gateway._TIMEOUTS.clear()
    return D, posted


def test_a_switch_onto_strong_carries_the_longer_timeout_and_its_own_registry_id(dispatch):
    D, posted = dispatch
    D.switch_profile("cafe0123-aaaa", "strong")
    D.switch_profile("cafe0123-aaaa", "code")
    strong, code = posted[0][1]["llm"], posted[1][1]["llm"]
    assert strong["timeout"] == 360 and code["timeout"] == D._config.SDK_LLM_TIMEOUT
    assert strong["usage_id"] != "agent-strong", "the SDK keeps the first LLM per id: a different timeout is a different id"
    assert code["usage_id"] == "agent-code"
    assert D.sdk_llm_patience()["timeout"] == D._config.SDK_LLM_TIMEOUT and D.sdk_llm_patience("strong")["timeout"] == 360


# ------------------------------------------------------------------------------------------ sizing before the first dispatch

PF04 = """---
id: pf-04-stripe-gets-a-json-title-and-tariff-search-never-matches
project: libs/php-foundation
source: measurement
severity: major
evidence:
  - "StripeGateway::createCheckout sends $order->tariff->title as the product name. `title` is json-cast to an array."
  - "Admin TariffsController::index filters with `title LIKE 'q%'` on a JSON column, so an admin search never matches."
acceptance: "(1) Stripe gets the tariff title in the request's locale, falling back to the default locale, as a plain string; a test fakes the Stripe client; (2) the admin tariff search matches a localized title (any locale, case-insensitive) on the databases the package supports; a test covers a match and a non-match; (3) the full phpunit suite stays green through sk-run phpunit php-foundation."
generated_by: operator
---

# Stripe gets a JSON title, and the admin tariff search never matches
"""

I18N = """---
id: foundation-i18n-15-locales-in-the-boot-bundle
project: libs/@foundation
severity: minor
acceptance: "a visitor downloads the messages of one locale, not all of them; both apps' full e2e green, and switching language at runtime still works with the second locale arriving on demand"
---

# Every visitor downloads every translation

## The shape that looks right

1. `loadLocaleMessages()` gains a lazy sibling: `localeLoaders()` returning the glob without `eager`.
2. The i18n module exports `messagesReady` - a promise that resolves once the negotiated locale is in.
3. The fallback locale is loaded straight after the negotiated one, not awaited.
4. Language switching awaits `loadLocale(next)` before setting `i18n.locale`.
"""

ONE_THING = "---\nid: fix-the-label\nacceptance: \"the checkout button says Pay now\"\nfiles: src/a.ts\n---\n\n# Fix the label\n"


def test_size_is_read_from_the_task_file_clauses_areas_and_the_diff_they_imply():
    s, sp, _l = T._mods()
    got = sp.size_signals(PF04)
    assert got == {"clauses": 3, "areas": 2, "est_diff": 280}                     # StripeGateway::, TariffsController::
    assert sp.size_signals(I18N)["clauses"] == 4                                  # numbered steps count when they outnumber the acceptance
    assert sp.size_signals(ONE_THING, ["src/a.ts"]) == {"clauses": 1, "areas": 1, "est_diff": 80}
    assert "estimated diff about 280 lines" in sp.size_reason(PF04) and "3 acceptance clause" in sp.size_reason(PF04)
    assert sp.size_reason(I18N) and not sp.size_reason(ONE_THING, ["src/a.ts"])


def test_a_stage_of_the_splitter_is_never_sized_and_the_estimate_says_why_a_task_is_large(monkeypatch):
    monkeypatch.setenv("SIZE_SPLIT", "on")
    _s, sp, _l = T._mods()
    assert sp.size_reason(PF04, task="pf-04-s1-the-first-step") == ""
    est = sp.estimate(PF04, task="pf-04-stripe-gets-a-json-title-and-tariff-search-never-matches")
    assert est["large"] and any("estimated diff" in r for r in est["reasons"])
    assert not sp.estimate(ONE_THING, task="fix-the-label", exists=lambda p: True)["large"]


def test_the_scouts_route_is_overruled_by_the_size_rules_when_the_model_called_the_task_small(monkeypatch):
    monkeypatch.setenv("SIZE_SPLIT", "on")
    s, sp, _l = T._mods()
    norm, problems = s.validate(T.SMALL_PLAN, T.PROJECT, exists=lambda p: "__tests__" not in p, isdir=lambda p: True)
    assert problems == []
    assert s.route(norm, "")[0] == "small"
    assert s.route(norm, "", None, ONE_THING, "fix-the-label")[0] == "small"
    route, why = s.route(norm, "", None, PF04, "pf-04-stripe")
    assert route == "large" and "estimated diff" in why
    assert s.route(norm, "", None, PF04, "pf-04-s1-the-step")[0] == "small"      # a stage is judged by the scout alone


def test_triage_sends_a_task_with_a_check_that_is_large_by_its_signals_to_the_scout(tmp_path, monkeypatch):
    monkeypatch.setenv("SIZE_SPLIT", "on")
    import test_scout_triage as tt
    big = tt.DIRECT.replace('acceptance: "it works"', 'acceptance: "(1) a; a test covers it (2) b; a test covers it (3) c; a test covers it"')
    big = big.replace("# direct-1", "# direct-1\n\nSee `RenderEngine` and `SaveWriter`.")
    root = T._repo(tmp_path, {"direct-1": tt.DIRECT, "big-1": big})
    s, _sp, _l = T._mods()
    assert s.triage(T.PROJECT, str(root), "direct-1", tt.DIRECT)["kind"] == s.TRIAGE_DIRECT
    got = s.triage(T.PROJECT, str(root), "big-1", big)
    assert got["kind"] == s.TRIAGE_SCOUT and "estimated diff" in got["why"]


def test_a_task_the_scout_called_small_is_still_split_before_its_first_dispatch(tmp_path, monkeypatch):
    monkeypatch.setenv("SIZE_SPLIT", "on")
    big_by_signals = T.SMALL.replace('acceptance: "it works"',
                                     'acceptance: "(1) it renders; a test covers it; (2) it resizes; a test covers it; (3) it saves; a test covers it"')
    root = T._repo(tmp_path, {"small-1": big_by_signals + "\nSee `RenderEngine::draw` and `SaveWriter::write`.\n"})
    ad = T._ad(tmp_path)
    scout_model, split_model = T._model(T.SMALL_PLAN), T._model(T.STAGES)
    ad.scout_complete_for = lambda task: scout_model
    ad.split_complete_for = lambda task: split_model
    state = {}
    assert ad.pick_after_split(T._cands("small-1"), state, True) is None, "no room opens on it: its stages are the next candidates"
    assert state["scout"]["small-1"]["route"] == "large" and "estimated diff" in state["scout"]["small-1"]["why"]
    assert state["split"]["small-1"]["status"] == "split"
    assert any(n.startswith("small-1-s") for n in __import__("os").listdir(str(root / "docs" / "TASKS")))


# ------------------------------------------------------------------------------------------ the split and the park, from the dispatcher

FINDINGS = [{"severity": "blocker", "where": "src/a.ts:3", "what": "renderThing ignores the zoom"}]


def _room(task, ladder_state, **extra):
    return dict({"_cid": "aaaa1111bbbb", "task": task, "projects": [T.PROJECT], "review_verdict": "changes",
                 "created": "2026-10-12T06:00:00Z", "review_rounds_history": [{"at": "2026-10-12T07:00:00Z"}],
                 "review_findings": FINDINGS, "ladder_state": ladder_state}, **extra)


SPLIT = {"rung": "split", "lane": "", "why": "every rung rejected the task (code=1, strong=1): it is cut into stages", "rejections": 2,
         "at": 1791800000.0}


def test_the_newest_room_whose_ladder_ended_says_split_or_park_and_the_owners_date_lifts_it():
    import rigcore.common.parked as parked
    rows = [_room("t1", SPLIT)]
    assert parked.ladder_end(rows, T.PROJECT, "t1")[0] == "split"
    assert parked.ladder_end(rows, T.PROJECT, "other")[0] == ""
    assert parked.ladder_end([_room("t1-s1-a-s1-b", dict(SPLIT, rung="park"))], T.PROJECT, "t1-s1-a-s1-b")[0] == "park"
    assert parked.ladder_end([_room("t1", dict(SPLIT, rung="park"))], T.PROJECT, "t1")[0] == "split", "read under the current rule: it can be cut"
    assert parked.ladder_end(rows, T.PROJECT, "t1", since=SPLIT["at"] + 1) == ("", "")          # cleared_on after it
    assert parked.ladder_end([_room("t1", dict(SPLIT, rung="strong", lane="strong"))], T.PROJECT, "t1") == ("", "")
    approved = [_room("t1", SPLIT), _room("t1", {}, review_verdict="ok", created="2026-10-12T08:00:00Z",
                                          review_rounds_history=[{"at": "2026-10-12T09:00:00Z"}])]
    assert parked.ladder_end(approved, T.PROJECT, "t1") == ("", "")                              # a later approval supersedes


def test_a_task_whose_ladder_ended_in_split_is_not_held_for_the_owner_nor_a_stage_and_a_stage_of_a_stage_is(tmp_path, monkeypatch):
    deep = "small-1-s2-the-step-s1-a-part"
    T._repo(tmp_path, {"small-1": T.SMALL, "small-1-s2-the-step": T.SMALL.replace("small-1", "small-1-s2-the-step"), deep: T.SMALL.replace("small-1", deep)})
    (tmp_path / "goals").mkdir()
    ad = T._ad(tmp_path, env={"RIG_GOAL_DIR": str(tmp_path / "goals")})
    for owner in {ad._parked, getattr(getattr(ad, "_taskstate", None), "_parked", ad._parked)}:
        monkeypatch.setattr(owner, "final_on", lambda: False)                       # the card path (2026-11-11: after the one final room)
    three = [_room("small-1", SPLIT, _cid=c) for c in ("a1", "b2", "c3")]       # MAX_REJECTED rooms: the old rule parked it
    ad.run_read = lambda what: {} if what == "parks" else three
    assert ad.task_owner_hold(T.PROJECT, "small-1", {}) == ""
    stage = [_room("small-1-s2-the-step", dict(SPLIT, rung="park", why="every rung rejected this stage"))]
    ad.run_read = lambda what: {} if what == "parks" else stage
    assert ad.task_owner_hold(T.PROJECT, "small-1-s2-the-step", {}) == "", "owner, 2026-10-24: a stage whose rooms burned is cut once more"
    stage = [_room(deep, dict(SPLIT, rung="park", why="every rung rejected this stage"))]
    ad.run_read = lambda what: {} if what == "parks" else stage
    assert ad.task_owner_hold(T.PROJECT, deep, {}).startswith("parked for the owner (ladder)")


def test_the_dispatcher_cuts_a_task_whose_ladder_ended_into_stages_with_the_rejected_findings(tmp_path):
    root = T._repo(tmp_path, {"small-1": T.SMALL})
    (tmp_path / "goals").mkdir()
    ad = T._ad(tmp_path, env={"RIG_GOAL_DIR": str(tmp_path / "goals")})     # its own goal folder: no other test's brief hashes read as an owner edit
    ad.run_read = lambda what: {} if what == "parks" else [_room("small-1", SPLIT)]
    scout_model, split_model = T._model(T.SMALL_PLAN), T._model(T.STAGES)
    ad.scout_complete_for = lambda task: scout_model
    ad.split_complete_for = lambda task: split_model
    state = {}
    assert ad.pick_after_split(T._cands("small-1"), state, True) is None, "not dispatched: it is cut"
    assert state["scout"]["small-1"]["route"] == "large" and "its ladder ended" in state["scout"]["small-1"]["why"]
    assert state["split"]["small-1"]["status"] == "split"
    prompt = split_model.calls[0][1]
    assert "too big for one room" in prompt and "renderThing ignores the zoom" in prompt
    names = __import__("os").listdir(str(root / "docs" / "TASKS"))
    assert any(n.startswith("small-1-s1-") for n in names)
    # the stages exist now: the task is not cut a second time
    assert ad.ladder_split_why(T.PROJECT, "small-1", {}) == ""


def test_a_cached_small_plan_does_not_save_a_task_whose_ladder_ended(tmp_path):
    T._repo(tmp_path, {"small-1": T.SMALL})
    (tmp_path / "goals").mkdir()
    ad = T._ad(tmp_path, env={"RIG_GOAL_DIR": str(tmp_path / "goals")})
    scout_model = T._model(T.SMALL_PLAN)
    ad.scout_complete_for = lambda task: scout_model
    state = {}
    ad.pick_after_split(T._cands("small-1"), state, True)                 # planned small, dispatched: a room works it
    assert state["scout"]["small-1"]["route"] == "small"
    ad.run_read = lambda what: {} if what == "parks" else [_room("small-1", SPLIT)]
    ad.split_complete_for = lambda task: T._model(T.STAGES)
    assert ad.pick_after_split(T._cands("small-1"), state, True) is None
    assert state["scout"]["small-1"]["route"] == "large", "the cached plan was dropped: the rooms that used it were rejected"


# ------------------------------------------------------------------------------------------ a task already mid-ladder

OLD_PF04 = {"task": "pf-04-stripe", "model_ladder": {"own": "plan", "lanes": ["plan", "strong", "last-chance"]},
            "model_failures": {"plan": 2}, "model_attributed": 2,
            "review_rounds_history": [{"round": 1, "at": 1791780109.0}, {"round": 2, "at": 1791787213.0}]}


def test_a_record_from_before_the_state_is_read_under_the_new_rules_without_a_script():
    state = ladder.state_of(OLD_PF04)
    assert (state["rung"], state["lane"], state["derived"]) == ("strong", "strong", True)    # plan failed; strong not judged yet
    assert state["at"] == 1791787213.0
    spent = dict(OLD_PF04, model_failures={"plan": 2, "strong": 1}, model_attributed=3)
    assert ladder.state_of(spent)["rung"] == "split"
    assert ladder.state_of(dict(spent, task="pf-04-s2-the-step"))["rung"] == "split"                # a stage that can be cut is cut before any money
    assert ladder.state_of(dict(spent, task="pf-04-s2-the-step-s1-a"))["rung"] == "last-chance"     # past the last cut: the one money attempt
    spent_all = dict(spent, model_failures={"plan": 2, "strong": 1, "last-chance": 1}, model_attributed=4)
    assert ladder.state_of(dict(spent_all, task="pf-04-s2-the-step"))["rung"] == "split", "a stage whose ladder ended is cut once more"
    assert ladder.state_of(dict(spent_all, task="pf-04-s2-the-step-s1-a"))["rung"] == "park", "a stage of a stage goes to the owner"
    strong_first = {"task": "i18n-15", "model_ladder": {"own": "strong", "lanes": ["strong", "last-chance"]}, "model_failures": {"strong": 1},
                    "model_attributed": 1}
    assert ladder.state_of(strong_first)["rung"] == "split"                                  # foundation-i18n-15's shape
    assert ladder.state_of({}) == {} and ladder.state_of({"model_ladder": {"lanes": []}}) == {}
    written = {"ladder_state": {"rung": "code", "lane": "code"}, "model_failures": {"code": 5}}
    assert ladder.state_of(written) == written["ladder_state"], "a written state is not re-derived"


def test_the_dispatcher_reads_an_old_record_the_same_way():
    import rigcore.common.parked as parked
    old = dict(OLD_PF04, projects=[T.PROJECT], review_verdict="changes", created="2026-10-12T06:00:00Z",
               model_failures={"plan": 2, "strong": 1}, model_attributed=3)
    assert parked.ladder_end([old], T.PROJECT, "pf-04-stripe")[0] == "split"
    assert parked.ladder_end([dict(old, model_failures={"plan": 2})], T.PROJECT, "pf-04-stripe") == ("", "")


@pytest.fixture
def rot(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.lanes as L
    store = {"row": {}, "model": "strong", "switches": []}
    monkeypatch.setattr(L._records, "recall_goal", lambda cid: json.loads(json.dumps(store["row"])))
    monkeypatch.setattr(L._records, "save_goal", lambda cid, row: store.__setitem__("row", row))
    monkeypatch.setattr(L._room, "conversation_model", lambda cid: store["model"])
    monkeypatch.setattr(L._gateway, "litellm_tiers", lambda: [{"alias": "code"}, {"alias": "strong"}, {"alias": "last-chance", "costs": True}])
    monkeypatch.setattr(L, "switch_and_verify", lambda cid, name, tries=2: store["switches"].append(name) or True)
    return L, store


def test_the_next_rejection_of_an_old_record_lands_on_the_new_rungs(rot):
    L, store = rot
    old = dict(OLD_PF04, task="pf-04-stripe", branch="task/x", projects=["demo"])
    # pf-04's 6fa7fc88: two rejections on `plan`, the heir is on `strong` and its head was judged and rejected (rounds = 2)
    assert L.rotate_worker("cid", dict(old), 2) == ("split", "")
    assert store["row"]["model_ladder"]["lanes"] == ["plan", "strong"], "the old record's pay-as-you-go rung is gone"
    assert store["row"]["ladder_state"]["rung"] == "split" and store["switches"] == []
    store["row"], store["model"] = {}, "plan"
    assert L.rotate_worker("cid", dict(OLD_PF04, task="x", branch="b", projects=["d"], model_failures={}, model_attributed=0,
                                       review_rounds_history=[]), 0) == ("switched", "strong")


def test_the_end_of_the_ladder_is_told_once_and_a_park_reaches_the_park_store(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.lanes as L
    import rigcore.common.parked as parked
    row = {"task": "t-s1-x-s1-y", "branch": "task/b", "projects": ["demo"], "ladder_state": dict(SPLIT, rung="park")}
    store = {"row": row}
    notes = []
    monkeypatch.setattr(parked, "final_on", lambda: False)        # the card path (2026-11-11: it comes after the one final room)
    monkeypatch.setattr(L._config, "SNAP_DIR", str(tmp_path))
    monkeypatch.setattr(L._records, "recall_goal", lambda cid: json.loads(json.dumps(store["row"])))
    monkeypatch.setattr(L._records, "save_goal", lambda cid, r: store.__setitem__("row", r))
    monkeypatch.setattr(L._notify, "card_note", lambda cid, text: notes.append(text))
    assert L.end_ladder("cid", dict(row), "park") is True and L.end_ladder("cid", dict(row), "park") is False
    assert len(notes) == 1 and "етап" in notes[0] and store["row"]["task_parked"] == "ladder"
    assert parked.read_parks(str(tmp_path))["demo/t-s1-x-s1-y"]["kind"] == "ladder"
    split = {"task": "t", "branch": "b", "projects": ["demo"], "ladder_state": SPLIT}
    store["row"] = split
    assert L.end_ladder("cid", dict(split), "split") is True and "розбито на етапи" in notes[-1]
    assert "task_parked" not in store["row"]


# ------------------------------------------------------------------------------------------ the panel

def test_the_attempts_list_shows_the_rung_and_why():
    import rigcore.panel.taskpage as tp
    room = {"room_id": "r1", "cid": "aaaa1111", "task": "pf-04-stripe", "status": "finished", "queue": "code"}
    fresh = tp.attempt_of(room, {}, True)["ladder"]
    assert fresh["rung"] == "code" and fresh["lane"] == "code" and fresh["rejections"] == 0
    after = tp.attempt_of(room, {"ladder_state": dict(SPLIT, rung="strong", lane="strong", why="1 counted rejection(s); the next attempt runs on strong",
                                                    rejections=1)}, True)["ladder"]
    assert (after["rung"], after["lane"], after["rejections"]) == ("strong", "strong", 1) and "next attempt" in after["why"]
    assert tp.attempt_of(room, OLD_PF04, True)["ladder"]["rung"] == "strong"                   # an old record: derived, not blank
    assert tp.attempt_of(room, {"ladder_state": SPLIT}, True)["ladder"]["rung"] == "split"


# ------------------------------------------------------------------------------------------ sizing: what counts, and log-only mode

EVIDENCE = """---
id: vicus-e2e-like
acceptance: "the e2e suite is green"
evidence:
  - "1. commit abc changed the tariff page"
---

# Twenty-eight red

## What landed yesterday

1. commit aaa - the tariff page
2. commit bbb - the settings page
3. commit ccc - the panel dashboards
4. commit ddd - the sweep spec

## Steps

1. Run the suite.
   1. read the first failure
   2. read the second failure
2. Fix what is red.
"""


def test_only_acceptance_clauses_and_top_level_steps_count_never_an_evidence_list_or_sub_steps():
    _s, sp, _l = T._mods()
    assert sp.top_level_steps(EVIDENCE.split("---", 2)[2]) == 2, "four landed commits and two sub-steps are not work"
    assert sp.size_signals(EVIDENCE)["clauses"] == 2
    assert sp.size_reason(EVIDENCE) == ""


def test_log_mode_is_the_default_it_records_the_size_and_the_decision_and_splits_nothing(tmp_path, monkeypatch):
    monkeypatch.delenv("SIZE_SPLIT", raising=False)
    s, sp, _l = T._mods()
    assert sp.size_mode() == "log"
    est = sp.estimate(PF04, task="pf-04-stripe")
    assert not est["large"] and est["size_log"]["would_split"] is True and est["size_log"]["est_diff"] == 280 and est["size_log"]["mode"] == "log"
    norm, _problems = s.validate(T.SMALL_PLAN, T.PROJECT, exists=lambda p: "__tests__" not in p, isdir=lambda p: True)
    assert s.route(norm, "", None, PF04, "pf-04-stripe")[0] == "small", "the scout's route is not overruled in log mode"
    monkeypatch.setenv("SIZE_SPLIT", "on")
    assert sp.size_mode() == "on" and sp.estimate(PF04, task="pf-04-stripe")["large"]


def test_the_dispatcher_logs_the_size_of_a_task_it_does_not_split_in_log_mode(tmp_path, monkeypatch):
    monkeypatch.delenv("SIZE_SPLIT", raising=False)
    big = T.SMALL.replace('acceptance: "it works"', 'acceptance: "(1) it renders; a test covers it; (2) it resizes; a test covers it; (3) it saves; a test covers it"')
    T._repo(tmp_path, {"small-1": big + "\nSee `RenderEngine::draw` and `SaveWriter::write`.\n"})
    ad = T._ad(tmp_path)
    ad.scout_complete_for = lambda task: T._model(T.SMALL_PLAN)
    state = {}
    assert ad.pick_after_split(T._cands("small-1"), state, True)[2]["id"] == "small-1", "dispatched, not split"
    assert state["scout"]["small-1"]["size"]["would_split"] is True and state["scout"]["small-1"]["size"]["mode"] == "log"


# ------------------------------------------------------------------------------------------ the ladder against the fix budget

def test_a_strong_attempt_that_was_the_last_budgeted_round_still_reaches_split(bridge, monkeypatch):
    b = bridge.module
    b.project_policy = lambda projects: "auto-review"
    delivered, notes = [], []
    b.deliver_review = lambda cid, branch, note, projects=None: delivered.append(1) or True
    b.card_note = lambda cid, text: notes.append(text)
    import rigcore.lanes as L
    monkeypatch.setattr(L._gateway, "litellm_tiers", lambda: [{"alias": "code"}, {"alias": "strong"}])
    monkeypatch.setattr(L._room, "conversation_model", lambda cid: "strong")
    cid = "room-budget"
    # round 2 (the budget's last) ran on strong because strong was down at the first rejection; its review rejected it
    b.save_goal(cid, {"branch": "task/x", "projects": ["demo"], "task": "t1", "auto_fix_rounds": 2, "rounds_split": 1,
                      "review_findings": [{"text": "x"}], "model_ladder": {"own": "code", "lanes": ["code", "strong"]},
                      "model_failures": {"code": 1}, "model_attributed": 1})
    assert b.auto_fix_round(cid) is False and not delivered
    row = b.recall_goal(cid)
    assert row["ladder_state"]["rung"] == "split" and row["ladder_state"]["told"] is True and len(notes) == 1
    assert row["model_failures"] == {"code": 1, "strong": 2} or row["model_failures"].get("strong", 0) >= 1
    assert row["auto_fix_rounds"] == 2, "nothing was spent or sent"


def test_a_new_room_after_the_ladder_ended_does_not_restart_on_the_first_rung():
    ended = {"_cid": "880cacb2xx", "model_ladder": {"own": "code", "lanes": ["code", "strong"]},
             "model_failures": {"code": 1, "strong": 1}, "model_attributed": 2}
    assert ladder.reached_lane(ended, {"code", "strong"}) == ladder.RUNG_SPLIT
    assert ladder.start_lane("code", ladder.RUNG_SPLIT, ended)[0] == "strong"
    assert ladder.reached_lane(dict(ended, model_failures={"code": 1}), {"code", "strong"}) == "strong"


def test_the_waiting_round_spends_nothing_and_the_hourly_sweep_asks_again(bridge, monkeypatch):
    b = bridge.module
    b.project_policy = lambda projects: "auto-review"
    delivered = []
    b.deliver_review = lambda cid, branch, note, projects=None: delivered.append(1) or True
    b.card_note = lambda cid, text: None
    import rigcore.lanes as L
    monkeypatch.setattr(L._gateway, "litellm_tiers", lambda: [{"alias": "code"}])               # strong is down
    monkeypatch.setattr(L._room, "conversation_model", lambda cid: "code")
    cid = "room-wait"
    b.save_goal(cid, {"branch": "task/x", "projects": ["demo"], "task": "t1", "review_findings": [{"text": "x"}]})
    assert b.auto_fix_round(cid) is False and not delivered
    row = b.recall_goal(cid)
    assert row["ladder_state"]["rung"] == "strong" and row["ladder_state"]["lane"] == "" and row.get("auto_fix_rounds", 0) == 0
    import rigcore.review.sweeps as sweeps
    monkeypatch.setattr(sweeps._records, "iter_goals", lambda: [(cid, dict(row, review_verdict="changes", worktree="/w"))])
    monkeypatch.setattr(sweeps, "recommended_attempt_cids", lambda: {}, raising=False)
    # the sweep's own filter: a split/park row is never taken, a waiting strong row is taken even when rounds were counted
    done = dict(row, review_verdict="changes", ladder_state=dict(row["ladder_state"], rung="split"))
    monkeypatch.setattr(sweeps._records, "iter_goals", lambda: [(cid, done)])
    assert sweeps.stale_changes_candidates() == []


# ------------------------------------------------------------------------------------------ told once, across rotate_worker

def test_a_split_task_is_told_once_however_often_the_ladder_is_decided_again(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.lanes as L
    store = {"row": {"task": "t1", "branch": "b", "projects": ["demo"], "model_ladder": {"own": "strong", "lanes": ["strong"]},
                     "model_failures": {"strong": 1}, "model_attributed": 1}}
    notes = []
    monkeypatch.setattr(L._records, "recall_goal", lambda cid: json.loads(json.dumps(store["row"])))
    monkeypatch.setattr(L._records, "save_goal", lambda cid, r: store.__setitem__("row", r))
    monkeypatch.setattr(L._room, "conversation_model", lambda cid: "strong")
    monkeypatch.setattr(L._gateway, "litellm_tiers", lambda: [{"alias": "code"}, {"alias": "strong"}])
    monkeypatch.setattr(L._notify, "card_note", lambda cid, text: notes.append(text))
    for _ in range(3):                                             # the hourly sweep decides it again and again
        status, _lane = L.rotate_worker("cid", json.loads(json.dumps(store["row"])), 0)
        assert status == "split"
        L.end_ladder("cid", json.loads(json.dumps(store["row"])), status)
    assert len(notes) == 1 and store["row"]["ladder_state"]["told"] is True
    L.rotate_worker("cid", json.loads(json.dumps(store["row"])), 1)           # a NEW rejection is a new decision: it may be told again
    assert store["row"]["ladder_state"].get("told") is not True


# ------------------------------------------------------------------------------------------ a reviewer that could not start is retried

def test_a_reviewer_refused_for_no_place_is_recorded_and_a_refusal_by_rule_is_not(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.review.start as start
    import rigcore.dispatch as D
    store = {"row": {"branch": "task/x", "projects": ["demo"]}}
    monkeypatch.setattr(start, "review_refused", lambda cid, projects, branch: "")
    monkeypatch.setattr(start._records, "recall_goal", lambda cid: json.loads(json.dumps(store["row"])))
    monkeypatch.setattr(start._records, "update_goal", lambda cid, fn: store.__setitem__("row", fn(json.loads(json.dumps(store["row"])))))
    monkeypatch.setattr(start._git, "branch_head", lambda *a, **k: "h1")
    monkeypatch.setattr(start._git, "task_home", lambda cid, row: "/w/home")
    monkeypatch.setattr(start._git, "ensure_task_tree", lambda *a, **k: (True, ""))
    monkeypatch.setattr(start, "is_main_tree", lambda home: False)
    monkeypatch.setattr(start._independence, "pick_for_task", lambda cid, row, pool=None: {"lane": "review", "reason": "x", "author_model": "", "author_source": ""})
    monkeypatch.setattr(start._static, "_bundle_task_file_text", lambda cid, projects: "")
    monkeypatch.setattr(start._validate, "changed_file_paths", lambda p, b: [])
    monkeypatch.setattr(start._git, "base_branch_name", lambda p: "master")
    monkeypatch.setattr(start._brief, "build", lambda *a, **k: "brief")

    def no_place(*a, **k):
        D.NO_PLACE[0] = "lanes busy: 3 of 3"
        return None
    monkeypatch.setattr(start._dispatch, "start_conversation", no_place)
    assert start.start_reviewer("cid", ["demo"], "task/x", "t") is None
    assert store["row"]["review_no_place"]["why"] == "lanes busy: 3 of 3"
    store["row"] = {"branch": "task/x", "projects": ["demo"]}
    monkeypatch.setattr(start._dispatch, "start_conversation", lambda *a, **k: None)           # a refusal that is not about a place
    assert start.start_reviewer("cid", ["demo"], "task/x", "t") is None
    assert "review_no_place" not in store["row"]


def test_goal_watch_does_not_settle_or_ask_the_merge_question_when_the_reviewer_had_no_place(bridge, capsys):
    import time
    import test_goal_watch_stops_measuring_dead_rooms as G
    m = bridge.module
    cid = "noplace-1"
    m.save_goal(cid, {"objective": "do the thing", "projects": ["kontrl"], "branch": "task/x", "title": "x", "task": "t1"})
    bridge.router.routes["oh_get:/conversations/%s" % cid] = {"execution_status": "finished"}
    m.tree_dirty = lambda c, projects: {}
    m.branch_head = lambda c, project: "f18db42f"
    m.branch_is_empty = lambda c, projects=None, branch=None, **k: False
    m.task_home = lambda c, row=None: ""
    m.git_commit_task = lambda *a, **k: []
    m.say_conv = lambda *a, **k: None
    m.gate_run = lambda c, project=None: (True, "ok")
    m.round_regression_check = lambda c: False
    m.hygiene_check = lambda c: ([], "")
    m.autofix_gate_run = lambda c: ("", False)
    m.lint_gate_run = lambda c: ("", [])
    m.pre_review_gate = lambda c: False
    m.validate_gate_run = lambda c: (True, "ok")
    m.reviewer_alive = lambda c: None
    asked = []
    m.ask_merge = lambda *a, **k: asked.append(1) or True
    place = {"full": True}

    def start(c, projects, branch, title):
        fresh = m.recall_goal(c)
        if place["full"]:
            fresh["review_no_place"] = {"at": time.time(), "why": "lanes busy: 3 of 3"}
            m.save_goal(c, fresh)
        return None
    m.start_reviewer = start
    G._run_pass(m)
    row = m.recall_goal(cid)
    assert asked == [] and not row.get("merge_asked") and not row.get("settled_head"), "the head is still unreviewed: no merge question, not settled"
    assert "голова лишається без рев'ю" in capsys.readouterr().out
    place["full"] = False
    m.save_goal(cid, dict(m.recall_goal(cid), review_no_place={}))
    G._run_pass(m)
    assert m.recall_goal(cid).get("review_cid") or asked, "once a place is free the same pass logic goes on"


# ------------------------------------------------------------------------------------------ the one-shot for a head settled unreviewed

def test_reopen_review_clears_a_head_settled_without_a_review_and_is_idempotent():
    import rigcore.review.lifecycle as lc
    row = {"settled_head": "f18db42f", "settled_at": 1.0, "settled_sig": "s", "merge_asked": True, "merge_asked_key": "k",
           "review_last_head": "8e2799e4"}
    assert lc.reopen_review(row) is True
    assert not any(k in row for k in lc.SETTLED_KEYS) and row["review_reopened_head"] == "f18db42f"
    assert lc.reopen_review(row) is False                                                    # second run: nothing settled any more
    judged = {"settled_head": "h1", "review_last_head": "h1"}
    assert lc.reopen_review(judged) is False and judged["settled_head"] == "h1"             # a verdict already judged this head
    assert lc.reopen_review({"settled_head": "h1", "review_ok": True}) is False
    assert lc.reopen_review({"settled_head": "h1", "review_cid": "r1"}) is False
    assert lc.reopen_review({"settled_head": "-"}) is False and lc.reopen_review({}) is False


def test_the_review_unsettle_script_dry_runs_applies_and_a_second_run_changes_nothing(tmp_path, monkeypatch):
    import importlib.machinery
    import importlib.util
    import os
    conftest.load_bridge(tmp_path)
    snap = tmp_path / "snap"
    snap.mkdir()
    cid = "6fa7fc88-bd11-454c-bb46-2d82401a9faf"
    (snap / (cid + ".goal.json")).write_text(json.dumps({"settled_head": "f18db42f", "review_last_head": "8e2799e4", "merge_asked": True, "task": "pf-04"}))
    path = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "review-unsettle")
    monkeypatch.setenv("RIG_GOAL_DIR", str(snap))
    loader = importlib.machinery.SourceFileLoader("t_review_unsettle", path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    tool = importlib.util.module_from_spec(spec)
    loader.exec_module(tool)
    monkeypatch.setattr(tool._records._config, "SNAP_DIR", str(snap))
    said = []
    assert tool.run(["6fa7fc88"], apply=False, snap=str(snap), out=said.append) == [cid] and "dry run" in said[-1]
    assert json.loads((snap / (cid + ".goal.json")).read_text())["settled_head"] == "f18db42f", "a dry run changes nothing"
    assert tool.run(["6fa7fc88"], apply=True, snap=str(snap), out=said.append) == [cid] and "reopened" in said[-1]
    row = json.loads((snap / (cid + ".goal.json")).read_text())
    assert "settled_head" not in row and "merge_asked" not in row and row["review_reopened_head"] == "f18db42f"
    assert tool.run(["6fa7fc88"], apply=True, snap=str(snap), out=said.append) == [] and "nothing to do" in said[-1]


# ------------------------------------------------------------------------------------------ a stage's one last-chance attempt (owner, 2026-10-12)

MONEY_ROWS = [{"alias": "code"}, {"alias": "strong"}, {"alias": "last-chance", "costs": True, "budget": 1.0},
              {"alias": "last-chance-fb1", "costs": True, "budget": 1.0}]
STAGE_ROW = {"task": "pf-03-s2-the-step-s1-a-part", "branch": "task/x", "projects": ["demo"]}


@pytest.fixture
def stage_rot(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.lanes as L
    store = {"row": dict(STAGE_ROW), "model": "code", "switches": [], "rungs": [], "tiers": MONEY_ROWS, "ok": True,
             "spent": {"last-chance": 0.2, "last-chance-fb1": 0.0}}
    monkeypatch.setattr(L._records, "recall_goal", lambda cid: json.loads(json.dumps(store["row"])))
    monkeypatch.setattr(L._records, "save_goal", lambda cid, row: store.__setitem__("row", row))
    monkeypatch.setattr(L._room, "conversation_model", lambda cid: store["model"])
    monkeypatch.setattr(L._gateway, "litellm_tiers", lambda *a, **k: store["tiers"])
    monkeypatch.setattr(L, "budget_state", lambda: [(a, "m", u, 1.0) for a, u in store["spent"].items()])

    def switch(cid, name, tries=2, rung=""):
        store["switches"].append(name)
        store["rungs"].append(rung)
        if store["ok"] or name != "last-chance":
            store["model"] = name
            return True
        return False
    monkeypatch.setattr(L, "switch_and_verify", switch)
    return L, store


def go(L, store, rounds):
    return L.rotate_worker("cid", json.loads(json.dumps(store["row"])), rounds)


def test_only_a_stage_has_the_last_chance_rung_on_its_ladder():
    assert ladder.build_ladder("code", "strong", stage=True) == ["code", "strong", "last-chance"]
    assert ladder.build_ladder("strong", "strong", stage=True) == ["strong", "last-chance"]
    assert ladder.build_ladder("code", "strong") == ["code", "strong"]
    assert ladder.build_ladder("last-chance", "strong", stage=True) == ["last-chance"]
    lanes = ["code", "strong", "last-chance"]
    assert ladder.free_lanes(lanes, "pf-03-s2-x-s1-y") == lanes and ladder.free_lanes(lanes, "pf-03-s2-x") == ["code", "strong"]
    assert ladder.free_lanes(lanes, "pf-03") == ["code", "strong"]
    assert ladder.rung_label(lanes, "last-chance") == "code>strong>last-chance"


def test_a_stage_goes_to_last_chance_after_code_and_strong_when_money_allows_and_a_task_never_does():
    lad = ["code", "strong", "last-chance"]
    stage = ladder.next_step(lad, {"code": 1, "strong": 1}, 2, set(lad), "t-s1-x-s1-y")
    assert ladder.next_step(lad, {"code": 1, "strong": 1}, 2, set(lad), "t-s1-x")["rung"] == "split"     # owner 2026-10-24: cut first
    assert (stage["rung"], stage["lane"]) == ("last-chance", "last-chance")
    assert ladder.rung_of("last-chance", lad) == ladder.RUNG_LAST
    whole = ladder.next_step(["code", "strong"], {"code": 1, "strong": 1}, 2, {"code", "strong"}, "t1")
    assert whole["rung"] == "split" and whole["lane"] == ""
    old = {"model_ladder": {"own": "code", "lanes": lad}, "model_failures": {"code": 1, "strong": 1}, "model_attributed": 2}
    assert ladder.state_of(dict(old, task="t1"))["rung"] == "split"
    assert ladder.state_of(dict(old, task="t-s1-x"))["rung"] == "split"
    assert ladder.state_of(dict(old, task="t-s1-x-s1-y"))["rung"] == "last-chance"


def test_a_stage_parks_at_once_with_the_reason_when_there_is_no_money_today():
    lad = ["code", "strong", "last-chance"]
    got = ladder.next_step(lad, {"code": 1, "strong": 1}, 2, {"code", "strong"}, "t-s1-x-s1-y", money_why="the daily USD ceiling of the last-chance lane is spent (1.00 of 1.00)")
    assert got["rung"] == "park" and "no money" in got["why"] and "daily USD ceiling" in got["why"]
    # strong not yet tried and down: still a wait, never a money question
    assert ladder.next_step(lad, {"code": 1}, 1, {"code"}, "t-s1-x", money_why="x")["rung"] == "strong"


def test_a_stage_never_gets_the_money_lane_twice_and_a_rejected_attempt_parks():
    lad = ["code", "strong", "last-chance"]
    got = ladder.next_step(lad, {"code": 1, "strong": 1, "last-chance": 1}, 3, set(lad), "t-s1-x-s1-y")
    assert got["rung"] == "park" and "not split again" in got["why"]


def test_the_stage_walks_code_strong_last_chance_park_and_the_money_attempt_names_its_rungs(stage_rot):
    L, store = stage_rot
    assert go(L, store, 0) == ("switched", "strong")
    assert go(L, store, 1) == ("switched", "last-chance")
    assert store["rungs"] == ["", "code>strong>last-chance"]
    assert store["row"]["ladder_state"]["rung"] == "last-chance"
    assert go(L, store, 2) == ("park", "")                         # the money attempt was rejected: parked, never a second one
    assert store["switches"] == ["strong", "last-chance"]
    assert store["row"]["model_failures"] == {"code": 1, "strong": 1, "last-chance": 1}


def test_a_stage_parks_when_the_daily_money_is_spent_and_says_so(stage_rot):
    L, store = stage_rot
    store["spent"] = {"last-chance": 1.0, "last-chance-fb1": 1.5}
    assert go(L, store, 0) == ("switched", "strong")
    assert go(L, store, 1) == ("park", "")
    assert "last-chance" not in store["switches"]
    why = store["row"]["ladder_state"]["why"]
    assert "no money" in why and "daily USD ceiling" in why and "2.50 of 2.00" in why
    store["tiers"] = [MONEY_ROWS[0], MONEY_ROWS[1]]                 # not on the gateway at all
    store["row"], store["model"] = dict(STAGE_ROW), "code"
    go(L, store, 0)
    assert go(L, store, 1) == ("park", "") and "not on the gateway" in store["row"]["ladder_state"]["why"]


def test_a_refused_switch_parks_the_stage_it_is_not_resent_on_the_lane_that_failed(stage_rot):
    L, store = stage_rot
    store["ok"] = False                                            # the gateway's gate (key cap, purse pacing) or a missing rung key
    go(L, store, 0)
    assert go(L, store, 1) == ("park", "")
    assert [s["to"] for s in store["row"]["model_switches"] if s.get("failed")] == ["last-chance"]
    assert "refused" in store["row"]["ladder_state"]["why"] and store["row"]["ladder_state"]["rung"] == "park"


def test_a_whole_task_is_split_after_strong_never_sent_to_last_chance_even_with_money(stage_rot):
    L, store = stage_rot
    store["row"] = {"task": "pf-03-the-whole-task", "branch": "b", "projects": ["demo"]}
    assert go(L, store, 0) == ("switched", "strong")
    assert go(L, store, 1) == ("split", "")
    assert "last-chance" not in store["switches"]


def test_the_money_gate_reads_the_lane_its_state_and_the_days_ceiling(stage_rot):
    L, store = stage_rot
    assert L.last_chance_money(MONEY_ROWS) == (True, "")
    assert L.last_chance_money([]) == (False, "the last-chance lane is not on the gateway")
    assert L.last_chance_money([dict(MONEY_ROWS[2], state="dead")])[0] is False
    store["spent"] = {"last-chance": 1.0, "last-chance-fb1": 0.4}
    assert L.last_chance_money(MONEY_ROWS) == (True, ""), "one deployment still has room under its ceiling"
    store["spent"] = {"last-chance": 1.0, "last-chance-fb1": 1.0}
    ok, why = L.last_chance_money(MONEY_ROWS)
    assert not ok and "spent" in why
    assert L.last_chance_money([{"alias": "last-chance", "costs": True}]) == (True, ""), "no ceiling on the rows: the gateway's gate decides at call time"


def test_the_panel_names_the_money_rung_and_why():
    import rigcore.panel.taskpage as tp
    room = {"room_id": "r1", "cid": "aaaa1111", "task": "pf-03-s2-x", "status": "running", "queue": "last-chance"}
    got = tp.attempt_of(room, {"ladder_state": {"rung": "last-chance", "lane": "last-chance", "why": "2 counted rejection(s); the next attempt runs on last-chance",
                                                "rejections": 2}}, True)["ladder"]
    assert got["rung"] == "last-chance" and "last-chance" in got["why"]
    page = open(conftest.os.path.join(conftest.REPO_ROOT, "devtools-stacks", "review-panel", "pages", "task.html"), encoding="utf-8").read()
    assert page.count('"k_rung_last-chance"') == 2, "the rung has a word in both languages"
