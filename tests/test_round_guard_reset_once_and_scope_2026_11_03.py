"""Merge-gate plan steps 2 and 3: the round guard resets a room once per set of reasons, and judges the branch's own changes (2026-11-03).

Live: 80 of the 192 round resets in 14 days repeated the same reset in the same room (1d29941e: 10 times in 11 h for `docs/TASKS/room-notes-s3.md`, its own
notes), and 105 were for files that were never the room's scope: what a base merge brought in (1270df07: 10 times for the rig's own refresh merge, whose
two-dot `best..head` diff lists the base's task files), docs/TASKS, junk. `rounds.reset_once` and `rounds.scope_own_over_base` (both default on).

Replayed from the recorded events (tests/fixtures/gate_steps/round-resets.json: the `round_regressions` of the three rooms with the file lists git still held:
`two_dot` = the diff the guard took, `own_since` = the files the room's own commits changed since the best round). No chat ids, no keys.
"""
import importlib
import json
import os

import pytest

import conftest  # noqa: F401

DATA = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "gate_steps", "round-resets.json"), encoding="utf-8"))
NOTES, REFRESH, SOURCE = (DATA["rooms"][c] for c in ("1d29941e", "1270df07", "713eb073"))
DELETED = next(e for e in DATA["others"] if e["kind"] == "deleted")


def _m(name):
    return importlib.import_module("rigcore." + name)


@pytest.fixture
def R(bridge, monkeypatch):
    monkeypatch.setattr(_m("common.i18n"), "lang", lambda: "en")
    return _m("gate.rounds")


def _switches(monkeypatch, **off):
    settings = _m("common.settings")
    real = settings.get
    monkeypatch.setattr(settings, "get", lambda key, project=None: False if key in off.values() else real(key, project))


def _facts(event):
    return {"changed": list(event.get("round_two_dot") or []), "deleted_tests": [], "emptied_tests": []}


def _unflagged(event):
    """The files the room's own commits changed that the live guard did NOT flag (the task text is not kept, but the guard flagged exactly the files of
    `reasons_en`): the replay treats them as the best round's own files, which is what the guard's scope set holds."""
    listed = {p for r in event["reasons_en"] if ": " in r for p in r.split(": ", 1)[1].split(", ")}
    return [p for p in event["own_since"] if p not in listed and not p.startswith("docs/")]


def _reasons(R, event, **kw):
    """The guard's reasons for one recorded round."""
    best = {"round": event["best_round"], "head": "best", "failed": None, "files": _unflagged(event)}
    current = {"round": event["round"], "failed": None, "files": list(event["own_since"]), "deleted_tests": [], "emptied_tests": []}
    return R.worse_reasons(best, current, _facts(event), {"task": event["task"], "objective": ""}, lang="en", **kw)


# ---------------------------------------------------------------------------------------------------- step 3: the scope
def test_the_recorded_old_rule_reproduces_the_live_reasons(R, monkeypatch):
    """With the switch off, the two-dot round diff and `own_doc` give the reasons the rig recorded - the replay speaks for the live rule."""
    _switches(monkeypatch, scope="rounds.scope_own_over_base")
    for event in NOTES + REFRESH:
        got = _reasons(R, event)
        recorded = {p for r in event["reasons_en"] for p in r.split(": ", 1)[1].split(", ")}
        assert recorded <= set(event["round_two_dot"])
        assert len(got) == 1 and all(path in got[0] for path in recorded), (event["cid"], got, event["reasons_en"])


def test_what_a_base_merge_brought_in_is_not_outside_the_task(R):
    """1270df07, 10 resets: the room's own commits changed nothing; the two-dot diff held the base's task files."""
    for event in REFRESH:
        assert event["round_two_dot"] and all(p.startswith("docs/TASKS/") for p in event["round_two_dot"] if p not in event["own_since"])
        assert _reasons(R, event) == [], event["round_two_dot"]


def test_the_rooms_own_notes_file_is_not_outside_the_task(R):
    """1d29941e, 10 resets for docs/TASKS/room-notes-s3.md: task files are never scope."""
    for event in NOTES:
        assert event["own_since"] == ["docs/TASKS/room-notes-s3.md"]
        assert _reasons(R, event) == []


