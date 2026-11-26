"""rig-bridge-2026-10-06: review calibration, retry amplification and dead rooms in the poll loop.

Evidence (LXC 109, 2026-10-06): dd910a25 was judged ok by review-static, ok by strong, then two blockers by lead;
b76e8411 was approved at 04:04 and sent back at 08:41 (round 10); the canvas SDK's own LLM (num_retries 5, timeout
300 s) retried on top of the gateway's 240 s chains; the bridge log held 8,354 lines for one unreadable room and 1,720
identical `LLMTimeoutError` lines for one room in error. Each test below fails on the code before this change.
"""
import json

import conftest  # noqa: F401
import pytest

FULL = """diff --git a/app/a.py b/app/a.py
--- a/app/a.py
+++ b/app/a.py
@@ -1,3 +1,30 @@
 x = 1
+y = 2
 z = 3
diff --git a/app/b.py b/app/b.py
--- /dev/null
+++ b/app/b.py
@@ -0,0 +1,5 @@
+a
+b
"""
SINCE = """diff --git a/app/b.py b/app/b.py
--- /dev/null
+++ b/app/b.py
@@ -0,0 +1,5 @@
+a
+b
"""
PRIOR = [{"severity": "major", "where": "docs/z.md:1", "what": "the guide is wrong -> fix it"}]


def _legacy_none():
    import rigcore._legacy as legacy
    return legacy.VERDICT_NONE


def _stub_landing(bridge, monkeypatch, branch_head="ccccccc3"):
    import rigcore.review.static as S
    bridge.module.branch_head = lambda cid, project: branch_head
    bridge.module.publish_merge_gate = lambda cid: None
    bridge.module.say_verdict = lambda *a, **k: None
    bridge.module.auto_fix_round = lambda parent, prow=None, spoken=None: True
    monkeypatch.setattr(S, "_branch_diff_and_files",
                        lambda cid, project, branch, cap_chars=0, since=None, info=None: (SINCE if since else FULL, []))


def _second_round_row(**extra):
    row = {"branch": "task/x", "projects": ["demo"], "review_rounds": 1, "review_verdict": "changes",
           "review_last_head": "aaaaaaa1", "review_started_head": "bbbbbbb2", "review_findings": PRIOR}
    row.update(extra)
    return row


# ------------------------------------------------------------------------ 1. review calibration

def test_a_re_review_drops_a_new_finding_about_code_the_last_verdict_already_judged(bridge, monkeypatch):
    _stub_landing(bridge, monkeypatch)
    bridge.module.save_goal("rc1", _second_round_row())
    # app/a.py:2 is in the branch's full diff but not in what changed since aaaaaaa1, and no previous finding named it
    findings = [{"severity": "major", "where": "app/a.py:2", "what": "the value is wrong and breaks the caller"}]
    verdict = bridge.module.land_review_round("rc1", "strong", bridge.module.VERDICT_CHANGES, findings, "t")
    row = bridge.module.recall_goal("rc1")
    assert verdict == bridge.module.VERDICT_OK and row["review_findings"] == []
    assert row["review_rounds_history"][-1]["filter"]["dropped_out_of_scope"] == 1


def test_a_re_review_keeps_a_finding_on_the_fix_and_one_in_a_file_a_previous_finding_named(bridge, monkeypatch):
    _stub_landing(bridge, monkeypatch)
    bridge.module.save_goal("rc2", _second_round_row())
    findings = [{"severity": "major", "where": "app/b.py:2", "what": "the new file crashes on import"}]
    verdict = bridge.module.land_review_round("rc2", "strong", bridge.module.VERDICT_CHANGES, findings, "t")
    assert verdict == bridge.module.VERDICT_CHANGES
    import rigcore.review.recheck as R
    kept, dropped = R.scope([{"severity": "major", "where": "docs/z.md:9", "what": "still wrong"}],
                            {"app/b.py": {1, 2}}, PRIOR)
    assert len(kept) == 1 and dropped == 0, "a previous finding's file stays in scope: it may be still unfixed"


