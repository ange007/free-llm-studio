"""rig-dispatch-2026-10-23-a-task-is-checked-for-readiness-before-it-enters-the-queue: ONE readiness check at the door of the queue.

Tasks are written by strong reviewers and carried out by weaker free models that see the project's tree only. `rigcore.common.taskready.check` decides, once,
whether a room can carry one out alone: its evidence paths are in the tree, it names a check, it leans on no scratch directory, other repository or host
path, and it is small enough for one room (`needs_split` is a note that makes the dispatcher scout first, not a refusal). The same function is the door of
`taskedit.apply` (a move to the queue), `taskwrite.add_task_write`, `improvefile`, the Proposals page, the rig-ops MCP (`task_check`, `task_propose`) and
`split.size_marker` (the dispatcher's scout-first). One test per rule, four real pie-js task files as fixtures, one per way a task fails, and a ratchet
that fails when the writing skill or the MCP restates a rule the check owns.
"""
import json
import os
import re

import conftest

import rigcore.common.settings as settings
import rigcore.common.taskfile as taskfile
import rigcore.common.taskready as ready
import rigcore.split as split

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "pie_js_tasks")
CHECK = "the check is tests/test_x.py::test_it"


def _put(root, *rels):
    for rel in rels:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x\n", encoding="utf-8")


def _task(evidence=(), acceptance=CHECK, body="# T\n\nDo it.\n", **more):
    fields = [("id", "demo-1-t"), ("project", more.pop("project", "demo")), ("severity", "minor"), ("evidence", list(evidence)), ("acceptance", acceptance)] + list(more.items())
    text = taskfile.render_task(fields, body)
    return taskfile.parse(text)[0], taskfile.split(text)[1]


def _codes(root, evidence=(), **more):
    meta, body = _task(evidence, **more)
    return [(item["code"], item["detail"].get("path", "")) for item in ready.check_ready(str(root), meta, body, split_above_h=6)]


def _fixture(name):
    with open(os.path.join(FIXTURES, name + ".md"), encoding="utf-8") as handle:
        return handle.read()


# ---------------------------------------------------------------------------------------------------------------- evidence paths exist

def test_an_evidence_path_that_is_in_the_tree_is_ready_and_a_missing_one_is_named(tmp_path):
    _put(tmp_path, "src/app.py", "docs/notes.md")
    assert _codes(tmp_path, ["src/app.py:12 holds the loop", "docs/notes.md, section 2"]) == []
    assert _codes(tmp_path, ["src/app.py:12", "src/gone.py:3 is where it breaks"]) == [("evidence_missing", "src/gone.py")]
    assert _codes(tmp_path, ["`src/app.py:10-40` and src/other/"]) == [("evidence_missing", "src/other/")], "a directory is a path too"


def test_a_path_is_found_by_its_tail_so_a_package_inside_the_repository_counts(tmp_path):
    _put(tmp_path, "devtools-stacks/rig-core/rigcore/panel/taskedit.py")
    assert _codes(tmp_path, ["rigcore/panel/taskedit.py apply() checks too little"]) == []
    assert _codes(tmp_path, ["rigcore/panel/nothing.py apply()"]) == [("evidence_missing", "rigcore/panel/nothing.py")]


def test_urls_shas_globs_routes_and_prose_are_not_paths(tmp_path):
    _put(tmp_path, "src/app.py")
    evidence = ["https://example.com/a/b/c.html shows it, and commit bef9d95 (a51bcac) changed it", "`grep -rn x packages/*/src/*.ts` finds 3, and/or read/write, 1/2, km/h",
                "the route /api/dash/task-edit answers 400; Node.js and e.g. i.e. are words", "git show 7b84692:src/app.py | wc -l"]
    assert _codes(tmp_path, evidence) == []


def test_a_bare_file_name_counts_with_a_line_or_a_known_extension(tmp_path):
    assert _codes(tmp_path, ["a screenshot shot-1.png shows it"]) == [("evidence_missing", "shot-1.png")]
    assert _codes(tmp_path, ["view.ts:12 handles it"]) == [("evidence_missing", "view.ts")]
    assert _codes(tmp_path, ["view.ts handles it, and Vue.js too"]) == [], "a name with no line and no file-like extension is prose"
    _put(tmp_path, "pkg/view.ts")
    assert _codes(tmp_path, ["view.ts:12 handles it"]) == []


# ---------------------------------------------------------------------------------------------------------------- the task names a check

