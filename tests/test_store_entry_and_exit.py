"""One entry and one exit point for persisted stores (docs/TASKS/proposed/rig-core-2026-10-07-every-store-gets-one-entry-and-
exit-point.md, steps 1-3 and the review mailbox): `rigcore.common.filestore` and the live faults it closed."""
import importlib.util
import io
import json
import os
import stat
import sys
import threading

import pytest

import conftest


def _fs():
    import rigcore.common.filestore as fs
    return fs


# ----------------------------------------------------------------------------------------------------- filestore

def test_atomic_write_new_file_gets_the_given_mode_and_an_existing_one_keeps_its_own(tmp_path):
    fs = _fs()
    secret = str(tmp_path / "sub" / "secret.env")
    fs.atomic_write(secret, "K=1\n", mode=0o600)
    assert stat.S_IMODE(os.stat(secret).st_mode) == 0o600
    os.chmod(secret, 0o640)
    fs.atomic_write(secret, "K=2\n", mode=0o600)
    assert stat.S_IMODE(os.stat(secret).st_mode) == 0o640 and open(secret).read() == "K=2\n"
    fs.atomic_write(secret, "K=3\n", mode=0o644, keep=False)
    assert stat.S_IMODE(os.stat(secret).st_mode) == 0o644
    assert os.listdir(os.path.dirname(secret)) == ["secret.env"], "no temp file is left behind"


def test_read_status_tells_missing_from_corrupt_and_keeps_the_bad_file_aside(tmp_path):
    fs = _fs()
    path = str(tmp_path / "s.json")
    assert fs.read_status(path, {"d": 1}, dict) == ({"d": 1}, "missing")
    open(path, "w").write('{"a": 1')
    value, status = fs.read_status(path, {}, dict)
    assert (value, status) == ({}, "corrupt")
    asides = [n for n in os.listdir(str(tmp_path)) if ".corrupt-" in n]
    assert len(asides) == 1 and open(str(tmp_path / asides[0])).read() == '{"a": 1'
    assert open(path).read() == '{"a": 1', "the bad file itself is left alone by a read"
    open(path, "w").write("[1]")
    assert fs.read_status(path, {}, dict)[1] == "corrupt", "a list where an object is wanted is not ok"
    fs.write_json(path, {"a": 2})
    assert fs.read_status(path, {}, dict) == ({"a": 2}, "ok")