def test_the_first_round_is_a_full_review(bridge, monkeypatch):
    _stub_landing(bridge, monkeypatch)
    bridge.module.save_goal("rc3", {"branch": "task/x", "projects": ["demo"], "review_started_head": "bbbbbbb2"})
    findings = [{"severity": "major", "where": "app/a.py:2", "what": "the value is wrong and breaks"}]
    verdict = bridge.module.land_review_round("rc3", "strong", bridge.module.VERDICT_CHANGES, findings, "t")
    assert verdict == bridge.module.VERDICT_CHANGES


def test_the_re_review_brief_names_the_previous_findings_and_the_range(bridge):
    import rigcore.review.brief as B
    import rigcore.review.recheck as R
    st = R.state(_second_round_row(), "bbbbbbb2")
    assert st["since"] == "aaaaaaa1" and R.state(_second_round_row(), "aaaaaaa1") is None
    text = B.build("main", "task/x", ["demo"], "it works", "green", recheck=R.brief_block(st, "task/x"))
    assert "git diff aaaaaaa1..task/x" in text and "docs/z.md:1" in text and "RE-REVIEW" in text
    assert "RE-REVIEW" not in B.build("main", "task/x", ["demo"], "it works", "green")


def test_the_static_bundle_of_a_re_review_carries_only_the_range_since_the_last_head(bridge, monkeypatch):
    import rigcore.review.recheck as R
    import rigcore.review.static as S
    seen = {}
    monkeypatch.setattr(S, "_branch_diff_and_files",
                        lambda cid, project, branch, cap_chars=0, since=None, info=None: seen.update(since=since) or (SINCE, []))
    monkeypatch.setattr(S, "_bundle_task_file_text", lambda cid, projects: "")
    row = _second_round_row()
    st = R.state(row, "bbbbbbb2")
    bundle, _over = S.build_review_bundle("c", row, recheck=st)
    assert seen["since"] == "aaaaaaa1" and "## Re-review" in bundle and "Diff since the last reviewed head" in bundle
    assert "Diff against base" not in bundle


def test_the_since_range_only_ever_takes_a_commit_id(bridge, monkeypatch):
    import rigcore.review.static as S
    sent = []
    monkeypatch.setattr(S._canvas, "oh_post", lambda path, body=None, *a, **k: sent.append(body["command"]) or {})
    S._branch_diff_and_files("c", "demo", "task/x", since='$(rm -rf /)')
    assert "rm -rf" not in sent[0] and "BASE" in sent[0]


def test_an_approval_binds_to_the_head_the_reviewer_read_not_the_head_the_branch_has_by_then(bridge, monkeypatch):
    _stub_landing(bridge, monkeypatch, branch_head="ccccccc3")          # the branch moved while the reviewer read
    bridge.module.save_goal("rc4", {"branch": "task/x", "projects": ["demo"], "review_started_head": "bbbbbbb2"})
    bridge.module.land_review_round("rc4", "strong", bridge.module.VERDICT_OK, [], "t")
    row = bridge.module.recall_goal("rc4")
    assert row["review_ok_head"] == "bbbbbbb2" and row["review_last_head"] == "bbbbbbb2"
    assert "review_started_head" not in row, "a stale start head must not bind the next round"


def test_a_blocker_naming_nothing_usable_is_never_an_approval(bridge, monkeypatch):
    _stub_landing(bridge, monkeypatch)
    bridge.module.save_goal("rc5", {"branch": "task/x", "projects": ["demo"], "review_started_head": "bbbbbbb2"})
    findings = [{"severity": "blocker", "where": "the whole module", "what": "wrong approach and it breaks"}]
    verdict = bridge.module.land_review_round("rc5", "strong", bridge.module.VERDICT_CHANGES, findings, "t")
    row = bridge.module.recall_goal("rc5")
    assert verdict == _legacy_none() and row["review_ok"] is False
    assert "review_ok_head" not in row
    assert "review_last_head" not in row, "a head nobody judged must not start the next re-review's range"


DELETED = FULL + """diff --git a/package-lock.json b/package-lock.json
deleted file mode 100644
--- a/package-lock.json
+++ /dev/null
@@ -1,3 +0,0 @@
-x
"""


