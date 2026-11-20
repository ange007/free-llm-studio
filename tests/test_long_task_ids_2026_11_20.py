"""A task id the rig writes stays within what the task door takes; an id written before the cap stays editable (2026-11-20).

pie-js 78 s3 and s4 (156 and 158 characters) were refused by the door (`TASK_ID_RE`, 151): the splitter and every re-cut appended `-s<N>-<slug>` to the
parent's whole id. New ids are capped (`taskfile.capped_id`: the slug's end gives way to a stable `-<hash>`), and the door reads up to `TASK_ID_MAX`."""
import conftest  # noqa: F401
import rigcore.review.improvements as improve
import rigcore.split as sp
from rigcore.common import taskfile

NEW, OLD = taskfile.TASK_ID_NEW_MAX, taskfile.TASK_ID_MAX
SAFE = taskfile.TASK_ID_RE


def _stage(slug):
    return {"slug": slug}


def test_the_door_reads_the_ids_written_before_the_cap_and_still_refuses_a_runaway():
    assert SAFE.match("a" * 156) and SAFE.match("a" * 158) and SAFE.match("a" * OLD)
    assert not SAFE.match("a" * (OLD + 1)) and not SAFE.match("../" + "a" * 20)
    assert NEW < 156 < OLD


def test_a_stage_id_that_fits_is_unchanged():
    assert sp.stage_id("pie-js-78", 3, _stage("render-placeholder")) == "pie-js-78-s3-render-placeholder"


def test_a_long_stage_id_is_capped_keeps_the_parent_and_the_cut_and_is_unique():
    parent = "pie-js-78-" + "a-long-parent-name-" * 6 + "end"
    one = sp.stage_id(parent, 3, _stage("render-the-thumbnail-placeholder-in-display-mode-not-export-mode"))
    two = sp.stage_id(parent, 3, _stage("render-the-thumbnail-placeholder-in-display-mode-not-export-form"))
    assert len(one) <= NEW and len(two) <= NEW and one != two
    assert one.startswith(parent + "-s3-") and SAFE.match(one)
    assert one == sp.stage_id(parent, 3, _stage("render-the-thumbnail-placeholder-in-display-mode-not-export-mode")), "stable"
    assert "--" not in one and not one.endswith(("-", "."))


def test_a_resplit_of_a_stage_whose_own_id_is_already_long_still_fits():
    parent = "x" * 156                                      # an id from before the cap (pie-js 78 s3)
    sid = sp.stage_id(parent, 4, _stage("two-tests-from-the-note"))
    assert len(sid) <= NEW and SAFE.match(sid) and "-s4-" in sid
    assert sid != sp.stage_id(parent, 5, _stage("two-tests-from-the-note"))


def test_an_improvement_id_is_the_parent_and_its_suffix_when_it_fits_and_a_hashed_one_when_not():
    assert improve.improvement_task_id("demo-12-cart-total") == "demo-12-cart-total-improvements"
    one, two = improve.improvement_task_id("p" * 160), improve.improvement_task_id("p" * 159 + "q")
    assert len(one) <= NEW and one.endswith(improve.SUFFIX) and one != two and SAFE.match(one)
