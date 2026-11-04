"""The gate's `check_unmeasurable` (the named test missing on two heads) of a file the rig wrote is no owner card: its parent is re-cut once, by the
path D2 uses for a check that proved nothing on the base. An owner's file keeps its one card. Fixtures: the live park of CT 109, 2026-11-05
(`efi-a11y-aria-on-wrapper-div-s6-...`, a stage the splitter wrote; its parent was split), chat ids stripped."""
import sys

import conftest  # noqa: F401
import test_stage_check_gate as G
import test_who_fixes_a_hold_2026_11_04 as W
from rigcore.common import cause, editsig, parked

PROJECT = "vicus"          # the gate fixtures' project (its check line is measurable); the task ids are the live park's
PARENT = "efi-a11y-aria-on-wrapper-div"
TASK = "efi-a11y-aria-on-wrapper-div-s6-aria-attributes-through-edit-form"
LIVE_LINE = "названий тест не збирається раннером: tests/vitest/unit/a11y/edit-form-inputs-aria.spec.ts"
NONE_RAN = {"exit_code": 0, "output": "No tests executed"}
BASE = "e" * 40


def _gate_world(bridge, tmp_path, monkeypatch, by):
    root = tmp_path / "projects"
    W._write(str(root), PROJECT, PARENT, W.PARENT_TEXT.format(id=PARENT, stages=TASK))
    W._write(str(root), PROJECT, TASK, W.STAGE_TEXT.format(id=TASK, parent=PARENT, by=by))
    import rigcore.common.config as config
    monkeypatch.setattr(config, "projects_root", lambda: str(root))
    monkeypatch.setattr(sys.modules["rigcore.onbase"], "checkout_head", lambda path: BASE)
    m = bridge.module
    state = G._room(bridge, "rs-1", G.VICUS_STAGE, project=PROJECT, task=TASK)
    editsig.observe(config.SNAP_DIR, PROJECT, TASK, "baseline")
    m.sk_call = G._Sk(NONE_RAN, NONE_RAN)
    said = []
    m.check_gate_run("rs-1")
    assert m.unmeasured_round("rs-1", m.recall_goal("rs-1"), "h1", said.append) == "note"
    state["head"] = "h2"
    m.check_gate_run("rs-1")
    return m, config.SNAP_DIR, said


def test_a_stage_the_rig_wrote_unmeasurable_on_two_heads_is_no_card_and_its_finding_is_kept(bridge, tmp_path, monkeypatch):
    m, snaps, said = _gate_world(bridge, tmp_path, monkeypatch, "split")
    assert m.unmeasured_round("rs-1", m.recall_goal("rs-1"), "h2", said.append) == "recut"
    assert parked.read_parks(snaps) == {}, "no owner card"
    kept = parked.take_gate_proofs(snaps)
    assert list(kept) == ["%s/%s" % (PROJECT, TASK)] and kept["%s/%s" % (PROJECT, TASK)]["base"] == BASE[:12]
    assert parked.take_gate_proofs(snaps) == {}, "taken once"


def test_an_owners_file_unmeasurable_on_two_heads_keeps_its_one_card(bridge, tmp_path, monkeypatch):
    m, snaps, said = _gate_world(bridge, tmp_path, monkeypatch, "review")
    assert m.unmeasured_round("rs-1", m.recall_goal("rs-1"), "h2", said.append) == "park"
    assert parked.read_parks(snaps)["%s/%s" % (PROJECT, TASK)]["kind"] == cause.PARK_CHECK_UNMEASURABLE
    assert parked.take_gate_proofs(snaps) == {}


def test_with_the_switch_off_a_rig_stage_is_parked_as_before(bridge, tmp_path, monkeypatch):
    m, snaps, said = _gate_world(bridge, tmp_path, monkeypatch, "split")
    W._fixes(monkeypatch, on=False)
    assert m.unmeasured_round("rs-1", m.recall_goal("rs-1"), "h2", said.append) == "park"


def test_the_dispatcher_re_cuts_the_parent_of_the_gates_finding_once_per_base_head(tmp_path, monkeypatch):
    ad, mods, project = W._proof_world(tmp_path, monkeypatch)
    stage = "t-s1-a-s1-x"
    assert parked.gate_proof_kept(ad.GOAL_DIR, ad.PROJECTS_ROOT, project, stage, LIVE_LINE, "d" * 40) is True
    asked = []

    def run_split(root, project_, task, complete, scratch, **kw):
        asked.append(task)
        return {"status": "split", "stages": ["t-s1-a-s3-z"], "retired": [stage]}
    ad.rig_split = type("S", (), {"run_split": staticmethod(run_split), "recut_note": staticmethod(lambda *a, **k: "RE-CUT")})
    ad.split_complete_for = ad.split_alt_complete_for = lambda task: None
    ad.tell = lambda *a, **k: True
    state = {}
    assert ad.recut_pass([], state, True) is True and asked == ["t-s1-a"]
    assert parked.take_gate_proofs(ad.GOAL_DIR) == {}, "folded into the dispatcher's state"
    assert parked.read_recuts(ad.GOAL_DIR)[project + "/t-s1-a"]["proof_status"] == "split"
    parked.gate_proof_kept(ad.GOAL_DIR, ad.PROJECTS_ROOT, project, stage, LIVE_LINE, "d" * 40)
    assert ad.recut_pass([], state, True) is False and asked == ["t-s1-a"], "the same parent brief and base head: never twice"