def test_a_real_source_file_is_still_outside_and_plans_and_junk_are_not(R):
    """713eb073: its own source files stay outside; the plan file it also changed does not count."""
    last = SOURCE[-1]
    assert "docs/plans/PLAN-pie-js-export-scale-transparency-filename.md" in last["own_since"]
    got = _reasons(R, last)
    assert len(got) == 1 and "docs/plans" not in got[0]
    recorded = [p for p in last["reasons_en"][0].split(": ", 1)[1].split(", ")]
    assert all(p in got[0] for p in recorded), (got, recorded)
    outside = R.outside_task(SOURCE[0]["own_since"], {"files": []}, {"task": SOURCE[0]["task"]})
    assert "packages/core/src/document.ts" in outside and "packages/core/src/export.ts" in outside


def test_never_scope_is_the_task_files_plans_and_hygienes_generated_and_junk_set(R):
    for path in ("docs/TASKS/room-notes-s3.md", "docs/TASKS/done/x.md", "docs/plans/PLAN-x.md", "node_modules/a/index.js", "packages/x/node_modules/y.js",
                 "examples/pie-editor.js", "dist/main.js", ".freellm/obs/run.json", "test-results/a/b.png", "vendor/a.php", "src/app.min.js"):
        assert R.never_scope(path), path
    for path in ("packages/core/src/document.ts", "src/tests/a.test.ts", "docs/OPERATOR.md", "examples/readme.md", "app/Http/Foo.php"):
        assert not R.never_scope(path), path


def test_a_deleted_test_and_failing_tests_still_reset_as_before(R):
    best = {"round": 0, "head": "best", "failed": 1, "files": []}
    facts = {"changed": DELETED["round_two_dot"], "deleted_tests": [p for p in DELETED["own_since"] if "e2e" in p], "emptied_tests": []}
    current = {"round": 1, "failed": 6, "files": list(DELETED["own_since"]), "deleted_tests": facts["deleted_tests"], "emptied_tests": []}
    got = R.worse_reasons(best, current, facts, {"task": DELETED["task"]}, lang="en")
    assert got[0] == "more failing tests: 6 against 1"
    assert got[1].startswith("test files deleted or emptied: ") and all(p in got[1] for p in facts["deleted_tests"])
    assert not any(p in r for r in got if r.startswith("files outside") for p in facts["deleted_tests"]), "a deleted test is the test reason's, not a scope one"


def test_the_switch_off_judges_the_two_dot_diff_again(R, monkeypatch):
    _switches(monkeypatch, scope="rounds.scope_own_over_base")
    assert _reasons(R, REFRESH[0]), "the old rule resets the rig's own refresh merge"
    assert R.outside_task(["docs/TASKS/other.md"], {"files": []}, {"task": "x"}) == ["docs/TASKS/other.md"]


# ---------------------------------------------------------------------------------------------------- step 2: one reset per reason set
@pytest.fixture
def check(R, monkeypatch):
    store = {"row": {"branch": "task/x", "projects": ["p"], "objective": "", "task": "t"}, "sent": [], "resets": [], "head": "b0", "facts": ({}, {})}
    monkeypatch.setattr(R._records, "recall_goal", lambda cid: json.loads(json.dumps(store["row"])))
    monkeypatch.setattr(R._records, "save_goal", lambda cid, row: store.__setitem__("row", row))
    monkeypatch.setattr(R._records, "row_projects", lambda row: row.get("projects") or [])
    monkeypatch.setattr(R._records, "card_update", lambda cid, ch: ch({}))
    monkeypatch.setattr(R._git, "branch_head", lambda cid, p: store["head"])
    monkeypatch.setattr(R._room, "deliver_review", lambda cid, b, t: store["sent"].append(t) or True)
    monkeypatch.setattr(R._notify, "card_note", lambda cid, t, keyboard=None: None)
    monkeypatch.setattr(R, "_reset_to", lambda cid, row, br, sha, head: store["resets"].append((sha, head)) or True)
    monkeypatch.setattr(R, "_set_checkpoint", lambda cid, p, sha: None)
    monkeypatch.setattr(R, "scan_branch", lambda cid, p, br, since=None: store["facts"])
    logged = []
    monkeypatch.setattr(R._common, "log", lambda *a: logged.append(" ".join(str(x) for x in a)))

    def start(task, events=()):
        """Round 0 of a room: its best round holds the files the live guard never flagged in `events`."""
        store["row"].update(task=task, round_snapshots=[], round_regressions=[], round_guard=None)
        store["resets"].clear()
        store["head"] = "b0"
        own = store["best_own"] = sorted({p for event in events for p in _unflagged(event)})
        store["facts"] = ({"changed": own, "deleted_tests": []}, {"changed": [], "deleted_tests": [], "emptied_tests": []})
        assert R.round_regression_check("cid") is False

    def replay(events):
        """Every recorded round of a room through the real check, a new head each time."""
        out = []
        for n, event in enumerate(events):
            store["head"] = "h%d" % n
            store["row"]["test_head"] = ""
            store["facts"] = ({"changed": sorted(set(event["own_since"]) | set(store["best_own"])), "deleted_tests": []}, _facts(event))
            out.append(R.round_regression_check("cid"))
        return out
    return R, store, start, replay, logged


