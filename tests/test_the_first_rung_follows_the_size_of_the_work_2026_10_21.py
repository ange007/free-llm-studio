"""The first rung follows the work's size, from data (owner, 2026-10-21, "a smart ladder", change 2).

small -> `code`, medium -> `strong` as the FIRST rung, large -> split. Medium is decided by the lines the files a task or stage must change hold
today (tests and new files not counted) plus what a heavy check (jsdom, a custom element, a browser runner) weighs - never by the count of files.
Staged tasks bypass the scout, so their route is computed by rules alone (no model): the dispatcher writes `lane:` into the stage file before its
room opens, the splitter writes it when it renders the stage, and an author's own `lane:` is never overwritten. Money is never a first rung.

The calibration is pie-js-30 stages 4 and 5 (2026-10-21): they change tool-panel.ts (1279 lines) and pie-editor.ts and add a jsdom `<pie-editor>`
test; stage 3 (a pure helper in a small file) stays on `code`.
"""
import json

import test_scout as ts

CHECK = "check: npx vitest run src/__tests__/t.test.ts\n"
STAGE = "parent-1-s1-the-first-part"


def _stage(files="src/a.ts", extra=CHECK):
    return ts._task(STAGE, files, extra)


def _commits(root):
    return int(ts._git(root, "rev-list", "--count", "HEAD").strip())


def test_a_medium_stage_gets_lane_strong_written_before_its_room_opens_and_it_is_written_once(tmp_path):
    root = ts._repo(tmp_path, {STAGE: _stage()}, big=700)
    ad = ts._ad(tmp_path)

    def boom(task):
        raise AssertionError("a stage is routed by rules: no model call")
    ad.scout_complete_for = boom
    ad.split_complete_for = boom
    assert ad.pick_after_split(ts._cands(STAGE), {}, True)[2]["id"] == STAGE
    meta, text = ts._front(root, STAGE)
    assert meta["lane"] == "strong"
    assert ts._git(root, "log", "-1", "--format=%s").startswith("route: %s starts on strong" % STAGE)
    _s, _sp, ladder = ts._mods()
    assert ladder.first_rung(text) == ("strong", "the task file routes this task to lane strong")
    before = _commits(root)
    assert ad.pick_after_split(ts._cands(STAGE), {}, True)[2]["id"] == STAGE
    assert _commits(root) == before, "the lane stands: nothing is written again"


def test_a_small_stage_stays_on_the_code_lane_and_writes_nothing(tmp_path):
    root = ts._repo(tmp_path, {STAGE: _stage()})
    ad = ts._ad(tmp_path)
    before = _commits(root)
    assert ad.pick_after_split(ts._cands(STAGE), {}, True)[2]["id"] == STAGE
    meta, text = ts._front(root, STAGE)
    assert "lane" not in meta and _commits(root) == before
    assert ts._mods()[2].first_rung(text)[0] == "code"


def test_an_authors_lane_and_scout_skip_are_never_overwritten(tmp_path):
    mine = ts._task("mine-1-s1-part", "src/a.ts", CHECK + "lane: code\n")
    skip = ts._task("skip-1", "src/a.ts", "scout: skip\n")
    root = ts._repo(tmp_path, {"mine-1-s1-part": mine, "skip-1": skip}, big=700)
    ad = ts._ad(tmp_path)
    before = _commits(root)
    assert ad.pick_after_split(ts._cands("mine-1-s1-part"), {}, True)[2]["id"] == "mine-1-s1-part"
    assert ad.pick_after_split(ts._cands("skip-1"), {}, True)[2]["id"] == "skip-1"
    assert _commits(root) == before and ts._front(root, "mine-1-s1-part")[0]["lane"] == "code" and "lane" not in ts._front(root, "skip-1")[0]


def test_a_dry_run_says_where_it_would_start_and_writes_nothing(tmp_path, capsys):
    root = ts._repo(tmp_path, {STAGE: _stage()}, big=700)
    ad = ts._ad(tmp_path)
    before = _commits(root)
    assert ad.pick_after_split(ts._cands(STAGE), {}, False)[2]["id"] == STAGE
    assert "would be written: starts on strong" in capsys.readouterr().out and _commits(root) == before and ts._git(root, "status", "--porcelain") == ""


def test_the_splitter_writes_the_lane_of_a_medium_stage_and_none_for_a_small_one(tmp_path):
    root = ts._repo(tmp_path, {}, big=700)
    s, sp, ladder = ts._mods()
    lane_of = s.stage_lane_for(str(root))
    big = {"slug": "big", "files": ["src/a.ts", "src/__tests__/t.test.ts"], "new_files": ["src/__tests__/t.test.ts"], "check": "npm test", "acceptance": "x",
           "steps": ["do it"]}
    small = dict(big, files=["src/b.ts"])
    assert lane_of(big) == "strong" and lane_of(small) == ""
    text = sp.render_stage("t-1", ts.PROJECT, "major", 1, big, "", [], "2026-10-21", lane=lane_of(big))
    assert ladder.first_rung(text)[0] == "strong" and "lane: strong" in text
    assert "lane:" not in sp.render_stage("t-1", ts.PROJECT, "major", 1, small, "", [], "2026-10-21", lane=lane_of(small))
    assert "lane:" not in sp.render_stage("t-1", ts.PROJECT, "major", 1, small, "", [], "2026-10-21"), "an old caller passes no lane"


