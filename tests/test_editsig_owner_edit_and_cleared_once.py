"""`rigcore.common.editsig`: which edits of a task file are the OWNER's, and a `cleared_on` that is used once (design 6.3, 2026-10-15).

A rig writer registers the brief hash it produced, so only an edit nobody registered lifts a hold; a `cleared_on` value dates from the first
tick that saw it, so it lifts what was parked before then and nothing the rig parks later.
"""
import os
import subprocess

import conftest  # noqa: F401
from rigcore.common import config, editsig, parked, taskfile
from rigcore.panel import taskfile as panel_taskfile
from rigcore import split

TEXT = "---\nid: t1\nfiles: a.py\nacceptance: it works\nassumptions:\n  - \"a -> b\"\n---\n# T\n\nDo the thing.\n"


def test_a_first_read_takes_the_baseline_and_only_later_edits_count(tmp_path):
    entry = editsig.observe(str(tmp_path), "p", "t1", taskfile.brief_sig(TEXT), now=100)
    assert (entry["version"], entry["owner_edit_at"]) == (0, 0.0)
    assert editsig.observe(str(tmp_path), "p", "t1", taskfile.brief_sig(TEXT), now=200)["version"] == 0
    edited = editsig.observe(str(tmp_path), "p", "t1", taskfile.brief_sig(TEXT + "Also this.\n"), now=300)
    assert (edited["version"], edited["owner_edit_at"]) == (1, 300)


def test_an_owner_edit_resets_the_counters_of_the_old_version(tmp_path):
    folder = str(tmp_path)
    editsig.observe(folder, "p", "t1", "h1", now=1)
    editsig.note_room(folder, "p", "t1")
    editsig.note_empty(folder, "p", "t1", "cid-aaaa-1", "said x", now=2)
    entry = editsig.read_sig_store(folder, editsig.SIGS_FILE)["p/t1"]
    assert entry["rooms"] == 1 and editsig.empties_in(entry) == 1
    after = editsig.observe(folder, "p", "t1", "h2", now=3)
    assert after["rooms"] == 0 and editsig.empties_in(after) == 0 and editsig.version_tag(after) == "v1"


def test_an_empty_is_counted_once_per_room(tmp_path):
    folder = str(tmp_path)
    editsig.observe(folder, "p", "t1", "h1")
    assert editsig.note_empty(folder, "p", "t1", "aaaaaaaa-1", "") == 1
    assert editsig.note_empty(folder, "p", "t1", "aaaaaaaa-1", "") == 1
    assert editsig.note_empty(folder, "p", "t1", "bbbbbbbb-2", "") == 2


def test_a_scout_write_is_not_an_owner_edit_but_a_panel_assume_edit_is(tmp_path):
    folder = str(tmp_path)
    editsig.observe(folder, "p", "t1", taskfile.brief_sig(TEXT), now=1)
    scouted = taskfile.set_fields(TEXT, {"files": "a.py, b.py", "lane": "strong", "scouted": "2026-10-15"}, overwrite=True)
    editsig.note_rig_write(folder, "p", "t1", TEXT, scouted, now=2)
    assert editsig.observe(folder, "p", "t1", taskfile.brief_sig(scouted), now=3)["version"] == 0
    assumed, why = panel_taskfile.set_assumption(scouted, 0, "a -> z")
    assert why == ""
    assert editsig.observe(folder, "p", "t1", taskfile.brief_sig(assumed), now=4)["version"] == 1


def test_a_rig_write_over_an_unseen_owner_edit_records_the_edit_first(tmp_path):
    folder = str(tmp_path)
    editsig.observe(folder, "p", "t1", taskfile.brief_sig(TEXT), now=1)
    owner = TEXT + "Owner's extra line.\n"                      # nobody observed this edit
    rig = taskfile.set_fields(owner, {"files": "a.py, c.py"})
    editsig.note_rig_write(folder, "p", "t1", owner, rig, now=5)
    entry = editsig.observe(folder, "p", "t1", taskfile.brief_sig(rig), now=6)
    assert (entry["version"], entry["owner_edit_at"]) == (1, 5), "the rig write must not hide the owner's edit"


