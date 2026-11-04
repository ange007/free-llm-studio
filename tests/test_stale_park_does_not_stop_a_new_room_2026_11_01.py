"""2026-10-31, CT 109: a `split_person` park (2026-10-28, tied to the task file's `task_sig`) outlived an edit of the task file. The dispatcher, which reads
the projects tree, saw the new version and opened rooms; the bridge's container has no tree (`/workspace` is the canvas's), so `parked.task_sig` answered ""
there, the park looked current, and the room-stop sweep paused every new room ("parked split_person", `park_paused.at` = the old park): four rooms, 15 in all.
`task_sig` now asks the process's registered reader (`hooks.set_task_sig_reader`, the canvas shell) when the tree is not here. Both paths - the room-stop
sweep (`parkhold.parked_candidates`) and the admission of a new room (`admission.task_hold_detail`) - read the park through that one check. Tier 1, no network."""
import os

import rigcore.admission as admission
import rigcore.common.config as config
import rigcore.common.hooks as hooks
from rigcore.common import parked
from rigcore.review import parkhold

PROJECT, TASK = "components/pie-js", "pie-js-s1-custom-type-renders"
OLD, NEW = "---\nid: s1\n---\n# old brief\n", "---\nid: s1\n---\n# edited brief\n"


def _write(tree, text):
    folder = os.path.join(tree, PROJECT, "docs", "TASKS")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, TASK + ".md"), "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def _bridge(tmp_path, monkeypatch, file_text, parked_text):
    """The bridge's view: the canvas root names no directory here, the tree is read through the registered reader; a split_person park of `parked_text`."""
    tree, snap = str(tmp_path / "tree"), str(tmp_path / "snap")
    os.makedirs(snap)
    monkeypatch.setattr(config, "SNAP_DIR", snap)
    monkeypatch.setattr(config, "CANVAS_PROJECT_ROOT", str(tmp_path / "no-such-canvas-root"))
    monkeypatch.setattr(hooks, "_task_sig_reader", lambda project, task: parked.task_sig(tree, project, task), raising=False)
    _write(tree, parked_text)
    parked.park(snap, PROJECT, TASK, parked.SPLIT_PERSON, "one stage is not a split", sig=parked.task_sig(tree, PROJECT, TASK))
    _write(tree, file_text)
    monkeypatch.setattr(admission, "task_file_state", lambda project, task: ({"id": "s1"}, file_text, False))
    return snap


def _stop_sweep(snap):
    row = {"_cid": "8a6fd80a", "task": TASK, "projects": [PROJECT]}
    return parkhold.parked_candidates([row], {"8a6fd80a"}, parked.read_parks(snap))


def _dispatch(snap):
    return admission.task_hold_detail(PROJECT, TASK, {"id": "s1"}, False, {}, parked.read_parks(snap), [])


def test_a_park_of_an_older_task_sig_stops_nothing(tmp_path, monkeypatch):
    snap = _bridge(tmp_path, monkeypatch, file_text=NEW, parked_text=OLD)
    assert _dispatch(snap) == ("", ""), "admission: the file changed since the park, a new room may open"
    assert admission.parked_hold([PROJECT], TASK) == ("", "")
    assert _stop_sweep(snap) == [], "the room-stop sweep: a room opened for the new file is not paused by the old park"


def test_a_park_of_the_current_task_sig_still_holds_and_stops(tmp_path, monkeypatch):
    # with `lifecycle.who_fixes` on a split refused for its form is the splitter's, never a hold (test_who_fixes_a_hold_2026_11_04): this is the switch off
    monkeypatch.setattr(admission._parked, "fixes_on", lambda: False)
    monkeypatch.setattr(parked, "fixes_on", lambda: False)
    snap = _bridge(tmp_path, monkeypatch, file_text=OLD, parked_text=OLD)
    assert _dispatch(snap)[0] == parked.SPLIT_PERSON
    assert admission.parked_hold([PROJECT], TASK)[0] == parked.SPLIT_PERSON
    assert [(cid, kind) for cid, _row, kind, _why in _stop_sweep(snap)] == [("8a6fd80a", parked.SPLIT_PERSON)]


def test_the_remote_sig_is_the_dispatchers_hash(tmp_path, monkeypatch):
    tree = str(tmp_path / "tree")
    _write(tree, NEW)
    want = parked.task_sig(tree, PROJECT, TASK)
    seen = {}

    def shell(path, body, **_kw):
        seen["command"] = body["command"]
        return {"stdout": want + "\n"}
    monkeypatch.setattr(admission._canvas, "oh_post", shell)
    assert admission.task_sig_remote(PROJECT, TASK) == want
    assert "sha1sum" in seen["command"] and TASK + ".md" in seen["command"]
    monkeypatch.setattr(admission._canvas, "oh_post", lambda *a, **k: {"stdout": ""})
    assert admission.task_sig_remote(PROJECT, TASK) == "", "a file that cannot be hashed is unknown, not a version"
