"""Merge-gate plan step 6 (docs/research/2026-11-03-merge-gate-review-plan.md): a reviewer room asks the gateway for a reader at the bar, not by
the author's model.

217 of 587 recorded rounds were weak because the reviewer room's lane chain fell to the author's model or under the bar (all 103 `same_model_first`
rows answered by the author's model). The room now carries the ask in its spend header (`reader`: the author's models, the bar), the gateway's
`reader_bar` walks only the routes that read (core), and the ask outlives every rewrite of the header: it is written into the room's record
before the room is created, and every writer of the header reads it there (`dispatch.room_reader_of`).

And the rating the judge reads: 2026-11-04, a2a909a1 refused its merge because "the only approval came from mistral/mistral-large-4-0, its rating
unknown" - the gateway's matcher knows the id (`mistral-large-4-0` is a name of `mistral-large-4` in its aliases); the rig's did not. The index now
carries each key's `names` (core `quality-index-build`) and the rig's lookup reads them (`independence.named_keys`).
"""
import json

import conftest
import pytest

CID = "11111111-2222-3333-4444-555555555555"
PICK = {"lane": "review", "model": "gemini/gemini-3.6-flash", "author_model": "nvidia_nim/stepfun-ai/step-5-preview", "bar": 72.0,
        "reader_exclude": ["nvidia_nim/stepfun-ai/step-5-preview", "openai/Qwen3.8-27B"], "reason": "independent", "author_source": "spend"}


@pytest.fixture
def D(tmp_path):
    conftest.load_bridge(tmp_path)
    import rigcore.dispatch as dispatch
    return dispatch


# ------------------------------------------------------------------------------------------------ the ask
def test_the_ask_leaves_out_every_author_model_and_asks_the_bar(bridge):
    import rigcore.review.independence as I
    assert I.reader_ask(PICK) == {"exclude": ["nvidia_nim/stepfun-ai/step-5-preview", "openai/Qwen3.8-27B"], "min": 72.0}
    assert I.reader_ask({"author_model": "a/m", "bar": 0}) == {"exclude": ["a/m"], "min": None}, "an old pick: the author alone, no bar"


def test_a_fresh_room_on_the_authors_own_model_leaves_nothing_out(bridge):
    import rigcore.review.independence as I
    assert I.reader_ask(dict(PICK, fresh_same=True)) == {"exclude": [], "min": 72.0}
    assert I.reader_ask(PICK, same_ok=True) == {"exclude": [], "min": 72.0}, "a second review's last resort (`review_second_same`)"
    assert I.reader_ask({"fresh_same": True}) is None and I.reader_ask(None) is None


def test_pick_for_task_names_every_model_that_wrote_the_work(bridge):
    import rigcore.review.independence as I
    tiers = [{"alias": "review", "model": "gemini/gemini-3.6-flash", "weight": 20}, {"alias": "strong", "model": "openai/Qwen3.8-27B", "weight": 20}]
    index = {"gemini3.6flash": {"overall": 73.0, "agentic": 70.0}, "qwen3.827b": {"overall": 69.2, "agentic": 78.7},
             "step5preview": {"overall": 77.0, "agentic": 77.0}}
    rows = [{"served": "nvidia_nim/stepfun-ai/step-5-preview", "t": 10, "ok": True}] * 7 + [{"served": "openai/Qwen3.8-27B", "t": 10, "ok": True}] * 3
    pick = I.pick_for_task(CID, {"task": "t"}, tiers=tiers, index=index, rows_fn=lambda alias: rows, guard={})
    assert pick["reader_exclude"] == ["nvidia_nim/stepfun-ai/step-5-preview", "openai/Qwen3.8-27B"]
    assert I.reader_ask(pick)["min"] == pick["bar"] and pick["bar"] == 72.0


# ------------------------------------------------------------------------------------------------ the header
def test_the_header_carries_the_ask_and_nothing_when_none_is_asked(D):
    said = json.loads(D._gateway.spend_metadata("room", room="r", reader={"exclude": ["a/m"], "min": 72.0})["x-litellm-spend-logs-metadata"])
    assert said["reader"] == {"exclude": ["a/m"], "min": 72.0}
    for none in (None, {}, {"exclude": [], "min": None}):
        assert "reader" not in json.loads(D._gateway.spend_metadata("room", room="r", reader=none)["x-litellm-spend-logs-metadata"])


