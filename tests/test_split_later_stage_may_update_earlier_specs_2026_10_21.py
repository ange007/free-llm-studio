"""rig-split-2026-10-21: a later stage may bring up to date the tests of the earlier stages that cover the same source.

pie-js-32 was split into s0..s4. Stage s3 changed what stage s2's spec asserted (two expectations of three repaints became two); s2's spec was
not in s3's FILES, so four rooms (~15 h) did the work, left the file alone as the brief says and the full-suite gate refused each. The split now
lists, in a stage's FILES, the tests of EARLIER stages that sit on a source file the stage changes too (`split.earlier_specs`), and says in the
stage body that only stale expectations may change. Nothing else grows: a stage on a source no earlier stage touched gets nothing, the make-the-check
stage's test (red on purpose) is never offered, and a room still may not rewrite a failing test that is in no stage's files. Tier 1, no network."""
import conftest  # noqa: F401
import yaml

from test_task_split import BIG, PROJECT, _model, _repo, _run, _split, _stage

AB = "src/__tests__/ab.test.ts"
BC = "src/__tests__/bc.test.ts"
E = "src/__tests__/e.test.ts"


def _s(files, new):
    return {"files": files, "new_files": new}


def test_a_stage_gets_the_tests_of_earlier_stages_on_the_same_source():
    s = _split()
    before = [_s(["src/a.ts", "src/b.ts"], [AB])]
    assert s.earlier_specs(_s(["src/b.ts", "src/c.ts"], [BC]), before) == [AB]


def test_a_stage_on_a_source_no_earlier_stage_touched_gets_nothing():
    s = _split()
    before = [_s(["src/a.ts", "src/b.ts"], [AB]), _s(["src/c.ts"], [BC])]
    assert s.earlier_specs(_s(["src/e.ts"], [E]), before) == []


def test_the_stage_own_files_are_not_repeated_and_the_nearest_stage_comes_first():
    s = _split()
    before = [_s(["src/b.ts"], ["src/__tests__/one.test.ts"]), _s(["src/b.ts"], ["src/__tests__/two.test.ts"])]
    now = _s(["src/b.ts", "src/__tests__/one.test.ts"], [])
    assert s.earlier_specs(now, before) == ["src/__tests__/two.test.ts"]
    assert s.earlier_specs(_s(["src/b.ts"], []), before) == ["src/__tests__/two.test.ts", "src/__tests__/one.test.ts"]


def test_at_most_three_earlier_tests_join_a_stage():
    s = _split()
    before = [_s(["src/b.ts"], ["src/__tests__/t%d.test.ts" % n]) for n in range(6)]
    got = s.earlier_specs(_s(["src/b.ts"], []), before)
    assert len(got) == s.MAX_EARLIER_SPECS == 3
    assert got[0] == "src/__tests__/t5.test.ts"


def test_a_source_file_alone_is_never_offered_only_tests():
    s = _split()
    before = [_s(["src/a.ts", "src/b.ts"], [])]
    assert s.earlier_specs(_s(["src/b.ts"], []), before) == []


def test_render_stage_lists_them_in_files_and_says_what_may_change():
    s = _split()
    stage = _stage("bc-pair", ["src/b.ts", "src/c.ts"], [BC], "npx vitest run " + BC)
    text = s.render_stage("big-1", PROJECT, "major", 2, stage, "big-1-s1-ab-pair", [], "2026-10-21", earlier=[AB, BC])
    meta = yaml.safe_load(text.split("---")[1])
    assert meta["files"] == "src/b.ts, src/c.ts, %s, %s" % (BC, AB)           # BC is the stage's own: not repeated
    assert "Earlier stages' tests on the same source are in FILES (%s)" % AB in text
    assert "nothing else in the file" in text and "is not yours" in text
    plain = s.render_stage("big-1", PROJECT, "major", 2, stage, "big-1-s1-ab-pair", [], "2026-10-21")
    assert "Earlier stages" not in plain and yaml.safe_load(plain.split("---")[1])["files"] == "src/b.ts, src/c.ts, " + BC


def test_a_split_gives_stage_two_the_test_of_stage_one_and_stage_three_nothing(tmp_path):
    plan = {"stages": [
        _stage("ab-pair", ["src/a.ts", "src/b.ts"], [AB], "npx vitest run " + AB),
        _stage("bc-pair", ["src/b.ts", "src/c.ts"], [BC], "npx vitest run " + BC),
        _stage("e-alone", ["src/e.ts"], [E], "npx vitest run " + E + " && npm run typecheck"),
    ]}
    root = _repo(tmp_path, {"big-1": BIG})
    res = _run(tmp_path, root, _model(plan))
    assert res["status"] == "split", res
    meta = {sid: yaml.safe_load(res["files"]["docs/TASKS/%s.md" % sid].split("---")[1]) for sid in res["stages"]}
    first, second, third = (meta[sid] for sid in res["stages"])
    assert first["files"] == "src/a.ts, src/b.ts, " + AB
    assert second["files"] == "src/b.ts, src/c.ts, %s, %s" % (BC, AB)
    assert third["files"] == "src/e.ts, " + E
    assert "check" in second and second["check"] == "npx vitest run " + BC                      # the stage is still measured by its own spec
    assert "Earlier stages' tests" in res["files"]["docs/TASKS/%s.md" % res["stages"][1]]
    assert "Earlier stages' tests" not in res["files"]["docs/TASKS/%s.md" % res["stages"][2]]