def test_the_same_cleared_on_lifts_once_and_never_a_park_written_after_it(tmp_path):
    folder = str(tmp_path)
    park_before = {"at": 50.0}
    first = editsig.cleared_used(folder, "p", "t1", "2026-10-15 by me", now=100)
    assert first == 100
    assert parked.lifted(park_before, first) is True
    again = editsig.cleared_used(folder, "p", "t1", "2026-10-15", now=900)        # the same date written again: still the first sight
    assert again == 100
    assert parked.lifted({"at": 300.0}, again) is False, "a park the rig wrote later the same day is not lifted by yesterday's line"
    renewed = editsig.cleared_used(folder, "p", "t1", "2026-10-16", now=1000)
    assert renewed == 1000 and parked.lifted({"at": 300.0}, renewed) is True


def test_no_date_lifts_nothing_and_a_new_value_resets_the_empty_counter_once(tmp_path):
    folder = str(tmp_path)
    assert editsig.cleared_used(folder, "p", "t1", "soon", now=1) is None
    editsig.observe(folder, "p", "t1", "h1", now=1)
    editsig.note_empty(folder, "p", "t1", "aaaaaaaa", "", now=10)
    editsig.cleared_used(folder, "p", "t1", "2026-10-15", now=20)
    entry = editsig.read_sig_store(folder, editsig.SIGS_FILE)["p/t1"]
    assert editsig.empties_in(entry) == 0 and entry["version"] == 0
    editsig.note_empty(folder, "p", "t1", "bbbbbbbb", "", now=30)
    editsig.cleared_used(folder, "p", "t1", "2026-10-15", now=40)                 # not news: no second reset
    assert editsig.empties_in(editsig.read_sig_store(folder, editsig.SIGS_FILE)["p/t1"]) == 1


def test_an_existing_cleared_on_keeps_the_day_it_had(tmp_path):
    folder = str(tmp_path)
    assert editsig.seed_cleared(folder, "p", "t1", "2026-10-10", 5000.0) is True
    assert editsig.cleared_used(folder, "p", "t1", "2026-10-10", now=9999) == 5000.0


def _repo(tmp_path):
    root = tmp_path / "proj"
    (root / "docs" / "TASKS").mkdir(parents=True)
    (root / ".freellm").mkdir()
    (root / ".freellm" / "branch").write_text("main\n")
    (root / "docs" / "TASKS" / "t1.md").write_text(TEXT, encoding="utf-8", newline="\n")
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    for cmd in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "init"]):
        subprocess.run(["git", "-C", str(root)] + cmd, check=True, env=env, capture_output=True)
    return root


def test_commit_files_registers_only_a_write_the_caller_calls_the_rigs(tmp_path, monkeypatch):
    snaps = tmp_path / "snaps"
    snaps.mkdir()
    monkeypatch.setattr(config, "SNAP_DIR", str(snaps))
    root = _repo(tmp_path)
    editsig.observe(str(snaps), "proj", "t1", taskfile.brief_sig(TEXT), now=1)
    rig_text = taskfile.set_fields(TEXT, {"files": "a.py, b.py"})
    sha, why = split.commit_files(str(root), str(tmp_path), "scout-t1", {"docs/TASKS/t1.md": rig_text}, "scout", rig=True)
    assert why == "" and sha
    assert editsig.observe(str(snaps), "proj", "t1", taskfile.brief_sig(rig_text), now=2)["version"] == 0
    owner_text = rig_text + "\nOwner line.\n"
    sha, why = split.commit_files(str(root), str(tmp_path), "owner-t1", {"docs/TASKS/t1.md": owner_text}, "owner edit")
    assert why == "" and sha
    assert editsig.observe(str(snaps), "proj", "t1", taskfile.brief_sig(owner_text), now=3)["version"] == 1
