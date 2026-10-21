"""2026-10-21 20:11 UTC, CT 109: pie-js-40-s1 was parked "check green on base" (`parked.CHECK_GREEN`, a park tied to the task file's content).
An operator tightened its check; the dispatcher saw the edit and picked the task, but the panel's admission asked about the park without the
projects root, so it could not see the file had changed, refused the dispatch, and the refusal put the rig in a 10-minute cool-off and pie-js
in a 30-minute back-off. Admission now passes the root, the same reading as the dispatcher. Tier 1, no network."""
import os

import rigcore.admission as admission
import rigcore.common.config as config
from rigcore.common import parked

TEXT = "---\nid: s1\ncheck: npx vitest run a.test.ts\n---\n# stage 1\n"


def _write(root, project, task, text):
    folder = os.path.join(root, project, "docs", "TASKS")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, task + ".md"), "w", encoding="utf-8") as fh:
        fh.write(text)


def test_an_edit_of_the_task_file_lifts_a_file_park_for_admission_too(tmp_path, monkeypatch):
    root, snap = str(tmp_path / "projects"), str(tmp_path / "snap")
    os.makedirs(snap)
    monkeypatch.setattr(config, "CANVAS_PROJECT_ROOT", root)
    monkeypatch.setattr(config, "SNAP_DIR", snap)
    _write(root, "p", "s1", TEXT)
    parked.park(snap, "p", "s1", parked.CHECK_GREEN, "its check is green on the base", sig=parked.task_sig(root, "p", "s1"))

    def hold():
        return admission.task_hold_detail("p", "s1", {"id": "s1"}, False, {}, parked.read_parks(snap), [])

    assert hold()[0] == parked.CHECK_GREEN, "while the file is the version that was parked, admission holds it"
    _write(root, "p", "s1", TEXT.replace("a.test.ts", "a-stricter.test.ts"))
    assert hold() == ("", ""), "the edit lifts it for admission as it does for the dispatcher"