def test_money_is_never_a_first_rung_whatever_the_policy_or_the_file_says():
    s, _sp, ladder = ts._mods()
    for name in ("last-chance", "plan-paid", "lead"):
        assert s.lane_for("medium", dict(s.DEFAULT_POLICY, medium_lane=name)) == ""
        assert ladder.routed_lane("---\nlane: %s\n---\nx" % name) == ""
    assert s.DEFAULT_POLICY["medium_lane"] == "strong" and s.DEFAULT_POLICY["medium_min_lines"] == 600


def test_the_thresholds_and_the_heavy_patterns_are_policy_data(tmp_path):
    s, _sp, _l = ts._mods()
    path = tmp_path / "policy.json"
    path.write_text(json.dumps({"scout": {"medium_min_lines": 100, "heavy_check_lines": 50, "heavy_check_patterns": ["storybook"], "medium_lane": "reasoning"}}))
    policy = s.load_policy(str(path))
    root = ts._repo(tmp_path, {}, big=80)
    plain = s.work_size(str(root), ["src/a.ts"], "npm test", policy)
    assert plain["weight"] == plain["lines"] and s.work_route(plain, policy)[0] == "small"
    heavy = s.work_size(str(root), ["src/a.ts"], "npm run storybook-test", policy)
    assert heavy["heavy"] and heavy["weight"] == heavy["lines"] + 50 and s.work_route(heavy, policy)[0] == "medium"
    assert not s.work_size(str(root), ["src/a.ts"], "npx vitest run x.test.ts jsdom", policy)["heavy"], "the policy's patterns replace the defaults"
    assert s.lane_for("medium", policy) == "reasoning"
    broken = dict(s.DEFAULT_POLICY, heavy_check_patterns=["(unclosed", "jsdom"])
    assert s.work_size(str(root), ["src/a.ts"], "jsdom", broken)["heavy"], "a pattern that is not a regular expression is skipped, not fatal"


# ------------------------------------------------------------------------------------------------------ the calibration: pie-js-30 stages 3, 4, 5

S4 = """---
id: pie-js-30-a-mixed-selection-has-a-style-panel-s4-tool-fields-in-the-panel
project: components/pie-js
source: operator
severity: minor
parent: pie-js-30-a-mixed-selection-has-a-style-panel
files: packages/element/src/pie-editor/tool-panel.ts, packages/element/src/pie-editor.ts, packages/element/src/pie-editor/shared-tool-panel.test.ts, packages/element/src/pie-editor/object-actions.test.ts
new_files: packages/element/src/pie-editor/shared-tool-panel.test.ts
check: npx vitest run packages/element/src/pie-editor/shared-tool-panel.test.ts
acceptance: "With several objects selected and Style open, the panel shows that tool's own fields above the Layer group. shared-tool-panel.test.ts proves all of this in jsdom through `<pie-editor>`."
---

# stage 4
"""
S3 = """---
id: pie-js-30-a-mixed-selection-has-a-style-panel-s3-shared-tool-fields
project: components/pie-js
files: packages/element/src/pie-editor/shared-values.ts, packages/element/src/pie-editor/shared-props.test.ts, packages/element/src/pie-editor/shared-values.test.ts
new_files: packages/element/src/pie-editor/shared-props.test.ts
check: npx vitest run packages/element/src/pie-editor/shared-props.test.ts
acceptance: "shared-values.ts adds `sharedProps(objects, tool, frame)`, pure and with no DOM. shared-props.test.ts covers a plain tool."
---

# stage 3
"""


def test_pie_js_30_stage_4_and_5_start_on_strong_and_stage_3_on_code(tmp_path):
    root = tmp_path / "tree"
    base = root / "packages" / "element" / "src"
    (base / "pie-editor").mkdir(parents=True)
    (base / "pie-editor" / "tool-panel.ts").write_text("x\n" * 1279, encoding="utf-8")
    (base / "pie-editor.ts").write_text("x\n" * 2918, encoding="utf-8")
    (base / "pie-editor" / "shared-values.ts").write_text("x\n" * 90, encoding="utf-8")
    (base / "pie-editor" / "object-actions.test.ts").write_text("x\n" * 97, encoding="utf-8")
    s, _sp, _l = ts._mods()
    lane, why = s.text_route(str(root), S4)
    assert lane == "strong" and "4197 line(s) in 2 file(s)" in why
    s5 = S4.replace("shared-tool-panel.test.ts", "shared-tool-commit.test.ts").replace("files: packages/element/src/pie-editor/tool-panel.ts",
                                                                                       "files: packages/element/src/pie-editor/object-panel.ts, packages/element/src/pie-editor/tool-panel.ts")
    assert s.text_route(str(root), s5)[0] == "strong"
    assert s.text_route(str(root), S3) == ("", ""), "a pure helper in a small file stays on the code lane"
    work = s.work_size(str(root), ["packages/element/src/pie-editor/tool-panel.ts", "packages/element/src/pie-editor/object-actions.test.ts"], "")
    assert work["lines"] == 1279 and list(work["files"]) == ["packages/element/src/pie-editor/tool-panel.ts"], "a test file is not the work"