def test_the_notes_loop_is_one_reset_with_the_scope_rule_of_before(check, monkeypatch):
    """1d29941e with only step 2: 10 recorded rounds, one reset, nine kept; the guard's reasons go to the reviewer's brief."""
    R, store, start, replay, logged = check
    _switches(monkeypatch, scope="rounds.scope_own_over_base")
    start(NOTES[0]["task"], NOTES)
    assert replay(NOTES) == [True] + [False] * 9
    assert store["resets"] == [("b0", "h0")] and len(store["sent"]) == 1
    assert len(store["row"]["round_regressions"]) == 1
    guard = store["row"]["round_guard"]
    assert guard["head"] == "h1" and "docs/TASKS/room-notes-s3.md" in guard["reasons"][0]
    assert len([line for line in logged if "not reset again" in line]) == 1, "one log line; the kept head is the best round now, so its files are the room's from then on"
    brief = _m("review.brief")
    assert "docs/TASKS/room-notes-s3.md" in brief.guard_block(store["row"], "h1") and brief.guard_block(store["row"], "h2") == ""
    assert [s["worse"] for s in store["row"]["round_snapshots"]][-3:] == [False] * 3, "the kept heads' snapshots stand"


def test_real_source_outside_the_task_is_reset_once_then_goes_to_review(check):
    R, store, start, replay, logged = check
    start(SOURCE[0]["task"], SOURCE[:9])
    got = replay(SOURCE[:3])
    assert got == [True, False, False] and len(store["resets"]) == 1


def test_a_different_set_of_reasons_is_a_new_reset(check, monkeypatch):
    R, store, start, replay, logged = check
    _switches(monkeypatch, scope="rounds.scope_own_over_base")
    start(NOTES[0]["task"], NOTES)
    assert replay(NOTES[:2]) == [True, False]
    other = dict(NOTES[0], own_since=["docs/TASKS/room-notes-s3.md", "docs/TASKS/another.md"], round_two_dot=["docs/TASKS/another.md"])
    store["head"], store["row"]["test_head"] = "hx", ""
    store["facts"] = ({"changed": other["own_since"], "deleted_tests": []}, _facts(other))
    assert R.round_regression_check("cid") is True, "two files are another reason set than one"
    assert len(store["resets"]) == 2


def test_the_switch_off_resets_every_worse_head_as_before(check, monkeypatch):
    R, store, start, replay, logged = check
    _switches(monkeypatch, once="rounds.reset_once", scope="rounds.scope_own_over_base")
    start(NOTES[0]["task"], NOTES)
    assert replay(NOTES) == [True] * 10 and len(store["resets"]) == 10


def test_the_recorded_rooms_with_both_steps_on_reset_nothing_but_real_source(check):
    """The three rooms through the shipped defaults: 20 notes/refresh resets gone; the source room is reset once, not nine times."""
    R, store, start, replay, logged = check
    start(NOTES[0]["task"], NOTES)
    assert replay(NOTES) == [False] * 10 and store["resets"] == []
    start(REFRESH[0]["task"], REFRESH)
    assert replay(REFRESH) == [False] * 10 and store["resets"] == []
    start(SOURCE[0]["task"], SOURCE[:9])
    assert replay(SOURCE[:9]) == [True] + [False] * 8
    assert len(store["resets"]) == 1


def test_the_old_reasons_of_a_record_without_english_text_never_match(R):
    assert R.already_reset_for({"round_regressions": [{"reasons": ["файли поза межами задачі (1): a"]}]}, ["files outside the task (1): a"]) is False
    assert R.already_reset_for({"round_regressions": [{"reasons_en": ["files outside the task (3): b, a"]}]}, ["files outside the task (2): a, b"]) is True
    assert R.already_reset_for({"round_regressions": [{"reasons_en": ["more failing tests: 3 against 1"]}]}, ["more failing tests: 7 against 1"]) is False, "a worse test run resets every time"
    assert R.already_reset_for({"round_regressions": [{"reasons_en": ["test files deleted or emptied: a"]}]}, ["test files deleted or emptied: a"]) is False
    assert R.already_reset_for({}, []) is False