@pytest.mark.parametrize("where", ["package-lock.json", "package-lock.json (deleted)", "app/a.py",
                                   "package-lock.json:1"])
def test_lineless_findings_about_a_file_of_the_diff_reach_the_author_deleted_files_included(bridge, monkeypatch,
                                                                                          where):
    import rigcore.review.static as S
    _stub_landing(bridge, monkeypatch)
    monkeypatch.setattr(S, "_branch_diff_and_files",
                        lambda cid, project, branch, cap_chars=0, since=None, info=None: (DELETED, []))
    bridge.module.save_goal("rc5b", {"branch": "task/x", "projects": ["demo"]})
    findings = [{"severity": "major", "where": where, "what": "the lockfile is deleted and the build breaks"}]
    verdict = bridge.module.land_review_round("rc5b", "strong", bridge.module.VERDICT_CHANGES, findings, "t")
    assert verdict == bridge.module.VERDICT_CHANGES, where


def test_the_files_a_diff_touches_include_deleted_and_renamed_ones():
    import rigcore.review.anchors as A
    files = A.diff_files(DELETED + "diff --git a/old.py b/new.py\nsimilarity index 90%\n")
    assert {"package-lock.json", "app/a.py", "app/b.py", "old.py", "new.py"} <= files
    assert A.names_a_diff_file("package-lock.json", files) and not A.names_a_diff_file("other.json", files)


def test_an_out_of_scope_blocker_is_not_an_approval_but_an_out_of_scope_major_is_dropped(bridge, monkeypatch):
    _stub_landing(bridge, monkeypatch)
    bridge.module.save_goal("rc5c", _second_round_row())
    blocker = [{"severity": "blocker", "where": "app/a.py:2", "what": "the fix broke what was changed earlier"}]
    assert bridge.module.land_review_round("rc5c", "strong", bridge.module.VERDICT_CHANGES, blocker, "t") \
        == bridge.module.VERDICT_CHANGES
    bridge.module.save_goal("rc5d", _second_round_row())
    major = [{"severity": "major", "where": "app/a.py:2", "what": "the value is wrong and breaks the caller"}]
    assert bridge.module.land_review_round("rc5d", "strong", bridge.module.VERDICT_CHANGES, major, "t") \
        == bridge.module.VERDICT_OK


def test_a_task_over_several_projects_is_reviewed_in_full_not_by_one_projects_range(bridge):
    import rigcore.review.recheck as R
    assert R.state(_second_round_row(projects=["a", "b"]), "bbbbbbb2") is None
    assert R.state(_second_round_row(), "bbbbbbb2") is not None


def test_a_void_rounds_head_never_starts_a_re_review_range(bridge):
    import rigcore.review.recheck as R
    void = {"review_rounds": 2, "review_head": "dddddd4", "review_verdict": "no_verdict"}
    assert R.reviewed_head(void) == ""
    assert R.reviewed_head({"review_rounds": 1, "review_head": "dddddd4", "review_verdict": "changes"}) == "dddddd4"


def test_a_caller_outside_the_diff_reaches_the_author_only_when_the_task_lists_it(bridge, monkeypatch):
    # 2026-10-14 (role contracts, P3): the author may change only the diff and the task's `files`; a caller outside both is out of
    # scope - recorded, never sent (the test gate's suite run is what catches a broken caller).
    _stub_landing(bridge, monkeypatch)
    findings = [{"severity": "blocker", "where": "app/caller.py:40", "what": "still calls the removed function"}]
    bridge.module.save_goal("rc6", {"branch": "task/x", "projects": ["demo"]})
    verdict = bridge.module.land_review_round("rc6", "strong", bridge.module.VERDICT_CHANGES, [dict(f) for f in findings], "t")
    assert verdict == bridge.module.VERDICT_OK
    assert bridge.module.recall_goal("rc6")["review_rounds_history"][-1]["filter"]["dropped_out_of_scope"] == 1
    bridge.module.save_goal("rc6b", {"branch": "task/x", "projects": ["demo"], "task": "t1",
                                     "task_facts": {"task": "t1", "files": ["app/caller.py"]}})
    verdict = bridge.module.land_review_round("rc6b", "strong", bridge.module.VERDICT_CHANGES, [dict(f) for f in findings], "t")
    assert verdict == bridge.module.VERDICT_CHANGES


