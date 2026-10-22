"""An umbrella - a split parent whose `blocked_on:` is "split into <its stages>" - says what it waits for, not "blocked: remove blocked_on" (owner's screenshot, 2026-10-22).

The panel's held list read, for pie-js-30-a-mixed-selection-has-a-style-panel (waiting for s4 and s5) and pie-js-40-a-shape-is-picked-by-its-box-not-its-ink (waiting for s2):
"the file says the task is blocked -> remove blocked_on in the task file when the reason is gone". Wrong advice: nothing is to be done, the umbrella closes itself when
its stages merge. Now the dispatcher writes `waits for its stages: s4, s5 (closes itself when they merge)` (hold code `umbrella`), the panel words it in Ukrainian with
the action "nothing: the rig closes it", and the advice to remove `blocked_on:` stays for a `blocked_on:` that names something else (a person, an external fact).
Tier 1, no network.
"""
import conftest  # noqa: F401
from rigcore.common import parked, taskfile

PROJECT = "components/pie-js"
UMBRELLA = "pie-js-30-a-mixed-selection-has-a-style-panel"
STAGES = [UMBRELLA + "-s%d-%s" % (n, slug) for n, slug in
          ((1, "opacity-button-reads-mixed"), (2, "style-for-several-objects"), (3, "shared-tool-fields"), (4, "tool-fields-in-the-panel"),
           (5, "a-tool-field-change-sets-every-object"))]
BLOCKED_ON = "split into %s (re-scoped by the operator 2026-10-15; s3 cut into s3-s5 on 2026-10-21)" % ", ".join(STAGES)
FILE = "---\nid: %s\nproject: components/pie-js\nsource: operator\nseverity: minor\nacceptance: \"it works\"\n%s---\n# T\n\nDo it.\n"
SENTENCE = "waits for its stages: s4, s5 (closes itself when they merge)"


def tasks(tmp_path, open_ids=STAGES[3:], done_ids=STAGES[:3], blocked_on=BLOCKED_ON):
    folder = tmp_path / "projects" / PROJECT / "docs" / "TASKS"
    (folder / "done").mkdir(parents=True)
    (folder / (UMBRELLA + ".md")).write_text(FILE % (UMBRELLA, "blocked_on: \"%s\"\n" % blocked_on if blocked_on else ""), encoding="utf-8")
    for name in open_ids:
        (folder / (name + ".md")).write_text(FILE % (name, ""), encoding="utf-8")
    for name in done_ids:
        (folder / "done" / (name + ".md")).write_text(FILE % (name, ""), encoding="utf-8")
    (folder / "pie-js-31-another-task.md").write_text(FILE % ("pie-js-31-another-task", ""), encoding="utf-8")
    return str(folder)


def test_the_open_stages_of_an_umbrella_are_the_files_still_open_in_stage_order(tmp_path):
    folder = tasks(tmp_path)
    assert taskfile.umbrella_stages(folder, UMBRELLA, BLOCKED_ON) == STAGES[3:], "s1-s3 are under done/, another task is no stage"
    assert [taskfile.stage_label(UMBRELLA, stage) for stage in STAGES] == ["s1", "s2", "s3", "s4", "s5"]
    assert taskfile.umbrella_stages(str(tmp_path / "nothing"), UMBRELLA, BLOCKED_ON) == []
    many = tmp_path / "many"
    many.mkdir()
    for number in (10, 2, 1):
        (many / ("u-s%d-x.md" % number)).write_text("x")
    assert taskfile.umbrella_stages(str(many), "u", "") == ["u-s1-x", "u-s2-x", "u-s10-x"], "by number, not by letters"


def test_the_sentence_names_the_open_stages_and_only_an_umbrellas_blocked_on_gets_it():
    said = {"blocked_on": BLOCKED_ON}
    blocked = parked.file_hold(said)
    assert blocked.startswith("the file says it is blocked: blocked_on: split into")
    assert parked.umbrella_wait(UMBRELLA, blocked, said, STAGES[3:]) == SENTENCE
    assert parked.umbrella_wait(UMBRELLA, blocked, said, STAGES) == "waits for its stages: s1, s2, s3, s4, s5 (closes itself when they merge)"
    assert parked.umbrella_wait("u", blocked, said, ["u-s%d-x" % n for n in range(1, 10)]).startswith("waits for its stages: s1, s2, s3, s4, s5, s6, +3 (closes")
    assert parked.umbrella_wait(UMBRELLA, blocked, said, []) == "waits for its stages (closes itself when they merge)", "none found open: still no advice to remove anything"
    person = {"blocked_on": "waiting for the vendor's answer about the licence"}
    assert parked.umbrella_wait(UMBRELLA, parked.file_hold(person), person, STAGES) == "", "a blocked_on that names something else keeps the plain sentence"
    assert parked.umbrella_wait(UMBRELLA, "the task file is under docs/TASKS/done/", said, STAGES) == "", "so do the other file holds"


def test_the_dispatcher_says_so_with_its_own_code_and_a_blocked_on_for_a_person_keeps_the_old_line(autodispatch, tmp_path, monkeypatch):
    ad = autodispatch
    monkeypatch.setattr(ad, "PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setattr(ad, "GOAL_DIR", str(tmp_path / "goals"))
    (tmp_path / "goals").mkdir()
    monkeypatch.setattr(ad, "run_read", lambda what: [] if what == "rows" else {})
    tasks(tmp_path)
    row = {"id": UMBRELLA, "severity": "minor", "boxes": 0, "todo": 0, "words": 50}
    ok, why, category = ad.judge_task(PROJECT, dict(row), {"marks": {}, "judged": {}}, {}, {})
    assert (ok, why, category) == (False, SENTENCE, "other")
    assert ad.hold_code(why) == "umbrella"
    other = tmp_path / "second"
    other.mkdir()
    monkeypatch.setattr(ad, "PROJECTS_ROOT", str(other / "projects"))
    tasks(other, blocked_on="waiting for the vendor's answer about the licence")
    ok, why, category = ad.judge_task(PROJECT, dict(row), {"marks": {}, "judged": {}}, {}, {})
    assert (ok, category) == (False, "other") and why.startswith("the file says it is blocked: blocked_on: waiting for the vendor") and ad.hold_code(why) == "blocked"


def test_the_panel_says_it_in_ukrainian_with_no_advice_to_edit_the_file():
    from rigcore.panel import holds
    group = holds.group({"project": PROJECT, "why": SENTENCE, "code": "umbrella", "category": "other"})
    assert group["line"] == "чекає на свої етапи: s4, s5 (закриється сама, коли їх зіллють)"
    assert group["unblock"] == "нічого: rig закриє її сам, коли етапи зіллють" and "blocked_on" not in group["unblock"]
    plain = holds.group({"project": PROJECT, "why": "the file says it is blocked: blocked_on: waiting for the vendor", "code": "blocked", "category": "other"})
    assert "blocked_on" in plain["unblock"], "the advice stays for a blocked_on that names something else"
