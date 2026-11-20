"""Owner, 2026-11-20: the dispatcher reported 0 eligible of 235 open tasks (106 held) and nobody was told.

Measured on CT 109 (last.json and the rig-autodispatch journal, 11:38 and 14:20 UTC): 100 pie-js tasks `canon_dirty` - one improvement proposal left
STAGED in the canonical checkout since 05:04 (the improvement filer's `merge --ff-only` wrote the tree and the index at 03:49:35, then failed on a lock
the bridge's merge held: "advance refused: ... remove the file manually to continue"); 64 `own_repo` (this rig's own repo: never dispatched); 22
`not_ready`, eight of them efi `-improvements` tasks whose `files:` named the task file of the stage they followed (moved to done/, so "a file that is not
in the tree", for good); 20 umbrellas, 18 waiting on dependencies, 3 checks red on the base, 2 blocked, 1 each of the rest.
- `explain.dead_queue` / `dead_queue_line`: open tasks and none eligible for `dispatch.dead_queue_hours` -> a journal line, `dead_queue` in last.json, a
  notice, and rig-health-daily's summary line;
- `taskfile.is_task_path`: the improvement task (`review.improvements`) and the splitter (`split.validate_plan`) never list a task file as a file of the task;
- `taskstore.undo_failed_advance`: a refused advance puts back what it wrote into the checkout (only while HEAD is unmoved and the content is its own)."""
import os
import subprocess

import pytest

import conftest
import rigcore.common.taskfile as taskfile
import rigcore.dispatcher.explain as explain

HOUR = 3600.0


def _held():
    return [{"project": "components/pie-js", "code": "canon_dirty", "count": 100}, {"project": "free-llm-studio", "code": "own_repo", "count": 64},
            {"project": "components/vue-edit-form-inputs", "code": "not_ready", "count": 13}, {"project": "kontrl", "code": "not_ready", "count": 4},
            {"project": "components/vue-edit-form-inputs", "code": "umbrella", "count": 11}]


# ------------------------------------------------------------------------------------------------------------------------------ the dead queue
def test_a_queue_with_open_tasks_and_none_eligible_is_reported_after_the_hours():
    state = {}
    assert explain.dead_queue(state, 1000.0, 235, 0, _held(), 6) is None and state[explain.DEAD_SINCE_KEY] == 1000.0, "the clock starts"
    assert explain.dead_queue(state, 1000.0 + 5.9 * HOUR, 235, 0, _held(), 6) is None
    dead = explain.dead_queue(state, 1000.0 + 6.5 * HOUR, 235, 0, _held(), 6)
    assert dead["open"] == 171 and dead["hours"] == 6.5, "own_repo tasks are never dispatched: they do not count as open"
    assert dead["top"][0] == ("canon_dirty", "components/pie-js", 100) and dead["top"][1] == ("not_ready", "", 17), "a reason in two projects names none"
    assert all(code != "own_repo" for code, _p, _n in dead["top"])
    line = explain.dead_queue_line(dead)
    assert line.startswith("dead queue: 0 of 171 open task(s) eligible for 6.5 h - canon_dirty components/pie-js 100, not_ready 17")


def test_an_eligible_task_or_nothing_open_resets_the_clock_and_zero_hours_is_off():
    state = {}
    explain.dead_queue(state, 0.0, 235, 0, _held(), 6)
    assert explain.dead_queue(state, 7 * HOUR, 235, 1, _held(), 6) is None and explain.DEAD_SINCE_KEY not in state
    explain.dead_queue(state, 8 * HOUR, 64, 0, [{"project": "free-llm-studio", "code": "own_repo", "count": 64}], 6)
    assert explain.DEAD_SINCE_KEY not in state, "only the rig's own tasks open: nothing is dead"
    explain.dead_queue(state, 0.0, 10, 0, [], 6)
    assert explain.dead_queue(state, 100 * HOUR, 10, 0, [], 0) is None, "0 is the owner's off"