TIERS = [{"alias": "strong", "model": "nvidia_nim/moonshotai/kimi-k3", "costs": False, "weight": 20},
         {"alias": "plan", "model": "gemini/gemini-3.5-flash-lite", "costs": False, "weight": 20},
         {"alias": "code", "model": "nvidia_nim/nvidia/nemotron-3-super-120b-a12b", "costs": False, "weight": 20}]
INDEX = {"kimik3": {"agentic": 80.0}, "gemini3.5flashlite": {"agentic": 59.7},
         "nemotron3super120ba12b": {"agentic": 11.2}}


def test_the_lane_that_judged_the_last_round_judges_the_next_one(bridge):
    import rigcore.review.independence as ind
    fresh = ind.choose_reviewer_lane("nvidia/nemotron-3-super-120b-a12b", TIERS, INDEX)
    assert fresh["lane"] == "strong"
    again = ind.choose_reviewer_lane("nvidia/nemotron-3-super-120b-a12b", TIERS, INDEX, last="plan")
    assert again["lane"] == "plan", "no ladder of reviewers overriding each other"
    asked = ind.choose_reviewer_lane("nvidia/nemotron-3-super-120b-a12b", TIERS, INDEX, last="plan", rotate=True)
    assert asked["lane"] == "strong", "the owner asking for another reviewer still gets one"
    own = ind.choose_reviewer_lane("nvidia/nemotron-3-super-120b-a12b", TIERS, INDEX, last="code")
    assert own["lane"] == "strong", "the author's own model is never kept"
    rows = lambda alias: [{"served": "nvidia/nemotron-3-super-120b-a12b", "ok": True}]      # noqa: E731
    landed = {"review_models": ["review-static", "plan"], "review_rounds_history": [{"model": "plan"}]}
    assert ind.pick_for_task("c1", landed, tiers=TIERS, index=INDEX, rows_fn=rows)["lane"] == "plan"
    # a lane the watchdog retired as stuck is in review_models but judged nothing: it is not kept for the retry
    stuck = {"review_models": ["plan"], "review_rounds_history": []}
    assert ind.pick_for_task("c1", stuck, tiers=TIERS, index=INDEX, rows_fn=rows)["lane"] == "strong"
    # and a retry after a stuck reviewer asks to rotate even when that lane did judge an earlier round
    rotated = dict(landed, review_rotate=True)
    assert ind.pick_for_task("c1", rotated, tiers=TIERS, index=INDEX, rows_fn=rows)["lane"] == "strong"


def test_an_unrated_lane_does_not_hold_the_seat_against_an_eligible_one(bridge):
    import rigcore.review.independence as ind
    tiers = TIERS + [{"alias": "review", "model": "openrouter/openrouter/free", "costs": False, "weight": 20}]
    assert ind.choose_reviewer_lane("nvidia/nemotron-3-super-120b-a12b", tiers, INDEX, last="review")["lane"] \
        == "strong"
    only = [t for t in tiers if t["alias"] in ("review", "code")]
    assert ind.choose_reviewer_lane("nvidia/nemotron-3-super-120b-a12b", only, INDEX, last="review")["lane"] \
        == "review", "with nothing eligible the lane that judged stays"


def test_releasing_a_stuck_reviewer_asks_the_retry_to_rotate(bridge):
    import rigcore.review.lifecycle as L
    bridge.module.save_goal("rs1", {"review_cid": "rv", "review_rounds": 1})
    bridge.module.save_goal("rv", {"review_lane": "plan", "review_of": "rs1"})
    assert L.release_stuck("rs1", {"review_lane": "plan"}) is True
    row = bridge.module.recall_goal("rs1")
    assert row["review_rotate"] is True and "review_cid" not in row


# ------------------------------------------------------------------------ 2. retry amplification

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
    return D, posted


def test_a_tier_switch_sends_the_fail_fast_sdk_settings(dispatch):
    D, posted = dispatch
    D.switch_profile("cafe0123-aaaa", "code")
    llm = posted[-1][1]["llm"]
    assert llm["num_retries"] == D._config.SDK_LLM_RETRIES and llm["timeout"] == 270, "the timeout stays just above the gateway chain deadline"


