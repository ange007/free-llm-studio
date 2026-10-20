"""2026-10-19..21, CT 109: pie-js-40-s1 (a stage rig-autodispatch split off) was held on every pass "its check is green on the base before any
work": the dispatcher measures it again on each base, and no room, base or `cleared_on` changes that answer - only an edit of the file (a
stricter check) or closing the task does. Every page called it `queued`, the rig's, so it and its stage 2 waited for nobody. The hold is
now a park for the owner (`parked.CHECK_GREEN`), tied to the file's content like a split that ended with a person: a card in "Needs me",
lifted by an edit of the file. Tier 1, no network."""
import os
import time

from rigcore.common import parked
from test_rigcore_dispatcher import _load

GREEN_WHY = "its check is green on the base before any work - done already, or it tests nothing (тест уже проходить)"
TASK_TEXT = "---\nid: s1\nparent: p\ncheck: npx vitest run packages/a/src/hit.test.ts\nfiles: packages/a/src/hit.test.ts\n---\n# stage 1\n"


def _task(root, project, task, text):
    folder = os.path.join(root, project, "docs", "TASKS")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, task + ".md"), "w", encoding="utf-8") as fh:
        fh.write(text)


def test_a_green_check_on_the_base_parks_the_task_for_the_owner_until_its_file_changes(tmp_path, monkeypatch):
    ad, mods = _load(tmp_path)
    eligibility = mods["eligibility"]
    ad.PROJECTS_ROOT = str(tmp_path / "projects")
    ad.GOAL_DIR = str(tmp_path / "goals")
    os.makedirs(ad.GOAL_DIR)
    _task(ad.PROJECTS_ROOT, "components/pie-js", "s1", TASK_TEXT)
    monkeypatch.setattr(eligibility, "check_verdict", lambda project, text, state, run, task="?": ("check_green_on_base", GREEN_WHY, ""))
    ad._LAST.clear()
    assert ad.check_on_base((0, "components/pie-js", {"id": "s1"}), {}, False) is False
    assert parked.read_parks(ad.GOAL_DIR) == {}, "a dry run writes nothing"
    assert ad.check_on_base((0, "components/pie-js", {"id": "s1"}), {}, True) is False
    park = parked.read_parks(ad.GOAL_DIR)["components/pie-js/s1"]
    assert park["kind"] == parked.CHECK_GREEN and park["sig"] == parked.task_sig(ad.PROJECTS_ROOT, "components/pie-js", "s1")

    def hold(cleared=None):
        return parked.owner_hold_detail([], parked.read_parks(ad.GOAL_DIR), "components/pie-js", "s1", cleared, root=ad.PROJECTS_ROOT)

    kind, why = hold()
    assert kind == parked.CHECK_GREEN and why.startswith(GREEN_WHY) and "until the task file changes" in why
    assert mods["explain"].hold_code(why) == "check_green_on_base", "the dispatcher's table and the panel's line keep their code"
    assert hold(cleared=time.time() + 86400)[0] == parked.CHECK_GREEN, "cleared_on changes nothing the base would answer"
    _task(ad.PROJECTS_ROOT, "components/pie-js", "s1", TASK_TEXT.replace("hit.test.ts\n---", "hit.test.ts\ncheck_expect: red\n---"))
    assert hold() == ("", ""), "an edit of the file (a stricter check) lifts it: the next pass measures again"


def test_the_parked_green_stage_is_a_card_in_needs_me_and_no_start_anyway_is_offered():
    import rigcore.panel.inbox as inbox
    import rigcore.panel.rungates as rungates
    row = {"id": "s1", "boxes": 0, "todo": 0, "room": {}, "owner_hold": {"kind": parked.CHECK_GREEN, "reason": GREEN_WHY},
           "cause": {}, "depends_on": ""}
    stage2 = {"id": "s2", "boxes": 0, "todo": 0, "room": {}, "depends_on": "s1"}
    out = inbox.inbox_answer({"components/pie-js": {"open": [row, stage2]}}, now=time.time())
    cards = {c["task"]: c for c in out["cards"]}
    assert cards["s1"]["state"] == "gaveup" and cards["s1"]["reason"]["code"] == "owner_park", "it was `queued`, the rig's"
    assert [(r["task"], r["state"], r["reason"]["code"]) for r in out["rig"]] == [("s2", "waiting", "depends_on")]
    assert rungates.override_of({"gate": "hold", "kind": parked.CHECK_GREEN}) == "", "cleared_on would not move it: no such button"
