"""The Proposals page, owner report 2026-11-02: buttons that came back, 378 drafts with no age to sort the stale out by, "not ready" for reasons that were false.

Measured on the live rig: 205 of the 381 drafts were in the rig's own tree, which rig-ship holds on no branch - a queue or reject there could never commit;
those 205 also carried 160 of the 196 `no_check` marks and all 114 `outside_project` ones (a room never takes a rig task). A list produced while a move
landed could be stored after the move dropped it (1.7-2.6 s to produce, 1.2-3.8 s to move), so the page's reload showed the moved card again. 7 of 10 hand-read
`no_check` marks were wrong (the acceptance named `npm run typecheck`, `git grep`, `node tools/x.mjs`), and 24 `evidence_missing` marks were another
project's files (`libs/php-foundation/...`, `[project kontrl] app/...`). Tier 1: scratch trees and real git, no host.
"""
import os
import re
import subprocess

import conftest
import rigcore.common.taskfile as taskfile
import rigcore.common.taskready as ready
from rigcore.panel import proposed as pp
from rigcore.panel import taskedit

PANEL = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "review-panel")
NOW = 1793600000.0                                       # 2026-11-02


def _git(root, *args, env=None):
    done = subprocess.run(["git", "-c", "safe.directory=" + str(root), "-C", str(root)] + list(args), capture_output=True, text=True, timeout=30,
                          env=dict(os.environ, **(env or {})))
    assert done.returncode == 0, done.stderr
    return done.stdout


def _repo(root, files, when=None):
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    _git(root, "init", "-q", "-b", "main")
    stamp = {"GIT_AUTHOR_DATE": "@%d +0000" % when, "GIT_COMMITTER_DATE": "@%d +0000" % when} if when else None
    _git(root, "-c", "user.name=t", "-c", "user.email=t@example.com", "add", "-A")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "init", env=stamp)
    return root


def _draft(task, more=""):
    return "---\nid: %s\nseverity: minor\nacceptance: \"tests/test_x.py::test_it passes\"\n%s---\n\n# %s\n\nWords.\n" % (task, more, task)


# ------------------------------------------------------------------ a move is not undone by a list read before it


def test_an_answer_produced_while_its_key_was_dropped_is_handed_out_but_never_stored(tmp_path):
    rs = conftest.load_review_server(tmp_path)

    def read_during_a_move():
        rs._CACHE.pop("dash_proposed", None)             # the move lands (taskedit.apply drops the key) while this list is being read
        return "the list as it was before the move"

    assert rs.cached("dash_proposed", 20, read_during_a_move) == "the list as it was before the move"
    assert "dash_proposed" not in rs._CACHE, "the next read produces the list again instead of serving the one from before the move"
    assert rs.cached("dash_proposed", 20, lambda: "after") == "after" and rs.cached("dash_proposed", 20, lambda: "never asked") == "after", "with no drop it is kept"


# ------------------------------------------------------------------ the rig's own tree: no move, no room readiness, one sentence why


def test_a_checkout_on_no_branch_is_held_and_its_drafts_carry_no_move_and_no_readiness(tmp_path):
    root = _repo(tmp_path / "rig", {"docs/TASKS/proposed/rig-a.md": _draft("rig-a", "evidence:\n  - \"/etc/rig.conf holds it\"\n")})
    assert taskedit.tree_held(str(root)) is False, "a checkout on its branch is not held"
    _git(root, "checkout", "-q", "--detach")
    assert taskedit.tree_held(str(root)) is True
    assert taskedit.tree_held(str(tmp_path / "plain")) is False, "a folder that is no git checkout is not what rig-ship holds"
    [row] = pp.read_project(str(root), "rig", NOW)
    assert (row["held"], row["ready"]) == (True, []), "no room takes a rig task: the readiness of a room is not its mark"
    answer = pp.read_all(str(tmp_path), ["rig"], NOW, stale=30)
    assert answer["projects"][0]["held"] is True and answer["stale_days"] == 30


def test_the_move_door_says_held_before_it_asks_anything_else(tmp_path, monkeypatch):
    root = _repo(tmp_path / "rig", {"docs/TASKS/proposed/rig-a.md": "---\nid: rig-a\nseverity: minor\n---\n\n# No acceptance\n"})
    _git(root, "checkout", "-q", "--detach")
    monkeypatch.setattr(taskedit._legacy_panel, "_BOUND", {"PROJECTS_ROOT": str(tmp_path), "known_projects": lambda: ["rig"]})
    head = _git(root, "rev-parse", "HEAD")
    for move in ({"to": "queue"}, {"to": "queue", "anyway": True}, {"to": "rejected", "note": "obsolete"}, {"title": "Renamed"}):
        body, status = taskedit.apply(dict({"project": "rig", "task": "rig-a"}, **move))
        assert (status, body["code"], body["values"]) == (409, "held", {"project": "rig"}), body
    assert _git(root, "rev-parse", "HEAD") == head and (root / "docs" / "TASKS" / "proposed" / "rig-a.md").is_file(), "nothing written, nothing committed"


# ------------------------------------------------------------------ the age of a draft that names no date, and the stale mark