def test_the_last_chance_switch_and_a_profile_rooms_llm_carry_them_too(dispatch, monkeypatch):
    D, posted = dispatch
    monkeypatch.setattr(D, "rung_key_for", lambda profile=D.RUNG_KEY_PROFILE: "RUNG")
    D.switch_profile("cafe0123-aaaa", "last-chance", rung="r")
    assert posted[-1][1]["llm"]["num_retries"] == D._config.SDK_LLM_RETRIES
    monkeypatch.setattr(D._canvas, "oh_get", lambda path, *a, **k: {"agent": {"llm": {
        "model": "litellm_proxy/code", "num_retries": 5, "timeout": 300, "retry_max_wait": 64}}})
    D.profile_room_llm("cafe0123-aaaa", tier="code")
    llm = posted[-1][1]["llm"]
    assert llm["num_retries"] == D._config.SDK_LLM_RETRIES and llm["timeout"] == 270 and llm["retry_max_wait"] == D._config.SDK_LLM_RETRY_MAX_WAIT


def test_the_settings_a_new_room_is_created_with_carry_them(dispatch, monkeypatch):
    D, _posted = dispatch

    class Reply:
        def raise_for_status(self):
            pass

        def json(self):
            return {"agent_settings": {"llm": {"model": "litellm_proxy/code", "num_retries": 5, "timeout": 300},
                                       "agent_context": {}, "mcp_config": {}, "tools": []}}
    monkeypatch.setattr(D.requests, "get", lambda *a, **k: Reply())
    monkeypatch.setattr(D._backend, "api_base", lambda: "http://canvas")
    monkeypatch.setattr(D._canvas, "oh_headers", lambda: {})
    monkeypatch.setattr(D, "starting_instruction", lambda: "")
    monkeypatch.setattr(D._gateway, "spend_metadata", lambda *a, **k: {})
    got = D.canvas_agent_settings("lite", room="r", task="t", project="p")
    assert got["llm"]["num_retries"] == D._config.SDK_LLM_RETRIES and got["llm"]["timeout"] == 270


# ------------------------------------------------------------------------ 3. dead rooms and model swaps

def test_the_wait_doubles_while_the_state_is_the_same_and_starts_over_when_it_changes():
    import rigcore.common.backoff as B
    now = [1000.0]
    wait = B.Backoff(base=30, cap=100, clock=lambda: now[0])
    assert wait.due("r") and wait.miss("r", "unreadable") is True
    assert not wait.due("r")
    now[0] += 31
    assert wait.due("r") and wait.miss("r", "unreadable") is False, "the same state is not said again"
    assert wait.wait_left("r") == 60
    now[0] += 61
    assert wait.miss("r", "unreadable") is False and wait.wait_left("r") == 100, "capped"
    assert wait.miss("r", "no place") is True and wait.wait_left("r") == 30, "a new state starts over"
    wait.clear("r")
    assert wait.due("r")


def test_a_fix_round_waiting_on_an_unreadable_room_is_asked_once_and_said_once(bridge, monkeypatch, tmp_path):
    b = bridge.module
    review_dir = tmp_path / "reviews"
    review_dir.mkdir()
    (review_dir / "72a17170.json").write_text(json.dumps({"cid": "72a17170-aaaa", "comments": [{"text": "x"}]}))
    monkeypatch.setattr(b, "REVIEW_DIR", str(review_dir))
    asked, said = [], []
    monkeypatch.setattr(b, "may_resume", lambda cid, **kw: asked.append(cid) or (False, "кімната не читається"))
    monkeypatch.setattr(b._rigcore_tree, "room_tree_ready", lambda cid: (True, ""))
    monkeypatch.setattr(b, "log", lambda *a: said.append(" ".join(str(x) for x in a)))
    for _ in range(5):
        b.take_reviews()
    assert len(asked) == 1, "five passes inside the wait must be one request to the canvas"
    assert len([s for s in said if "fixes are waiting" in s]) == 1
    assert (review_dir / "72a17170.json").exists(), "the file stays for when the room is back"


