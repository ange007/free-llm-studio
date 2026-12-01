"""Tier 1: the panel's three controls (2026-10-19) - a new project, "run now" with a lane, and editing a task file - and the pause/resume buttons.

`rigcore.common.newproject` is the one implementation both doors share: the name rule the Telegram prompt always had, and what a new folder holds.
`rigcore.panel.taskedit`'s text edits keep what they do not touch. `rigcore.panel.rungates.override_of` offers "start anyway" only where the dispatcher
has an owner override. The pages' words exist in both languages. Real scratch git repositories, no host.
"""
import json
import os
import re
import subprocess

import conftest  # noqa: F401
import rigcore.common.i18n as i18n
import rigcore.common.newproject as newproject
import rigcore.common.taskfile as taskfile
import rigcore.panel.projects as projects
import rigcore.panel.taskedit as taskedit
import rigcore.panel.working as working

HERE = os.path.dirname(os.path.abspath(__file__))
PANEL = os.path.join(HERE, "..", "devtools-stacks", "review-panel")
RIGCORE = os.path.join(HERE, "..", "devtools-stacks", "rig-core", "rigcore")


def _git(repo, *args):
    return subprocess.run(["git", "-c", "safe.directory=" + str(repo), "-C", str(repo)] + list(args), capture_output=True, text=True, timeout=30)


# ------------------------------------------------------------------ a new project: one implementation, two doors

def test_the_name_rule_is_the_one_the_telegram_door_uses():
    source = open(os.path.join(RIGCORE, "telegram", "commands_room.py"), encoding="utf-8").read()
    assert "NEW_PROJECT_RE = _newproject.NAME_RE" in source, "the Telegram door reads the shared rule, not a copy"
    assert "_newproject.valid_name(name)" in open(os.path.join(RIGCORE, "telegram", "commands.py"), encoding="utf-8").read()
    assert [newproject.valid_name(n) for n in ("shop-api", "a1", "x.y_z@w", "Shop", "a", "1abc", "a b", "a/b", "..", "a..b", "x.git", "x.", "x" * 42)] == [
        True, True, True, False, False, False, False, False, False, False, False, False, False]


def test_both_doors_promise_the_same_minimal_folder():
    shared = [path for path, _text in newproject.layout("shop-api")]
    assert shared[:2] == ["README.md", ".gitignore"] and "docs/TASKS/.gitkeep" in shared
    asked = i18n.MSG_EN["create_new_project"] % ("shop-api", "shop-api")
    assert "README.md" in asked and ".gitignore" in asked, "what the Telegram prompt asks an agent room to make is what the panel makes"


def test_a_plan_writes_nothing_and_names_what_it_would_make(tmp_path):
    root = tmp_path / "projects"
    root.mkdir()
    shown = newproject.plan(str(root), "Shop-Api", known=["components/pie-js"])
    assert shown["refused"] == "" and shown["name"] == "shop-api" and shown["path"] == str(root / "shop-api")
    assert [f["path"] for f in shown["files"]] == ["README.md", ".gitignore", "docs/TASKS/.gitkeep"] and shown["branch"] == "main"
    assert os.listdir(str(root)) == [], "a plan makes nothing"
    assert shown["digest"] == newproject.plan(str(root), "shop-api")["digest"] != newproject.plan(str(root), "shop-api2")["digest"]


def test_an_existing_name_a_reserved_one_and_a_known_leaf_are_refused(tmp_path):
    root = tmp_path / "projects"
    (root / "Kontrl").mkdir(parents=True)
    assert newproject.refusal(str(root), "kontrl") == "exists", "the same name in another case is the same folder on a synced tree"
    assert newproject.refusal(str(root), "pie-js", known=["components/pie-js"]) == "exists", "a known project's last segment is taken"
    assert newproject.refusal(str(root), "libs") == "reserved" and newproject.refusal(str(root), "BAD name") == "invalid"
    assert newproject.refusal(str(tmp_path / "nowhere"), "shop-api") == "no_root"
    assert newproject.refusal(str(root), "shop-api") == ""