def test_update_json_loses_no_increment_between_threads_and_refuses_to_reset_when_asked(tmp_path):
    fs = _fs()
    path = str(tmp_path / "n.json")

    def bump():
        for _ in range(20):
            fs.update_json(path, lambda d: d.update(n=d.get("n", 0) + 1), default={})
    threads = [threading.Thread(target=bump) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert fs.read_status(path, {}, dict)[0] == {"n": 120}
    open(path, "w").write("garbage")
    with pytest.raises(ValueError):
        fs.update_json(path, lambda d: d.update(n=1), default={}, reset_corrupt=False)
    assert open(path).read() == "garbage"
    assert fs.update_json(path, lambda d: d.update(n=1), default={}) == {"n": 1}


def test_a_lock_that_cannot_be_had_raises_instead_of_writing_unlocked(tmp_path):
    fs = _fs()
    path = str(tmp_path / "l.json")
    held, release = threading.Event(), threading.Event()

    def hold():
        with fs.path_lock(path):
            held.set()
            release.wait(5)
    thread = threading.Thread(target=hold)
    thread.start()
    held.wait(5)
    try:
        with pytest.raises(TimeoutError):
            with fs.path_lock(path, wait=0.2):
                pass
    finally:
        release.set()
        thread.join()
    fs.discard(path)
    assert not os.path.exists(path + ".lock")


def test_append_jsonl_trims_to_the_last_rows(tmp_path):
    fs = _fs()
    path = str(tmp_path / "log.jsonl")
    for i in range(7):
        fs.append_jsonl(path, {"i": i}, keep=3)
    assert [json.loads(line)["i"] for line in open(path)] == [4, 5, 6]


# ----------------------------------------------------------------------------------------------------- claims

def test_a_nested_project_can_be_claimed_and_released(tmp_path):
    conftest.load_bridge(tmp_path)
    import rigcore.git as git
    git.claim_stale = lambda cid: False
    assert git.claim_projects("aaaaaaaa1", ["components/pie-js", "libs/@foundation"]) == (True, [])
    assert git.claim_of("components/pie-js")[0] == "aaaaaaaa1"
    taken, busy = git.claim_projects("bbbbbbbb2", ["components/pie-js"])
    assert taken is False and busy == [("components/pie-js", "aaaaaaaa")]
    assert sorted(git.release_claims("aaaaaaaa1")) == ["components/pie-js", "libs/@foundation"]
    assert git.claim_of("components/pie-js") == (None, None)


# ----------------------------------------------------------------------------------------------------- skill hook

def _skill_hook(tmp_path):
    spec = importlib.util.spec_from_file_location(
        "skill_on_tool_t", os.path.join(conftest.REPO_ROOT, "devtools-stacks", "canvas-workspace", "skill-on-tool.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    skills = tmp_path / "skills" / "serverkit-testing"
    skills.mkdir(parents=True)
    (skills / "SKILL.md").write_text("---\nname: serverkit-testing\n---\nrun the tests like this", encoding="utf-8")
    module.SKILL_DIRS = [str(tmp_path / "skills")]
    module.STATE_DIR = str(tmp_path / "hooks-state")
    module.filestore = _fs
    return module


def _fire(module, **event):
    sys.stdin = io.StringIO(json.dumps(dict({"tool_name": "run_tests", "tool_input": {}}, **event)))
    try:
        return module.main()
    finally:
        sys.stdin = sys.__stdin__


def test_the_skill_hook_counts_per_room_by_session_id_and_never_shares_a_file(tmp_path, capsys):
    hook = _skill_hook(tmp_path)
    assert _fire(hook, session_id="room-a") == 2, "first call in a room is handed the skill"
    assert _fire(hook, session_id="room-a") == 0, "and only once"
    assert _fire(hook, session_id="room-b") == 2, "another room is its own count"
    assert _fire(hook) == 0, "no room id: no state, nothing injected"
    assert sorted(n for n in os.listdir(hook.STATE_DIR) if n.endswith(".json")) == ["room-a.json", "room-b.json"]


# ----------------------------------------------------------------------------------------------------- lane pause

def test_an_unreadable_pause_file_reads_as_paused_not_as_no_pause(tmp_path, autodispatch):
    autodispatch.LANE_PAUSE = str(tmp_path / "lane-pause.json")
    assert autodispatch.lane_paused() == (False, "")
    open(autodispatch.LANE_PAUSE, "w").write('{"until": 99')
    paused, why = autodispatch.lane_paused()
    assert paused is True and "corrupt" in why


# ----------------------------------------------------------------------------------------------------- room-audit.json

def test_the_owners_clear_survives_a_running_audit_pass(tmp_path):
    audit = conftest.load_room_outcome_audit(tmp_path)
    fs = _fs()
    fs.write_json(audit.STATE, {"told": {"task-a": "c1"}, "retried": {"task-a": "c1"}, "held": {}})
    known = audit.load_known()
    retried = known["retried"]
    # the panel clears the owner's mark while the pass is running
    panel = conftest.load_review_server(tmp_path)
    panel.STATE_DIR = str(tmp_path)
    assert panel.clear_audit_mark("c1", "task-a")
    # the pass goes on, marks another room and saves
    known["told"]["task-b"] = "c2"
    audit.save(known)
    disk = fs.read_status(audit.STATE, {}, dict)[0]
    assert disk["told"] == {"task-b": "c2"} and disk["retried"] == {}, "task-a stays cleared"
    assert retried is known["retried"] and retried == {}, "the dict the pass holds is brought up to date in place"


# ----------------------------------------------------------------------------------------------------- goal records

def test_a_saved_row_keeps_what_another_writer_added_since_it_was_read(tmp_path):
    conftest.load_bridge(tmp_path)
    import rigcore.records as records
    records.tags_mirror = lambda cid, row: None
    records.save_goal("c1", {"task": "t", "branch": "b", "created": "x"})
    row = records.recall_goal("c1")
    other = threading.Thread(target=lambda: records.update_goal("c1", lambda r: r.update(review_cid="r1")))
    other.start()
    other.join()
    row["merge_ok"] = True
    records.save_goal("c1", row)
    disk = json.load(open(records.goal_path("c1")))
    assert disk["review_cid"] == "r1" and disk["merge_ok"] is True and disk["branch"] == "b"
    assert row["review_cid"] == "r1", "the caller's own dict is brought up to date"


def test_an_unreadable_record_is_kept_and_never_written_over(tmp_path):
    conftest.load_bridge(tmp_path)
    import rigcore.records as records
    records.tags_mirror = lambda cid, row: None
    records.tags_recall = lambda cid: {"branch": "from-tags"}
    os.makedirs(os.path.dirname(records.goal_path("c2")), exist_ok=True)
    open(records.goal_path("c2"), "w").write('{"branch": "real", "tru')
    assert records.recall_goal("c2") == {"branch": "from-tags"}
    assert open(records.goal_path("c2")).read() == '{"branch": "real", "tru', "the tags are not written over it"
    assert records.update_goal("c2", lambda r: r.update(x=1)) is None
    records.save_goal("c2", {"cid": "c2"})
    assert open(records.goal_path("c2")).read() == '{"branch": "real", "tru', "an impoverished row does not replace it"
    assert [n for n in os.listdir(os.path.dirname(records.goal_path("c2"))) if ".corrupt-" in n]


# ----------------------------------------------------------------------------------------------------- review mailbox

def test_a_note_nobody_has_taken_is_merged_not_overwritten(tmp_path):
    import rigcore.common.mailbox as mailbox
    folder = str(tmp_path / "reviews")
    mailbox.post_note(folder, "c1", {"cid": "c1", "branch": "b", "title": "review", "comments": [], "note": "defects"})
    mailbox.post_note(folder, "c1", {"cid": "c1", "branch": "b", "title": "task", "comments": [{"line": 3}], "note": "owner says"})
    got = json.load(open(os.path.join(folder, "c1.json")))
    assert got["note"] == "defects\n\nowner says" and got["comments"] == [{"line": 3}] and got["title"] == "task"
    mailbox.post_note(folder, "c1", {"cid": "c1", "comments": [{"line": 3}], "note": "owner says"})
    assert json.load(open(os.path.join(folder, "c1.json")))["note"] == "defects\n\nowner says", "a repeated send adds nothing"