def test_a_room_in_error_that_is_not_at_the_step_limit_is_looked_at_again_only_after_a_wait(bridge, monkeypatch):
    import rigcore.handover as H
    looked = []
    monkeypatch.setattr(H._records, "recall_goal", lambda cid: {"objective": "do it", "task": "t"})
    monkeypatch.setattr(H._hold, "ready", lambda row, now, shared=None: (True, ""))
    monkeypatch.setattr(H, "waits_for_person", lambda cid, row: False)
    monkeypatch.setattr(H, "event_total", lambda cid: 100000)
    monkeypatch.setattr(H, "wall_reached", lambda cid: looked.append(cid) or False)
    monkeypatch.setattr(H, "resume_hopeless", lambda cid: False)
    for _ in range(4):
        assert H.maybe_auto_handover("k", "96a5463c-dead", 1, None, status="error") is None
    assert looked == ["96a5463c-dead"], "one read of the room's events, then the wait"


def test_the_error_code_of_a_stalled_room_is_logged_when_it_changes_not_on_every_pass(bridge, monkeypatch):
    import rigcore.handover as H
    codes = ["LLMTimeoutError"]
    said = []
    monkeypatch.setattr(H._canvas, "events_target", lambda cid: cid)
    monkeypatch.setattr(H._canvas, "oh_get", lambda *a, **k: {"items": [{"kind": "ConversationErrorEvent",
                                                                          "code": codes[0]}]})
    monkeypatch.setattr(H._common, "log", lambda *a: said.append(" ".join(str(x) for x in a)))
    for _ in range(5):
        assert H.wall_reached("1d5e0000-ffff") is False
    assert len(said) == 1 and "LLMTimeoutError" in said[0]
    codes[0] = "AuthenticationError"
    H.wall_reached("1d5e0000-ffff")
    assert len(said) == 2


def _escalated(bridge, monkeypatch, status):
    b = bridge.module
    swaps, said = [], []
    b.STATE["escalations"] = {"k": "code"}
    monkeypatch.setattr(b, "save_state", lambda state: None)
    monkeypatch.setattr(b, "binding_tier", lambda key: "")
    monkeypatch.setattr(b, "switch_profile", lambda cid, name, rung="": swaps.append(name) or {"model": name})
    monkeypatch.setattr(b, "say", lambda *a, **k: said.append(a))
    return b, swaps


def test_an_escalated_tier_is_not_put_back_while_the_room_is_mid_round(bridge, monkeypatch):
    b, swaps = _escalated(bridge, monkeypatch, "running")
    assert b.revert_escalation("k", "cid", 1, None, status="running") is False
    assert b.revert_escalation("k", "cid", 1, None, status="") is False, "an unknown status is not a green light"
    assert swaps == [] and b.STATE["escalations"] == {"k": "code"}, "the record stays for the next poll"


def test_an_escalated_tier_goes_back_between_rounds(bridge, monkeypatch):
    b, swaps = _escalated(bridge, monkeypatch, "finished")
    assert b.revert_escalation("k", "cid", 1, None, status="finished") is True
    assert swaps == ["code"] and "k" not in b.STATE["escalations"]


# ------------------------------------------------------------------------ review round 2 (pre-install review)

def test_the_sdk_retries_are_attempts_and_outlast_a_gateway_restart(dispatch):
    D, posted = dispatch
    D.switch_profile("cafe0123-aaaa", "code")
    llm = posted[-1][1]["llm"]
    # `num_retries` is the SDK's total attempts (tenacity stop_after_attempt): 1 meant no retry at all (58 Connection errors, 2026-10-15..17)
    waits = [min(llm["retry_max_wait"], max(llm["retry_min_wait"], llm["retry_multiplier"] * 2 ** n)) for n in range(llm["num_retries"] - 1)]
    assert llm["num_retries"] >= 4 and sum(waits) >= 90, "the gateway is down ~20-33 s per restart; the waits must cover 90 s: %r" % waits
    assert llm["retry_max_wait"] >= llm["retry_min_wait"]
    assert D.sdk_llm_patience() == {k: llm[k] for k in ("num_retries", "timeout", "retry_min_wait", "retry_max_wait", "retry_multiplier")}