def test_every_writer_of_the_header_reads_the_ask_from_the_rooms_record(D, monkeypatch):
    ask = {"exclude": ["nvidia_nim/stepfun-ai/step-5-preview"], "min": 72.0}
    assert D.room_reader_of(CID) is None, "no record: no ask"
    D._records.update_goal(CID, lambda row: dict(row, review_reader=ask, task_of="parent"), light=True)
    assert D.room_reader_of(CID) == ask
    log = []

    def get(path):
        switched = [c[2]["llm"] for c in log if c[0] == "post"]
        return {"agent": {"llm": {"model": "litellm_proxy/review", "usage_id": switched[-1]["usage_id"] if switched else "x",
                                  "extra_headers": {"x-litellm-spend-logs-metadata": "{}"} if switched else {}}}}

    def post(path, body):
        log.append(("post", path, body))
        return {}
    class Keys:
        def mint(self, cid, task="", project=""):
            return "sk-room", "room-11111111-t"

        def remember(self, *a, **k):
            pass

        def revoke(self, cid):
            pass
    D.provision_room(CID, "review", "t", "p", keys=Keys(), get=get, post=post)
    (switch,) = [c[2]["llm"] for c in log if c[1].endswith("/switch_llm")]
    assert json.loads(switch["extra_headers"]["x-litellm-spend-logs-metadata"])["reader"] == ask, "the creation's header (the panel's provision too: one function)"
    monkeypatch.setattr(D._backend, "is_canvas", lambda: True)
    monkeypatch.setattr(D._config, "LITELLM_URL", "http://gw")
    monkeypatch.setattr(D._canvas, "oh_post", lambda path, body: log.append(("post", path, body)) or {})
    monkeypatch.setattr(D, "room_key_for", lambda cid: "K")
    D.switch_profile(CID, "strong")
    switched = json.loads(log[-1][2]["llm"]["extra_headers"]["x-litellm-spend-logs-metadata"])
    assert switched["reader"] == ask, "a lane switch keeps the ask"


def test_start_reviewer_asks_for_the_reader_its_pick_names(bridge, monkeypatch):
    import rigcore.review.start as start
    made = {}
    monkeypatch.setattr(start, "review_refused", lambda *a, **k: "")
    monkeypatch.setattr(start._records, "recall_goal", lambda cid: {"task": "t", "branch": "task/x"})
    monkeypatch.setattr(start._records, "save_goal", lambda cid, row: None)
    monkeypatch.setattr(start._independence, "first_review_pick", lambda cid, row, **k: dict(PICK))
    monkeypatch.setattr(start._git, "ensure_task_tree", lambda *a, **k: (True, ""))
    monkeypatch.setattr(start._git, "task_home", lambda cid, row=None: "")
    monkeypatch.setattr(start._revtree, "ensure", lambda cid, projects, branch: ("/workspace/.worktrees/rev-11111111/x", ""))
    monkeypatch.setattr(start._git, "base_branch_name", lambda p: "master")
    monkeypatch.setattr(start._static, "_bundle_task_file_text", lambda cid, projects: "")
    monkeypatch.setattr(start._brief, "build", lambda *a, **k: "BRIEF")
    monkeypatch.setattr(start._dispatch, "start_conversation", lambda brief, **kw: made.update(kw) or {"id": "r1", "rig_lane": "review"})
    monkeypatch.setattr(start._canvas, "oh_get", lambda *a, **k: {})
    assert start.start_reviewer(CID, [], "task/x") == "r1"
    assert made["reader"] == {"exclude": PICK["reader_exclude"], "min": 72.0}


def test_the_record_written_before_the_create_carries_the_ask(D):
    ask = {"exclude": ["a/m"], "min": 70.0}
    assert D.room_lineage_fields("parent", "t", False, ask) == {"task_of": "parent", "task": "t", "review_reader": ask}
    assert D.room_lineage_fields("parent", "", True) == {"task_of": "parent", "owner_started": True}, "a room that asks nothing: as before"
    assert "reader=None" in str(__import__("inspect").signature(D.start_conversation)), "`start_reviewer` hands the ask to the one creation"


# ------------------------------------------------------------------------------------------------ the judge's rating
INDEX = {"mistrallarge4": {"overall": 66.9, "agentic": 62.8, "names": ["Mistral Large 4", "mistral-large-4", "mistral-large-4-0", "mistral-large-4-0-20261006"]},
         "mistrallarge3": {"overall": 50.0}}


def test_an_id_the_gateway_knows_by_a_name_of_its_key_is_rated_by_the_judge_too(bridge):
    import rigcore.review.independence as I
    bare = {k: {f: v for f, v in e.items() if f != "names"} for k, e in INDEX.items()}
    assert I.rating_of("mistral/mistral-large-4-0", bare, ("overall",)) is None, "the refusal of 2026-11-04: no names, no rating"
    assert I.rating_of("mistral/mistral-large-4-0", INDEX, ("overall",)) == 66.9
    assert I.canonical("mistral/mistral-large-4-0", INDEX) == I.canonical("mistral/mistral-large-4", INDEX), "one model, one identity"
    assert I.rating_of("mistral/mistral-large-5", INDEX, ("overall",)) is None, "a name is no prefix rule: another version stays unknown"


def test_a_name_two_keys_answer_to_is_no_answer(bridge):
    import rigcore.review.independence as I
    index = {"a1": {"overall": 60.0, "names": ["shared-x"]}, "b2": {"overall": 70.0, "names": ["shared-x"]}}
    assert I.rating_of("v/shared-x", index, ("overall",)) is None
