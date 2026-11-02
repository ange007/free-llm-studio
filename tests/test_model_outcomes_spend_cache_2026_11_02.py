"""`model-outcomes` keeps each room's spend rows between runs and skips git questions goal-watch already answered.

Measured 2026-11-02 on CT 109: one paged spend-log query per room took 4.3 s and `merged_from_git` 307 s (marking 0), so every run of
the 296-room pass hit the unit's 20 min timeout and model-outcomes.json stopped being written.
"""
import conftest

CID = "aaaaaaaa-0000-0000-0000-000000000000"


def _fetcher(answers):
    calls = []

    def fetch(cid, row):
        calls.append(cid)
        return answers.pop(0)
    return fetch, calls


def _module(tmp_path):
    module = conftest.load_model_outcomes(tmp_path)
    module.spend_time = lambda r: r["t"]
    return module


def test_a_settled_room_is_read_once_and_then_served_from_the_cache(tmp_path):
    module = _module(tmp_path)
    fetch, calls = _fetcher([[{"t": 1000}, {"t": 2000}]])
    cache = {}
    get = module.cached_spend_fetch(cache, now=10000, changed_at=lambda cid: 5000, fetch=fetch)
    assert len(get(CID, {})) == 2 and calls == [CID]
    again = module.cached_spend_fetch(cache, now=20000, changed_at=lambda cid: 5000, fetch=fetch)
    assert len(again(CID, {})) == 2 and calls == [CID]                    # not asked a second time


def test_a_room_whose_record_changed_or_that_was_still_calling_is_read_again(tmp_path):
    module = _module(tmp_path)
    cache = {CID: {"at": 10000, "last": 9500, "rows": [{"t": 9500}]}}      # its last call was 500 s old when read
    fetch, calls = _fetcher([[{"t": 9500}, {"t": 11000}]])
    assert len(module.cached_spend_fetch(cache, now=20000, changed_at=lambda cid: 5000, fetch=fetch)(CID, {})) == 2
    cache[CID]["last"] = 1000
    fetch, calls = _fetcher([[{"t": 9500}, {"t": 11000}, {"t": 19000}]])
    assert len(module.cached_spend_fetch(cache, now=30000, changed_at=lambda cid: 25000, fetch=fetch)(CID, {})) == 3
    assert calls == [CID]


def test_rows_the_log_has_aged_out_are_kept_and_a_failed_read_keeps_the_cache(tmp_path):
    module = _module(tmp_path)
    cache = {CID: {"at": 10000, "last": 9000, "rows": [{"t": 100}, {"t": 9000}]}}
    fetch, _ = _fetcher([[{"t": 9000}, {"t": 12000}], None])
    rows = module.cached_spend_fetch(cache, now=20000, changed_at=lambda cid: 15000, fetch=fetch)(CID, {})
    assert sorted(r["t"] for r in rows) == [100, 9000, 12000]
    rows = module.cached_spend_fetch(cache, now=30000, changed_at=lambda cid: 25000, fetch=fetch)(CID, {})
    assert sorted(r["t"] for r in rows) == [100, 9000, 12000]


def test_git_is_not_asked_again_for_heads_goal_watch_already_answered(tmp_path, monkeypatch):
    module = _module(tmp_path)
    asked = []
    monkeypatch.setattr(module._seen, "ask", lambda cid, row, root: asked.append(cid) or (False, ""))
    known = {"branch": "b", "merged_git_key": "set below"}
    known["merged_git_key"] = module._seen.check_key(known)
    rows = {CID: known, "bbbbbbbb-0000-0000-0000-000000000000": {"branch": "c"}}
    module.merged_from_git(rows)
    assert asked == ["bbbbbbbb-0000-0000-0000-000000000000"]


def test_the_cache_is_saved_along_the_way_so_a_killed_run_keeps_what_it_read(tmp_path):
    # 2026-11-02: the first run on an empty cache took 26 min, past the unit's 20 min timeout, and wrote the cache only at its end
    module = _module(tmp_path)
    saved = []
    cache = {}
    fetch = lambda cid, row: [{"t": 1000}]
    get = module.cached_spend_fetch(cache, now=10000, changed_at=lambda cid: 0, fetch=fetch,
                                    save=lambda: saved.append(len(cache)), save_every=2)
    for i in range(5):
        get("room-%d" % i, {})
    assert saved == [2, 4]