def test_a_task_names_a_check_in_its_acceptance_its_body_or_a_check_field(tmp_path):
    for acceptance in ("tests/test_x.py::test_it passes", "src/app.spec.ts goes green", "`npm run test:e2e` shows no change", "rig/slot-test mine tests/test_a.py is green",
                       "the proj-test run of the unit suite is green", "test_the_loop_exits fails before and passes after"):
        assert _codes(tmp_path, [], acceptance=acceptance) == [], acceptance
    assert _codes(tmp_path, [], acceptance="it works well", body="# T\n\nRun vitest on the element package.\n") == []
    assert _codes(tmp_path, [], acceptance="it works well", check="npm test") == []
    assert _codes(tmp_path, [], acceptance="it works well", check="make it green") == [("check_unmeasurable", "")], "a prose check the dispatcher cannot run is refused at the door"
    assert _codes(tmp_path, [], acceptance="it works well") == [("no_check", "")]
    assert _codes(tmp_path, [], acceptance="e2e drives a gesture and asserts the box grew") == [("no_check", "")], "a word is not a named check"


# ---------------------------------------------------------------------------------------------------------------- nothing the room cannot see

def test_a_scratch_directory_is_refused_wherever_it_is_named(tmp_path):
    assert _codes(tmp_path, ["free-llm-studio/.scratch/shot.png shows it"]) == [("scratch", "free-llm-studio/.scratch/shot.png")]
    assert _codes(tmp_path, [], body="# T\n\nSee .scratch/review.md for the review.\n") == [("scratch", ".scratch/review.md")]
    assert _codes(tmp_path, [".scratch/a.png:3"]) == [("scratch", ".scratch/a.png")]


def test_another_repository_is_refused_in_the_evidence_and_the_acceptance(tmp_path):
    assert _codes(tmp_path, ["../other/src/a.py:3"]) == [("other_repo", "../other/src/a.py")]
    assert _codes(tmp_path, ["free-llm-studio/rigcore/x.py:3"]) == [("other_repo", "free-llm-studio/rigcore/x.py")], "the rig's own tree is another repository for a project"
    assert _codes(tmp_path, [], acceptance=CHECK + " and ../other/README.md matches") == [("other_repo", "../other/README.md")]
    side = tmp_path / "beside"
    (side / "mine").mkdir(parents=True)
    (side / "beside-sibling" / ".git").mkdir(parents=True)
    assert _codes(side / "mine", ["beside-sibling/src/a.py:3"]) == [("other_repo", "beside-sibling/src/a.py")], "a git repository beside the project is another repository"
    assert ready.check_ready(str(tmp_path), *_task(["free-llm-studio/x.py:3"], project="free-llm-studio")) == [{"code": "evidence_missing", "detail": {"path": "free-llm-studio/x.py"}}], "the rig's own project is not another"


def test_an_absolute_host_path_outside_the_project_is_refused_unless_it_is_inside_it(tmp_path):
    _put(tmp_path, "src/app.py")
    assert _codes(tmp_path, ["/opt/stacks/studio-bridge/bridge.py:40 holds it"]) == [("outside_project", "/opt/stacks/studio-bridge/bridge.py")]
    assert _codes(tmp_path, ["~/Domains/x/a.md and C:\\Users\\me\\a.txt"]) == [("outside_project", "~/Domains/x/a.md"), ("outside_project", "C:\\Users\\me\\a.txt")]
    assert _codes(tmp_path, ["%s/src/app.py:3" % tmp_path.as_posix()]) == [], "an absolute path inside the project's tree is the project's own file"
    assert _codes(tmp_path, ["%s/src/gone.py:3" % tmp_path.as_posix()]) == [("evidence_missing", "%s/src/gone.py" % tmp_path.as_posix())]


# ---------------------------------------------------------------------------------------------------------------- size

def test_an_estimate_above_the_setting_is_a_note_that_makes_the_scout_split_first(tmp_path):
    meta, body = _task([], estimate_h="24")
    found = ready.check_ready(str(tmp_path), meta, body, split_above_h=6)
    assert found == [{"code": "needs_split", "detail": {"hours": "24", "above": "6"}}]
    assert ready.refusals(found) == [] and ready.notes(found) == found, "a warning never refuses the move"
    assert ready.check_ready(str(tmp_path), *_task([], estimate_h="6"), split_above_h=6) == [], "the limit itself is allowed"
    assert ready.check_ready(str(tmp_path), *_task([], estimate_h="10"), split_above_h=12) == []
    assert ready.check_ready(str(tmp_path), *_task([]), split_above_h=6) == [], "no estimate, no note"
    assert ready.estimate_hours("1,5 h") == 1.5 and ready.estimate_hours("soon") is None


