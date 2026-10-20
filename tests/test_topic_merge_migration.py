"""rig/topic-merge-20261005.py: merge the topic maps of tasks that have several topics. Tier 1.

Dry run by default and writes nothing; --apply backs up and rewrites the registry and the cards; --bindings
(bridge stopped) also moves state.json bindings; a second --apply finds nothing to do; no Telegram id is ever
printed in full; nothing is ever deleted in the chat (the script has no Telegram client at all).
"""
import hashlib
import importlib.util
import json
import os

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", "topic-merge-20261005.py")
CHAT = -1001234567890            # a long id on purpose: the output must never show it
TASK = "poster-gen-01"


def _load_script():
    spec = importlib.util.spec_from_file_location("topic_merge", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh)


def _digest(root):
    out = {}
    for dirpath, _d, files in os.walk(root):
        for name in files:
            p = os.path.join(dirpath, name)
            out[os.path.relpath(p, root)] = hashlib.md5(open(p, "rb").read()).hexdigest()
    return out


def _data(tmp_path):
    """The b76e8411 case, plus an untouched task and an orphan binding."""
    d = tmp_path / "data"
    snap = d / "run-snapshots"
    goals = {
        "aaaaaaaa-1": {"task": TASK, "title": "poster", "objective": "x", "created": "2026-10-02T05:35:29Z"},
        "bbbbbbbb-2": {"task": TASK, "inherit_of": "aaaaaaaa-1", "created": "2026-10-04T07:57:00Z"},   # heir b76e8411
        "cccccccc-3": {"review_of": "bbbbbbbb-2", "objective": "You review branch x"},                 # reviewer 52a1a5d2
        "dddddddd-4": {"task": "other-task", "title": "other", "objective": "x"},
        "ffffffff-6": {"task": TASK, "title": "poster", "objective": "x", "created": "2026-09-28T13:34:00Z"},   # an old attempt
    }
    for cid, row in goals.items():
        _write(str(snap / (cid + ".goal.json")), row)
    cards = {"aaaaaaaa-1": 865, "bbbbbbbb-2": 338, "cccccccc-3": 993, "dddddddd-4": 600, "ffffffff-6": 330}
    for cid, thread in cards.items():
        _write(str(snap / "cards" / (cid + ".json")), {"topic": {"chat": CHAT, "thread": thread, "name": "n%d" % thread},
                                                         "card": {"chat": CHAT, "thread": 443, "msg": 1}})
    _write(str(snap / "task-topics.json"), {TASK: {"chat": CHAT, "thread": 443, "name": "room 4845b05b", "at": 5.0}})
    _write(str(d / "state.json"), {"bindings": {
        "%d:880" % CHAT: {"conversation_id": "bbbbbbbb-2", "last_ts": "t", "named": True, "topic_name": "Fix"},
        "%d:600" % CHAT: {"conversation_id": "dddddddd-4", "last_ts": "t"},
        "%d:777" % CHAT: {"topic_name": "orphan"},
        str(CHAT): {"x": 1}}})
    dead = tmp_path / "dead.json"
    _write(str(dead), ["%d:330" % CHAT])
    return d, snap, dead


def test_dry_run_writes_nothing_and_prints_no_full_id(tmp_path, capsys):
    tm = _load_script()
    d, snap, dead = _data(tmp_path)
    before = _digest(str(tmp_path))
    assert tm.main(["--data-dir", str(d), "--dead", str(dead)]) == 0
    out = capsys.readouterr().out
    assert _digest(str(tmp_path)) == before                                  # nothing written, not even a backup dir
    assert "1234567890" not in out and str(CHAT) not in out                  # never a chat id
    assert " 338" not in out and ":338" not in out                           # thread ids only as last-3 + hash
    assert "t..338#" in out and "dry run" in out
    assert "keep t..338" in out                                              # the oldest live topic of the task is kept


