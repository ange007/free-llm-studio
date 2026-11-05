"""Room efficiency step 2 (docs/research/2026-11-03-room-efficiency-plan.md, re-targeted by the lifecycle plan D2).

The splitter asked the queue's door only for paths and the existing-test rule; a stage whose steps or acceptance name a scratch directory, another repository or a
host path passed the splitter and was refused (or parked) at the door. Now `split.validate_plan` asks `taskready.check_ready` once per stage - the door's whole rule
set - and the basename exemption of a stage-0 carry is the spec's own path, never any file of that name.
"""
import test_taskready_stage_paths_2026_10_31 as base


def _problems(tmp_path, **changes):
    _ready, _c, split = base._mods()
    root = base._tree(tmp_path)
    more = changes.pop("more", {})
    return base._validate(split, root, base._plan_stage(**changes), **more)


def test_a_stage_that_names_a_scratch_directory_is_not_written(tmp_path):
    bad = _problems(tmp_path, steps=["Write packages/pie/e2e/new.spec.ts using .scratch/fixture.json and make it pass"])
    assert any("stage 1: the queue's door would refuse it (scratch" in p for p in bad), bad


def test_a_stage_that_reaches_into_another_repository_or_a_host_path_is_not_written(tmp_path):
    bad = _problems(tmp_path, acceptance="the spec passes and ../other-lib/src/x.ts is unchanged")
    assert any("other_repo" in p for p in bad), bad
    bad = _problems(tmp_path, acceptance="the spec passes and /opt/stacks/pie/config.json is read")
    assert any("outside_project" in p for p in bad), bad


def test_a_clean_stage_passes_the_whole_door(tmp_path):
    assert _problems(tmp_path) == []


def test_the_stage_0_exemption_is_the_specs_own_path_not_any_file_of_that_name(tmp_path):
    carried = "packages/pie/e2e/carried.spec.ts"
    mine = dict(files=["packages/pie/src/other.ts"], new_files=[], check="npx playwright test " + carried, steps=["Make %s pass" % carried])
    assert not [p for p in _problems(tmp_path, more={"known_specs": (carried,)}, **mine) if "never collected" in p or "does not exist" in p]
    elsewhere = "packages/pie/test/e2e/carried.spec.ts"                    # the same name, a directory the runner never reads
    bad = _problems(tmp_path, more={"known_specs": (carried,)}, files=["packages/pie/src/other.ts"], new_files=[elsewhere],
                    check="npx playwright test " + elsewhere, steps=["Write %s and make it pass" % elsewhere])
    assert any("never collected" in p and elsewhere in p for p in bad), bad