def test_the_dispatcher_says_it_once_per_window_and_the_daily_summary_carries_it():
    source = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-autodispatch"), encoding="utf-8").read()
    assert 'dead_queue(state, time.time(), total_open, len(candidates), list(held_by.values()), dead_hours,' in source
    assert 'dead_queue_min_open' in source and 'kind="dead_queue", state=state, every_h=24 * 365' in source and '_LAST["dead_queue"] = dead' in source
    import rigcore.common.settings as settings
    item = settings.BY_KEY["dispatch.dead_queue_hours"]
    assert item.default == 1 and 0 in item.also      # 2026-11-21: one hour (was 6)
    assert settings.BY_KEY["dispatch.dead_queue_min_open"].default == 50
    daily = conftest._load_module_from_path(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-health-daily"), "rig_health_daily_dq", {})
    journal = "mode: on\nnothing to dispatch\ndead queue: 0 of 171 open task(s) eligible for 6.5 h - canon_dirty components/pie-js 100\nmode: on\n"
    parsed = daily.parse_dispatch(journal)
    assert parsed["dead_queue"].startswith("0 of 171 open task(s)") and parsed["ticks"] == 2
    assert daily.parse_dispatch("mode: on\n")["dead_queue"] == ""


def test_a_short_queue_is_not_dead_and_the_notice_is_one_per_episode():
    """Owner, 2026-11-21: the queue is reported after 1 h with none eligible, only while more than `min_open` tasks are open, and once per episode."""
    state = {}
    assert explain.dead_queue(state, 0.0, 30, 0, [], 1, 50) is None and explain.DEAD_SINCE_KEY not in state, "30 open of a threshold of 50: a short queue"
    assert explain.dead_queue(state, 2 * HOUR, 30, 0, [], 1, 50) is None
    assert explain.dead_queue(state, 3 * HOUR, 300, 0, _held(), 1, 50) is None and state[explain.DEAD_SINCE_KEY] == 3 * HOUR
    dead = explain.dead_queue(state, 4.5 * HOUR, 300, 0, _held(), 1, 50)
    assert dead and dead["top"][0][0] == "canon_dirty"
    state["told"] = {explain.DEAD_TOLD_KEY: 4.5 * HOUR}                 # the notice went out for this episode
    assert explain.dead_queue(state, 5 * HOUR, 300, 0, _held(), 1, 50), "still dead: still the same episode, nothing forgotten"
    assert explain.DEAD_TOLD_KEY in state["told"]
    assert explain.dead_queue(state, 6 * HOUR, 300, 2, _held(), 1, 50) is None
    assert explain.DEAD_TOLD_KEY not in state["told"], "the episode ended: the next one may tell again"


# ------------------------------------------------------------------------------------------------------------------- a task file is no task file
def test_a_task_path_is_any_path_under_docs_tasks():
    assert taskfile.is_task_path("docs/TASKS/efi-7.md") and taskfile.is_task_path("./docs/TASKS/done/x.md") and taskfile.is_task_path("docs\\TASKS\\x.md")
    assert not taskfile.is_task_path("docs/README.md") and not taskfile.is_task_path("src/docs/TASKS.ts") and not taskfile.is_task_path("")


def test_the_improvement_task_never_names_a_task_file():
    import rigcore.review.improvements as improve
    items = [{"where": "src/core/ValidationEngine.ts:347", "kind": "other", "what": "normalize -> x"},
             {"where": "docs/TASKS/efi-validation-required-multilang-empty.md:74", "kind": "other", "what": "results in the task doc -> keep them out"}]
    text = improve.render_improvement_task("components/vue-edit-form-inputs", "efi-validation-required-multilang-empty", items, "2026-11-20")
    meta = taskfile.parse(text)[0]
    assert taskfile.flat(meta)["files"] == "src/core/ValidationEngine.ts"
    kept, dropped = improve.screen_improvements(items, None, [])
    assert [k["where"] for k in kept] == ["src/core/ValidationEngine.ts:347"] and dropped == 1, "an item about the task file is not remembered"


def test_the_splitter_drops_a_task_file_from_a_stage():
    conftest._reassert_rigcore_path_priority()
    import importlib
    split = importlib.import_module("rigcore.split")
    stage = {"slug": "fix-it", "title": "t", "files": ["src/a.ts", "docs/TASKS/demo-1-s1-fix-it.md"], "new_files": ["src/a.spec.ts"],
             "check": "npx vitest run src/a.spec.ts", "acceptance": "it passes", "steps": ["Write src/a.spec.ts: the test."]}
    problems = split.validate_plan({"stages": [stage]}, "demo", [], lambda p: p != "src/a.spec.ts", lambda p: True, min_stages=1)
    assert stage["files"] == ["src/a.ts"] and not any("docs/TASKS" in p for p in problems), problems


# ------------------------------------------------------------------------------------------------------------- a refused advance leaves nothing
def _git(root, *args):
    return subprocess.run(["git", "-c", "safe.directory=*", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(root)] + list(args),
                          capture_output=True, text=True, check=True).stdout


@pytest.fixture
def repo(tmp_path):
    import rigcore.common.taskstore as taskstore
    root = tmp_path / "p"
    (root / "docs" / "TASKS" / "proposed").mkdir(parents=True)
    (root / "docs" / "TASKS" / "t-1.md").write_text("old\n")
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    return taskstore, root, _git(root, "rev-parse", "HEAD").strip()


def test_a_refused_advance_puts_back_the_file_it_staged(repo):
    taskstore, root, head = repo
    rel, text = "docs/TASKS/proposed/t-2-improvements.md", "---\nid: t-2-improvements\n---\n# Improvements\n"
    (root / rel).write_text(text)
    _git(root, "add", rel)                                          # what the failed `merge --ff-only` left: the file written AND staged
    changed = "docs/TASKS/t-1.md"
    (root / changed).write_text("new\n")
    _git(root, "add", changed)
    assert taskstore.undo_failed_advance(str(root), head, {rel: text, changed: "new\n"}) == [rel, changed]
    assert _git(root, "status", "--porcelain") == "" and (root / changed).read_text() == "old\n" and not (root / rel).exists()


def test_somebody_elses_edit_or_a_moved_head_is_left_alone(repo):
    taskstore, root, head = repo
    rel = "docs/TASKS/proposed/t-2-improvements.md"
    (root / rel).write_text("the owner's own words\n")
    _git(root, "add", rel)
    assert taskstore.undo_failed_advance(str(root), head, {rel: "what the rig wrote\n"}) == [], "not the content this commit wrote"
    assert (root / rel).exists() and _git(root, "status", "--porcelain").strip() == "A  " + rel
    _git(root, "commit", "-q", "-m", "someone else's advance")
    assert taskstore.undo_failed_advance(str(root), head, {rel: "the owner's own words\n"}) == [], "HEAD moved: another writer's advance"