def test_a_draft_with_no_proposed_on_is_as_old_as_the_commit_that_added_it(tmp_path):
    added = int(NOW - 40 * 86400)
    root = _repo(tmp_path / "demo", {"docs/TASKS/proposed/demo-old.md": _draft("demo-old"),
                                     "docs/TASKS/proposed/demo-dated.md": _draft("demo-dated", "proposed_on: 2026-10-30\n")}, when=added)
    os.utime(str(root / "docs" / "TASKS" / "proposed" / "demo-old.md"), (NOW - 3600, NOW - 3600))      # a checkout or a sync touched the file today
    rows = {row["id"]: row for row in pp.read_project(str(root), "demo", NOW)}
    assert (rows["demo-old"]["age_from"], rows["demo-old"]["age_days"]) == ("git", 40.0), rows["demo-old"]
    assert rows["demo-dated"]["age_from"] == "proposed_on", "the file's own date comes first"
    (root / "docs" / "TASKS" / "proposed" / "demo-new.md").write_text(_draft("demo-new"), encoding="utf-8")
    os.utime(str(root / "docs" / "TASKS" / "proposed" / "demo-new.md"), (NOW - 86400, NOW - 86400))
    assert {row["id"]: row["age_from"] for row in pp.read_project(str(root), "demo", NOW)}["demo-new"] == "file", "not committed yet: the file's time"


def test_the_stale_limit_is_a_registered_setting_and_the_page_marks_and_filters_by_it():
    import rigcore.common.settings as settings
    assert settings.BY_KEY[pp.STALE_SETTING].default == 30
    page = open(os.path.join(PANEL, "pages", "proposed.html"), encoding="utf-8").read()
    assert "row.age_days >= PP.data.stale_days" in page and 'q.set("stale", "1")' in page and "button[data-stale]" in page


# ------------------------------------------------------------------ the readiness check: two marks that said what was not so


def _codes(root, evidence=(), acceptance="", body="# T\n\nDo it.\n", project="demo"):
    text = taskfile.render_task([("id", "demo-1-t"), ("project", project), ("severity", "minor"), ("evidence", list(evidence)), ("acceptance", acceptance)], body)
    return [(item["code"], item["detail"].get("path", "")) for item in ready.check_ready(str(root), taskfile.parse(text)[0], taskfile.split(text)[1], split_above_h=6)]


def test_an_exact_command_in_the_acceptance_is_a_check(tmp_path):
    for acceptance in ("types split, no public name changed; `npm run typecheck` green",
                       "the gate uses the enum; `git grep -n super-admin app routes` finds only comments",
                       "Check: `node tools/check-consumers.mjs` shows no SECOND COPY line",
                       "the history is clean: run: git log -20 --oneline and confirm it lists substantive commits",
                       "`grep -c '[A-Z]' src/Localization.php` prints 0", "`npx tsc --noEmit` exits 0", "pnpm run lint:css passes"):
        assert _codes(tmp_path, acceptance=acceptance) == [], acceptance
    assert _codes(tmp_path, acceptance="the build is faster", body="# T\n\nMeasured with `grep -c x log`.\n") == [("no_check", "")], \
        "a command the body quotes from its measurement is not the task's check"
    assert _codes(tmp_path, acceptance="grep the logs and see it is gone") == [("no_check", "")], "a word in prose is not a command"


def test_another_projects_file_is_another_repository_not_a_missing_one(tmp_path):
    projects = tmp_path / "projects"
    for name in ("kontrl", "libs/php-foundation", "components/vbb"):
        (projects / name / ".git").mkdir(parents=True)
    (projects / "kontrl" / "app").mkdir()
    kontrl, vbb = projects / "kontrl", projects / "components" / "vbb"
    assert _codes(kontrl, ["libs/php-foundation/src/A.php:61 lists every file"], "tests/test_x.py::test_it", project="kontrl") == \
        [("other_repo", "libs/php-foundation/src/A.php")], "a project two folders deep under the projects root"
    assert _codes(vbb, ["libs/php-foundation/src/A.php:61"], "tests/test_x.py::test_it", project="components/vbb") == [("other_repo", "libs/php-foundation/src/A.php")]
    assert _codes(vbb, ["the host overwrites it ([project kontrl] resources/js/Edit.vue:176)"], "tests/test_x.py::test_it", project="components/vbb") == \
        [("other_repo", "resources/js/Edit.vue")], "a path its writer labels as another project's"
    assert _codes(kontrl, ["app/Http/A.php:3 is gone"], "tests/test_x.py::test_it", project="kontrl") == [("evidence_missing", "app/Http/A.php")], \
        "a path at a folder of this tree is this tree's"


# ------------------------------------------------------------------ the page


def test_the_page_draws_no_move_on_a_held_row_and_says_why_in_both_languages():
    page = open(os.path.join(PANEL, "pages", "proposed.html"), encoding="utf-8").read()
    js = open(os.path.join(PANEL, "taskctl.js"), encoding="utf-8").read()
    assert "TaskCtl.proposalButtons(row.project, row.id, href, row.held, notReady(row))" in page
    assert "(notReady ? \"\" : button(\"queue\"" in js, "a draft the readiness check refuses has no queue button (the owner, 2026-11-02)"
    assert "!row.held && !notReady(row)" in page, "nor a bulk pick"
    assert "tc_q_anyway" not in js and "anyway: true" not in js, "the panel has no queue-anyway"
    assert "movableRows()" in page and page.count("pp_held:") == 2 and page.count("pp_staleChip:") == 2
    assert js.count("tc_c_held:") == 2