def test_create_makes_the_folder_the_files_a_repository_and_one_commit_and_pushes_nothing(tmp_path):
    root = tmp_path / "projects"
    root.mkdir()
    shown = newproject.plan(str(root), "shop-api")
    made, why = newproject.create(str(root), "shop-api", shown["digest"])
    assert why == "" and made["name"] == "shop-api" and made["path"] == str(root / "shop-api")
    folder = root / "shop-api"
    assert (folder / "README.md").read_text(encoding="utf-8").startswith("# shop-api") and (folder / ".gitignore").is_file() and (folder / "docs" / "TASKS" / ".gitkeep").is_file()
    assert _git(folder, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() == "main"
    log = _git(folder, "log", "--format=%an <%ae>|%s").stdout.strip().splitlines()
    assert log == ["owner <owner@panel>|project: shop-api"] and made["commit"] == _git(folder, "rev-parse", "HEAD").stdout.strip()[:12]
    assert _git(folder, "remote").stdout.strip() == "", "never pushed, nothing to push to"
    assert sorted(os.listdir(str(root))) == ["shop-api"], "nothing outside the folder"


def test_create_without_the_digest_the_owner_saw_does_nothing_and_a_second_create_is_refused(tmp_path):
    root = tmp_path / "projects"
    root.mkdir()
    assert newproject.create(str(root), "shop-api", "") == (None, "stale") and newproject.create(str(root), "shop-api", "0123") == (None, "stale")
    assert os.listdir(str(root)) == []
    shown = newproject.plan(str(root), "shop-api")
    assert newproject.create(str(root), "shop-api", shown["digest"])[1] == ""
    assert newproject.create(str(root), "shop-api", shown["digest"]) == (None, "exists")
    assert newproject.create(str(root), "../escape", newproject.plan(str(root), "../escape")["digest"]) == (None, "invalid")
    assert not os.path.exists(str(tmp_path / "escape")), "never anything outside the projects root"


def test_a_failed_step_removes_what_this_call_made_and_only_that(tmp_path, monkeypatch):
    root = tmp_path / "projects"
    (root / "other").mkdir(parents=True)
    (root / "other" / "keep.txt").write_text("mine", encoding="utf-8")
    monkeypatch.setattr(newproject, "_run_git", lambda path, *args: (1, "boom"))
    assert newproject.create(str(root), "shop-api", newproject.plan(str(root), "shop-api")["digest"]) == (None, "failed")
    assert sorted(os.listdir(str(root))) == ["other"] and (root / "other" / "keep.txt").read_text(encoding="utf-8") == "mine"


# ------------------------------------------------------------------ editing a task file keeps what it does not touch

TASK = """---
id: demo-1-thing
project: demo
source: owner
severity: important
depends_on:
  - "demo-0-first"
evidence:
  - "the owner asked"
acceptance: "it works"
generated_by: owner
proposed_on: 2026-10-01
---

# The thing

Do the thing.

- [ ] one
- [x] two

## Notes

kept
"""


def test_the_title_and_the_goal_are_edited_apart_and_boxes_and_sections_stay():
    head, body = taskedit._fence(TASK)
    assert head.startswith("---\nid:") and head.endswith("\n---") and taskedit.title_goal(body)[0] == "The thing"
    assert taskedit.title_goal(body)[1].startswith("Do the thing.") and "## Notes" in taskedit.title_goal(body)[1]
    retitled = taskedit.with_title_goal(body, "A better title", None)
    assert retitled.startswith("\n\n# A better title\n") and retitled.endswith(body[body.index("Do the thing."):]), "a title edit touches only the title line"
    regoaled = taskedit.with_title_goal(body, None, "New goal.\n\n- [ ] only\n")
    assert "# The thing\n\nNew goal." in regoaled and "## Notes" not in regoaled and regoaled.endswith("- [ ] only\n")
    assert taskedit.with_title_goal("\njust text\n", "T", None).startswith("\n# T\n") and taskedit.title_goal("\njust text\n") == ("", "just text")


def test_a_front_matter_edit_replaces_the_field_in_place_and_leaves_the_rest_of_the_shape():
    new = taskfile.set_fields(TASK, {"severity": "major", "acceptance": "it works, checked", "depends_on": ["demo-0-first", "demo-0-second"]})
    keys = [line.split(":")[0] for line in new.split("---")[1].splitlines() if re.match(r"^[a-z_]+:", line)]
    assert keys == ["id", "project", "source", "severity", "depends_on", "evidence", "acceptance", "generated_by", "proposed_on"], "same keys, same order"
    meta = taskfile.parse(new)[0]
    assert meta["severity"] == "major" and meta["depends_on"] == ["demo-0-first", "demo-0-second"] and meta["evidence"] == ["the owner asked"]
    assert new.endswith(TASK[TASK.index("# The thing"):])


def test_depends_ids_reads_a_list_or_a_string_without_repeats():
    assert taskedit.depends_ids("a, b  c,a") == ["a", "b", "c"] and taskedit.depends_ids(["x", " x ", "y"]) == ["x", "y"] and taskedit.depends_ids("") == []


# ------------------------------------------------------------------ "start anyway" only where the dispatcher has an override

def test_start_anyway_is_offered_for_a_park_and_for_waiting_fix_rounds_and_for_nothing_else():
    import rigcore.panel.rungates as rg
    assert [rg.override_of({"gate": "hold", "kind": k}) for k in ("empty", "check_unmeasurable", "unread", "attempts_day", "ladder", "rejected")] == ["clear"] * 6
    for kind in ("held", "carried", "ready_unmerged", "attempts", "split_person", "file", "decision", "operator_stop"):
        assert rg.override_of({"gate": "hold", "kind": kind}) == "", kind
    assert rg.override_of({"gate": "room", "code": "fix_first"}) == "owner"
    for code in ("full", "limit", "unsafe", "on_it", "task_done"):
        assert rg.override_of({"gate": "room", "code": code}) == "", code
    for gate in ("paused", "task", "ticked", "check", "preflight", "lane", "carry", "origin"):
        assert rg.override_of({"gate": gate, "kind": "empty", "code": "fix_first"}) == "", gate
    assert rg.override_of({}) == ""


def test_the_working_table_lists_the_edit_endpoint_as_changing():
    assert working.working_action_kind("/api/dash/task-edit", "") == working.KIND_MUTATE
    assert working.working_action_kind("/api/dash/task", "hold") == working.KIND_BRAKE and working.working_action_kind("/api/dash/task", "release") == working.KIND_BRAKE
    assert working.working_action_kind("/api/dash/project", "hold") == working.KIND_BRAKE


# ------------------------------------------------------------------ the project list says which task is held

def test_a_task_hold_reaches_the_task_row_and_a_project_hold_the_project_row():
    plain = {"boxes": 4, "todo": 2, "blocked_on": "", "depends_on": "", "owner_hold": None, "age": 0.5, "room": {}}
    tasks = {"demo": {"open": [dict(plain, id="demo-1"), dict(plain, id="demo-2")], "done": 0, "done_recent": []}}
    held = [{"project": "demo", "task": "demo-1", "who": "claude", "why": "by hand", "since": 1.0, "until": 9e9, "text": "taken by claude"},
            {"project": "demo", "task": "*", "who": "owner", "why": "release freeze", "until": 9e9, "pause_rooms": True, "text": "project held by owner"}]
    out = projects.projects_answer(tasks, None, None, (), 2.0, holds=held)
    demo = out["projects"][0]
    by_id = {t["id"]: t for t in demo["tasks"]}
    assert by_id["demo-1"]["held"] == {"who": "claude", "why": "by hand", "since": 1.0, "until": 9e9, "text": "taken by claude"}
    assert by_id["demo-2"]["held"] is None
    assert demo["held"]["who"] == "owner" and demo["held"]["pause_rooms"] is True and demo["held"]["why"] == "release freeze" and "indefinite" not in demo["held"]
    open_ones = [dict(held[0], indefinite=True), dict(held[1], indefinite=True)]
    again = projects.projects_answer(tasks, None, None, (), 2.0, holds=open_ones)["projects"][0]
    assert again["held"]["indefinite"] is True and {t["id"]: t for t in again["tasks"]}["demo-1"]["held"]["indefinite"] is True, "the page is told which pause has no end"


# ------------------------------------------------------------------ pause "until I resume": the same hold with no end, never the automation level

NOW = 1_760_000_000.0


def test_an_indefinite_pause_has_no_end_of_its_own_and_only_a_give_back_ends_it(tmp_path):
    import rigcore.common.holds as holds
    folder = str(tmp_path)
    entry, refusal = holds.hold(folder, "demo", holds.PROJECT, "owner", "release freeze", hours=3, now=NOW, indefinite=True, extra={"pause_rooms": False})
    assert refusal == "" and entry["indefinite"] is True and entry["until"] - NOW == holds.OPEN_S and entry["pause_rooms"] is False, "`hours` is ignored: there is no end"
    timed, _ = holds.hold(folder, "demo", "demo-1", "owner", "by hand", hours=1000, now=NOW)
    assert timed["until"] - NOW == holds.MAX_HOURS * 3600 and "indefinite" not in timed, "a timed hold keeps its shape and its cap"
    later = NOW + 100 * 86400
    assert holds.active(folder, "demo", "demo-2", now=later) == entry and holds.active(folder, "demo", "demo-1", now=later) == entry, "a hundred days on the pause stands"
    assert holds.clean(folder, now=later) == 1 and sorted(holds.read_holds(folder, now=later)) == ["demo/*"], "the sweep drops the lapsed timed hold and leaves the pause"
    assert holds.is_indefinite(entry) and not holds.is_indefinite(timed) and holds.until_text(entry) == "" and holds.until_text(timed)
    open_words = holds.sentence(entry, now=NOW)
    assert any(words in open_words for words in ("until the owner resumes it", "доки власник не відновить")) and "UTC" not in open_words and open_words.endswith("release freeze")
    assert "owner" in holds.sentence(dict(entry, task="demo-1", why=""), now=NOW) and "UTC" not in holds.sentence(dict(entry, task="demo-1"), now=NOW)
    assert holds.give_back(folder, "demo", holds.PROJECT, now=later) is True and holds.active(folder, "demo", "demo-2", now=later) is None, "Resume ends it"
    again, _ = holds.hold(folder, "demo", holds.PROJECT, "owner", "", hours=2, now=NOW)
    assert again["until"] - NOW == 2 * 3600 and "indefinite" not in again, "the same holder may turn it back into a timed one"


def test_the_dispatcher_skips_a_paused_project_and_says_why_in_its_own_code(tmp_path):
    import importlib
    import test_scout as S
    S._repo(tmp_path, {"small-1": S.SMALL})
    ad = S._ad(tmp_path)
    ad.GOAL_DIR = str(tmp_path / "goals")
    os.makedirs(ad.GOAL_DIR)
    ad.run_read = lambda what: {} if what == "parks" else []
    holds = importlib.import_module("rigcore.common.holds")
    holds.hold(ad.GOAL_DIR, S.PROJECT, holds.PROJECT, "owner", "release freeze", indefinite=True)
    usable, why, category = ad.project_usable(S.PROJECT, {}, {}, {}, {})
    assert (usable, category, why) == (False, "held", "project held by owner until released - release freeze")
    assert ad.hold_code(why) == "project_paused" and ad.hold_code("project held by owner until 18:30 UTC - x") == "project_held"
    import rigcore.panel.holds as panel_holds
    line = panel_holds.line("project_paused", why)
    assert "owner" in line and "{" not in line and panel_holds.UNBLOCK["project_paused"] and "project_paused" in panel_holds.HOLD
    assert "owner" in ad.task_owner_hold(S.PROJECT, "small-1", {}), "a task of it is held by the same rule, with the pause's words"
    holds.give_back(ad.GOAL_DIR, S.PROJECT, holds.PROJECT)
    assert ad.task_owner_hold(S.PROJECT, "small-1", {}) == "" and not ad.project_usable(S.PROJECT, {}, {}, {}, {})[1].startswith("project held by")


# ------------------------------------------------------------------ the words: both languages, through the catalogue and the pages' dictionaries

def _catalogue(language):
    with open(os.path.join(RIGCORE, "i18n", language + ".json"), encoding="utf-8") as handle:
        return json.load(handle)


def test_every_code_the_server_can_answer_has_a_sentence_in_both_languages_and_a_word_on_the_page():
    en, uk = _catalogue("en"), _catalogue("uk")
    codes = {"newproject": ("bad_action", "invalid", "reserved", "exists", "no_root", "stale", "failed", "created"),
             "taskedit": ("bad_ref", "no_task", "duplicate", "bad_target", "bad_title", "bad_goal", "no_acceptance", "bad_severity", "self_depends",
                          "unknown_depends", "cycle", "need_reason", "no_front", "target_exists", "unchanged", "commit", "not_ready", "held", "stale")}
    js = open(os.path.join(PANEL, "taskctl.js"), encoding="utf-8").read()
    for area, names in codes.items():
        for code in names:
            key = "panel.%s.%s" % (area, code)
            assert key in en and key in uk and en[key] != uk[key], key
            if code != "created":
                assert js.count("tc_c_%s:" % code) == 2, "the page words %s in uk and en" % code
    source_codes = set(re.findall(r'_say\("(\w+)"', open(os.path.join(RIGCORE, "panel", "taskedit.py"), encoding="utf-8").read()))
    assert source_codes <= set(codes["taskedit"]), source_codes - set(codes["taskedit"])


def test_every_label_the_controls_use_is_in_both_languages():
    js = open(os.path.join(PANEL, "taskctl.js"), encoding="utf-8").read()
    uk, en = js[js.index("  uk: {"):js.index("  en: {")], js[js.index("  en: {"):js.index("const TaskCtl")]
    used = set(re.findall(r'\bt\("(tc_\w+)"', js)) | set(re.findall(r'"(tc_[a-z]+_)" \+', js))
    keys_uk, keys_en = set(re.findall(r"\b(tc_\w+):", uk)), set(re.findall(r"\b(tc_\w+):", en))
    assert keys_uk == keys_en, (keys_uk ^ keys_en)
    assert {k for k in used if not k.endswith("_")} <= keys_uk, {k for k in used if not k.endswith("_")} - keys_uk
    for prefix in ("tc_g_", "tc_o_", "tc_s_", "tc_sev_", "tc_np_nd_"):
        assert len([k for k in keys_uk if k.startswith(prefix)]) >= 2, prefix
    for gate in ("paused", "task", "hold", "ticked", "check", "room", "preflight"):
        assert "tc_g_" + gate in keys_uk, gate


def test_the_pages_draw_the_controls_and_the_script_is_shipped():
    projects_page = open(os.path.join(PANEL, "pages", "projects.html"), encoding="utf-8").read()
    task_page = open(os.path.join(PANEL, "pages", "task.html"), encoding="utf-8").read()
    for page in (projects_page, task_page):
        assert '<script src="/static/taskctl.js"></script>' in page and "TaskCtl.wire(document.body" in page
    assert "TaskCtl.taskButtons(p.project, k.id, k.held" in projects_page and "TaskCtl.projectButtons(p.project, p.held)" in projects_page
    assert "TaskCtl.newProject" in projects_page and "TaskCtl.taskButtons(P.project, P.task, P.held" in task_page
    ship = open(os.path.join(HERE, "..", "rig", "rig-ship"), encoding="utf-8").read()
    assert '"cards.js", "taskctl.js"' in ship, "taskctl.js goes to the panel's static directory with the other scripts"