def test_the_limit_is_a_registered_setting_and_the_dispatcher_reads_the_same_rule():
    live = conftest.registry()                       # the settings module `ready` reads at call time, pointed at this test's own EMPTY store (never the host's: CT 109 holds the owner's 8)
    assert not os.path.exists(live.STORE) and not os.path.exists(live.STORE_RO), "the default is asserted against an empty store"
    entry = live.BY_KEY[ready.SETTING]
    assert (entry.default, entry.kind, entry.group) == (6, "int", "work") and ready.split_above_hours() == entry.default
    assert ready.split_above_hours(9) == 9.0
    big, small = "---\nid: a\nestimate_h: 24\n---\n\n# A\n", "---\nid: a\nestimate_h: 2\n---\n\n# A\n"
    assert "estimate_h 24 h, above 6 h" in split.size_marker(big) and split.size_marker(small) == ""
    assert split.estimate(big)["large"] is True and split.estimate(small)["large"] is False, "the dispatcher's own size decision folds the readiness rule in"
    assert split.size_marker("---\nid: a\nsize: large\nestimate_h: 24\n---\n").startswith("size: "), "an author's own marker still wins"


def test_every_finding_has_its_words_in_both_languages_with_the_names_it_carries():
    for language in ("en", "uk"):
        with open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "i18n", language + ".json"), encoding="utf-8") as handle:
            catalogue = json.load(handle)
        for code in ready.RULES:
            text = catalogue["panel.taskready." + code]
            assert text and "{" not in text.replace("{path}", "").replace("{hours}", "").replace("{above}", "").replace("{project}", "").replace("{why}", "").replace("{values}", "").replace("{words}", ""), (language, code)
        said = ready.describe_findings([{"code": "evidence_missing", "detail": {"path": "a/b.py"}}, {"code": "needs_split", "detail": {"hours": "24", "above": "6"}}], catalogue)
        assert "a/b.py" in said[0] and "24" in said[1] and "6" in said[1]
        assert ready.describe_findings([{"code": "no_such_code", "detail": {}}], catalogue) == ["no_such_code"]
    assert set(ready.WARNINGS) <= set(ready.RULES)


# ---------------------------------------------------------------------------------------------------------------- the real pie-js tasks

def _real(tmp_path, name, files):
    _put(tmp_path, *files)
    text = _fixture(name)
    return [(item["code"], item["detail"].get("path", ""), item["detail"].get("hours", "")) for item in ready.check_ready_text(str(tmp_path), text)]


def test_the_task_that_names_its_command_and_cites_real_files_is_ready(tmp_path):
    files = ["examples/pie-core.js", "compose.demo.yaml", "packages/element/e2e/prepare.mjs"]
    assert _real(tmp_path, "pie-js-untrack-example-bundles", files) == []


def test_a_task_that_cites_a_screenshot_outside_the_tree_and_names_no_check_is_not_ready(tmp_path):
    files = ["docs/ARCHITECTURE-2026-09-29.md", "packages/element/src/pie-editor/view.ts"]
    assert _real(tmp_path, "pie-js-touch-object-gestures", files) == [("evidence_missing", "piejs-mobile-text-added.png", ""), ("no_check", "", "")]


def test_a_task_estimated_at_24_hours_is_ready_but_for_the_scout_to_split_it_first(tmp_path):
    files = ["packages/element/src/pie-editor.ts", "packages/element/src/pie-editor/styles.ts", "packages/element/src/pie-editor/layers.ts", "docs/ARCHITECTURE-2026-09-29.md"]
    found = _real(tmp_path, "pie-js-element-second-split", files)
    assert found == [("needs_split", "", "24")], found


def test_a_task_with_real_evidence_and_a_vague_acceptance_is_refused_for_its_check_and_noted_for_its_size(tmp_path):
    files = ["packages/core/src/types.ts", "packs/frames/print.pack.json", "packages/core/src/objects/svg.ts"]
    assert _real(tmp_path, "pie-js-pdf-export", files) == [("no_check", "", ""), ("needs_split", "", "10")]