def test_a_connection_or_5xx_error_resumes_the_room_without_changing_its_model(bridge, monkeypatch):
    b = bridge.module
    done = {"resumed": [], "stage": [], "said": [], "switched": []}
    monkeypatch.setattr(b, "last_error_detail", lambda evs: "litellm.APIConnectionError: Connection refused")
    monkeypatch.setattr(b, "lane_missing", lambda d: False)
    monkeypatch.setattr(b, "orphan_observation_id", lambda evs: None)
    monkeypatch.setattr(b, "fatal_stop", lambda evs: False)
    monkeypatch.setattr(b, "recovery_budget", lambda key, cid: ("s", 0))
    monkeypatch.setattr(b, "resume_or_push", lambda cid: done["resumed"].append(cid))
    monkeypatch.setattr(b, "_set_stage", lambda key, **kw: done["stage"].append(kw))
    monkeypatch.setattr(b, "say2", lambda *a, **k: done["said"].append(a))
    monkeypatch.setattr(b, "switch_profile", lambda *a, **k: done["switched"].append(a))
    assert b.recover_conversation("k", "cid", 1, None, [], "error") is True
    assert done["resumed"] == ["cid"] and done["switched"] == []
    monkeypatch.setattr(b, "last_error_detail", lambda evs: "503 Service Unavailable")
    assert b.recover_conversation("k", "cid", 1, None, [], "error") is True
    monkeypatch.setattr(b, "last_error_detail", lambda evs: "upstream said: HTTP 502")
    assert b.recover_conversation("k", "cid", 1, None, [], "error") is True
    monkeypatch.setattr(b, "last_error_detail", lambda evs: "something nobody classified")
    assert b.recover_conversation("k", "cid", 1, None, [], "error") is False
    # a bare number is not a status code: "line 503" or a test count must not resume the room as a gateway blip
    for text in ("TypeError at src/editor.ts line 503", "Tests: 504 passed, 2 failed"):
        monkeypatch.setattr(b, "last_error_detail", lambda evs, t=text: t)
        assert b.recover_conversation("k", "cid", 1, None, [], "error") is False, text


def test_a_fix_round_waiting_for_a_place_is_asked_every_pass_and_said_once(bridge, monkeypatch, tmp_path):
    b = bridge.module
    review_dir = tmp_path / "reviews2"
    review_dir.mkdir()
    (review_dir / "ab12cd34.json").write_text(json.dumps({"cid": "ab12cd34-aaaa", "comments": [{"text": "x"}]}))
    monkeypatch.setattr(b, "REVIEW_DIR", str(review_dir))
    asked, said = [], []
    monkeypatch.setattr(b, "may_resume", lambda cid, **kw: asked.append(cid) or (False, "лейни зайняті: 2 з 2"))
    monkeypatch.setattr(b._rigcore_tree, "room_tree_ready", lambda cid: (True, ""))
    monkeypatch.setattr(b, "log", lambda *a: said.append(" ".join(str(x) for x in a)))
    for _ in range(4):
        b.take_reviews()
    assert len(asked) == 4, "a freed place must not wait out a 30 s..1 h back-off while new dispatches take it"
    assert len([s for s in said if "fixes are waiting" in s]) == 1


def test_the_error_wait_is_cleared_under_both_its_keys_when_the_room_leaves_error(bridge, monkeypatch):
    import rigcore.handover as H
    H._ERROR_WAIT.miss("cid-x", 5)
    H._ERROR_WAIT.changed("code:cid-x", "LLMTimeoutError")
    monkeypatch.setattr(H._records, "recall_goal", lambda cid: {"objective": "o"})
    monkeypatch.setattr(H._hold, "ready", lambda row, now, shared=None: (True, ""))
    monkeypatch.setattr(H, "waits_for_person", lambda cid, row: False)
    monkeypatch.setattr(H, "event_total", lambda cid: 0)
    H.maybe_auto_handover("k", "cid-x", 1, None, status="running")
    assert H._ERROR_WAIT.due("cid-x") and H._ERROR_WAIT.changed("code:cid-x", "LLMTimeoutError") is True