def test_apply_merges_registry_and_cards_backs_up_and_is_idempotent(tmp_path, capsys):
    tm = _load_script()
    d, snap, dead = _data(tmp_path)
    state_before = open(str(d / "state.json"), "rb").read()
    assert tm.main(["--data-dir", str(d), "--dead", str(dead), "--apply"]) == 0
    capsys.readouterr()
    reg = json.load(open(str(snap / "task-topics.json")))
    entry = reg[TASK]
    assert (entry["chat"], entry["thread"]) == (CHAT, 338)                   # oldest live; 330 (an old attempt's) is dead
    assert sorted(a["thread"] for a in entry["aliases"]) == [443, 865, 880, 993]
    for cid in ("aaaaaaaa-1", "bbbbbbbb-2", "cccccccc-3", "ffffffff-6"):
        card = json.load(open(str(snap / "cards" / (cid + ".json"))))
        assert card["topic"]["thread"] == 338 and card["card"]["thread"] == 443       # the card record is untouched
    other = json.load(open(str(snap / "cards" / "dddddddd-4.json")))
    assert other["topic"]["thread"] == 600                                   # a single-topic task is left alone
    assert "other-task" not in reg or reg["other-task"]["thread"] == 600
    assert open(str(d / "state.json"), "rb").read() == state_before          # bindings untouched without --bindings
    backups = os.listdir(str(d / "backups"))
    assert len(backups) == 1
    assert os.path.exists(str(d / "backups" / backups[0] / "task-topics.json"))
    assert os.path.exists(str(d / "backups" / backups[0] / "cards" / "aaaaaaaa-1.json"))
    # a second run: nothing to do, nothing changes, no second backup
    snapshot = _digest(str(tmp_path))
    assert tm.main(["--data-dir", str(d), "--dead", str(dead), "--apply"]) == 0
    assert "nothing to do" in capsys.readouterr().out
    assert _digest(str(tmp_path)) == snapshot


def test_bindings_move_onto_the_kept_topic_when_asked_and_the_old_key_is_buried(tmp_path, capsys):
    tm = _load_script()
    d, snap, dead = _data(tmp_path)
    assert tm.main(["--data-dir", str(d), "--dead", str(dead), "--apply", "--bindings", "--force"]) == 0
    capsys.readouterr()
    state = json.load(open(str(d / "state.json")))
    rows = state["bindings"]
    assert rows["%d:338" % CHAT]["conversation_id"] == "bbbbbbbb-2"           # the heir's binding is on the task's topic
    assert "topic_name" not in rows["%d:338" % CHAT]                          # the old topic's name is not applied to it
    assert "%d:880" % CHAT not in rows
    assert "bindings:%d:880" % CHAT in state["removed"]                       # buried: a merge cannot bring it back
    assert rows["%d:600" % CHAT]["conversation_id"] == "dddddddd-4"
    backups = os.listdir(str(d / "backups"))
    assert os.path.exists(str(d / "backups" / backups[0] / "state.json"))
    # still one pass
    assert tm.main(["--data-dir", str(d), "--dead", str(dead), "--apply", "--bindings", "--force"]) == 0
    assert "nothing to do" in capsys.readouterr().out


def test_a_running_bridge_blocks_the_bindings_step(tmp_path):
    tm = _load_script()
    d, snap, dead = _data(tmp_path)
    try:
        tm.main(["--data-dir", str(d), "--dead", str(dead), "--apply", "--bindings"])
    except SystemExit as exc:
        assert "bridge is running" in str(exc)
    else:
        raise AssertionError("state.json was just written, yet the bindings step ran")


def test_apply_never_defaults_to_the_live_directory(tmp_path):
    tm = _load_script()
    try:
        tm.main(["--apply"])
    except SystemExit as exc:
        assert "--data-dir" in str(exc)
    else:
        raise AssertionError("--apply ran without a data directory spelled out")


def test_it_has_no_telegram_client_and_deletes_nothing():
    src = open(SCRIPT, encoding="utf-8").read()
    for word in ("deleteForumTopic", "closeForumTopic", "api.telegram.org", "urllib", "requests"):
        assert word not in src.replace("never deletes a topic", ""), word


def test_the_runtime_agrees_with_the_migration_after_it(tmp_path, capsys):
    """After --apply the function the rig asks gives the kept topic for every conversation of the task."""
    tm = _load_script()
    d, snap, dead = _data(tmp_path)
    tm.main(["--data-dir", str(d), "--dead", str(dead), "--apply"])
    capsys.readouterr()
    import rigcore.topics as T
    assert T.topic_canonical(TASK, str(snap)) == (CHAT, 338)
    for old in (443, 865, 880, 993):
        assert T.topic_resolve(CHAT, old, snap=str(snap)) == (CHAT, 338, TASK)