def test_a_camel_case_test_file_names_a_check_and_an_ordinary_word_does_not(tmp_path):
    for acceptance in ("tests/Feature/PushTokenTest.php stays green", "PushTokenTests.php::testIt passes", "src/app.spec.ts goes green"):
        assert _codes(tmp_path, [], acceptance=acceptance) == [], acceptance
    for acceptance in ("it is the latest.txt contest", "the attest.md is read"):
        assert _codes(tmp_path, [], acceptance=acceptance) == [("no_check", "")], acceptance


# ---------------------------------------------------------------------------------------------------------------- the skill, the MCP and the pointer

SKILL = os.path.join(conftest.REPO_ROOT, ".claude", "skills", "rig-task-writing", "SKILL.md")
ROOM_SKILL = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "openhands-canvas", "skills", "task-writing", "SKILL.md")
RIG_OPS = os.path.join(conftest.REPO_ROOT, "rig", "mcp", "rig_ops.py")


def _text(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _block(name):
    found = re.search(r"```%s\n(.*?)\n```" % name, _text(SKILL), re.S)
    assert found, name
    return found.group(1) + "\n"


def test_the_skills_good_example_passes_the_check_and_its_bad_one_does_not(tmp_path):
    good = _block("good-task")
    for path in ready.named_paths(taskfile.parse(good)[0]["evidence"]):
        _put(tmp_path, path.split(":")[0])
    assert ready.check_ready_text(str(tmp_path), good, split_above_h=6) == [], "the example a writer copies must pass the check it is taught for"
    bad = [item["code"] for item in ready.check_ready_text(str(tmp_path), _block("bad-task"), split_above_h=6)]
    assert sorted(bad) == sorted(["bad_severity", "no_check", "outside_project", "needs_split"]), bad


def test_the_skill_the_room_pointer_and_the_mcp_restate_no_rule_the_check_owns():
    owned = [ready.SCRATCH, ready.SETTING, "split_above_h"] + list(ready.CHECK_COMMANDS) + list(ready.RULES)
    for path in (SKILL, ROOM_SKILL, RIG_OPS):
        text = _text(path).lower()
        for word in owned:
            assert word.lower() not in text, "%s restates %r: the check owns it, point at its messages" % (os.path.basename(os.path.dirname(path)) + "/" + os.path.basename(path), word)
        if path != RIG_OPS:                                  # the server has `since="6h"` log windows of its own; the teaching texts have no number of hours of the limit
            assert not re.search(r"\b%d ?(h|hours)\b" % settings.BY_KEY[ready.SETTING].default, text), "the limit is the setting's, not the skill's"


def test_the_skill_names_the_severities_the_dispatcher_sorts_by_and_the_door_that_writes():
    text = _text(SKILL)
    for word in taskfile.SEVERITIES:
        assert "`%s`" % word in text, word
    assert "task_propose" in text and "task_check" in text and "by hand" in text
    assert "rig-task-writing" in _text(os.path.join(conftest.REPO_ROOT, ".claude", "skills", "rig-proposals", "SKILL.md"))
    assert "rig-task-writing" in _text(os.path.join(conftest.REPO_ROOT, ".claude", "skills", "rig-change", "SKILL.md"))
    pointer = _text(ROOM_SKILL)
    assert ".claude/skills/rig-task-writing/SKILL.md" in pointer and len(pointer.splitlines()) < 25, "a pointer, not a second copy"
    assert "taskready" in _text(os.path.join(conftest.REPO_ROOT, "docs", "OPERATOR.md")) and "task_propose" in _text(os.path.join(conftest.REPO_ROOT, "docs", "OPERATOR.md"))


def test_the_launcher_is_what_mcp_json_starts_and_it_is_valid_shell():
    config = json.loads(_text(os.path.join(conftest.REPO_ROOT, ".mcp.json")))
    args = config["mcpServers"]["rig-ops"]["args"]
    assert config["mcpServers"]["rig-ops"]["command"] == "wsl" and "rig/mcp/run-rig-ops.sh" in args[-1] and "-lc" not in args, args
    launcher = os.path.join(conftest.REPO_ROOT, "rig", "mcp", "run-rig-ops.sh")
    import subprocess
    done = subprocess.run(["bash", "-n", launcher], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    text = _text(launcher)
    assert "--check" in text and "--offline" in text and "rig-ops-launch.log" in text and "exec uv run" in text
    assert "--check" in _text(RIG_OPS) and "sys.exit(0)" in _text(RIG_OPS)
