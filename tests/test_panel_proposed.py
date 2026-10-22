"""`rigcore.panel.proposed`: the rows of the Proposals page, read from `<project>/docs/TASKS/proposed/` through the task-file reader.

Tier 1, no server: a scratch tree with proposed files of the shapes the rig really has (a measurement with an `evidence:` list and a `P3`, an owner's draft with
no acceptance, an improvement task that names its parent in the title) and what the reader makes of each.
"""
import calendar
import os
import time

import conftest  # noqa: F401  (puts rigcore on sys.path the way every other test does)
from rigcore.panel import proposed as pp

NOW = calendar.timegm(time.strptime("2026-10-22 12:00:00", "%Y-%m-%d %H:%M:%S"))


def _put(root, name, text, folder="proposed"):
    path = os.path.join(str(root), "docs", "TASKS", folder, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


def _task(front, title="A task", body="The first paragraph, in words.\n\n- [ ] one\n"):
    return "---\n%s---\n\n# %s\n\n%s" % (front, title, body)


def test_a_row_carries_what_the_owner_decides_by(tmp_path):
    _put(tmp_path, "demo-1-first.md", _task(
        "id: demo-1-first\nproject: demo\nsource: measurement\nseverity: low\npriority: P3\ndepends_on: [demo-0-base]\n"
        "acceptance: \"it works\"\ngenerated_by: the agent that audited\nproposed_on: 2026-10-20\n",
        title="Fix the first thing", body="It breaks **often**, see `a/b.py`.\nSecond line of the same paragraph.\n\nA second paragraph.\n"))
    rows = pp.read_project(str(tmp_path), "demo", NOW)
    assert len(rows) == 1
    row = rows[0]
    assert (row["project"], row["id"], row["title"]) == ("demo", "demo-1-first", "Fix the first thing")
    assert (row["severity"], row["severity_given"], row["priority"]) == ("minor", "low", "P3"), "an alias reads as its canonical severity, the file's own words are kept"
    assert (row["source"], row["proposed_on"], row["depends_on"]) == ("measurement", "2026-10-20", ["demo-0-base"])
    assert row["summary"] == "It breaks often, see a/b.py. Second line of the same paragraph.", row["summary"]
    assert (row["age_days"], row["age_from"], row["missing"]) == (2.0, "proposed_on", [])


def test_a_draft_says_what_the_queue_would_refuse_it_for(tmp_path):
    _put(tmp_path, "demo-2-draft.md", _task("id: demo-2-draft\nseverity: bogus\ngenerated_by: owner\n"))
    _put(tmp_path, "demo-3-no-front.md", "# No front matter\n\nJust words.\n")
    rows = {row["id"]: row for row in pp.read_project(str(tmp_path), "demo", NOW)}
    assert rows["demo-2-draft"]["missing"] == ["acceptance", "severity"] and rows["demo-2-draft"]["severity"] == ""
    assert rows["demo-2-draft"]["source"] == "owner", "`generated_by:` stands in for a missing `source:`"
    assert rows["demo-3-no-front"]["title"] == "No front matter" and rows["demo-3-no-front"]["missing"] == ["acceptance", "severity"]
    assert rows["demo-3-no-front"]["depends_on"] == [] and rows["demo-3-no-front"]["summary"] == "Just words."


def test_the_age_comes_from_proposed_on_and_else_from_the_file(tmp_path):
    path = _put(tmp_path, "demo-4-dated.md", _task("id: demo-4-dated\nseverity: major\nacceptance: ok\n"))
    os.utime(path, (NOW - 3 * 86400, NOW - 3 * 86400))
    _put(tmp_path, "demo-5-garbled.md", _task("id: demo-5-garbled\nseverity: major\nacceptance: ok\nproposed_on: someday\n"))
    rows = {row["id"]: row for row in pp.read_project(str(tmp_path), "demo", NOW)}
    assert (rows["demo-4-dated"]["age_days"], rows["demo-4-dated"]["age_from"], rows["demo-4-dated"]["proposed_on"]) == (3.0, "file", "")
    assert rows["demo-5-garbled"]["proposed_on"] == "" and rows["demo-5-garbled"]["age_from"] == "file", "a date that is not a date is not shown"


def test_an_improvement_task_names_the_task_it_follows(tmp_path):
    _put(tmp_path, "demo-6-a.md", _task("id: demo-6-a\nseverity: minor\nacceptance: ok\nparent: demo-1-first\n", title="Whatever"))
    _put(tmp_path, "demo-7-b.md", _task("id: demo-7-b\nseverity: minor\nacceptance: ok\n", title="Improvements after `demo-2-draft`"))
    _put(tmp_path, "demo-8-c.md", _task("id: demo-8-c\nseverity: minor\nacceptance: ok\n", title="Покращення після demo-3-no-front: the cards"))
    _put(tmp_path, "demo-9-d.md", _task("id: demo-9-d\nseverity: minor\nacceptance: ok\n", title="Nothing to follow"))
    rows = {row["id"]: row["parent"] for row in pp.read_project(str(tmp_path), "demo", NOW)}
    assert rows == {"demo-6-a": "demo-1-first", "demo-7-b": "demo-2-draft", "demo-8-c": "demo-3-no-front", "demo-9-d": ""}


def test_the_page_order_is_most_urgent_first_and_oldest_first_within_a_severity(tmp_path):
    for name, severity, day in (("demo-a", "minor", "2026-10-01"), ("demo-b", "critical", "2026-10-21"), ("demo-c", "minor", "2026-09-01"),
                                ("demo-d", "high", "2026-10-10"), ("demo-e", "", "2026-01-01")):
        _put(tmp_path, name + ".md", _task("id: %s\nacceptance: ok\n%sproposed_on: %s\n" % (name, "severity: %s\n" % severity if severity else "", day)))
    assert [row["id"] for row in pp.read_project(str(tmp_path), "demo", NOW)] == ["demo-b", "demo-d", "demo-c", "demo-a", "demo-e"]


def test_only_task_files_are_read_and_a_missing_folder_is_no_proposals(tmp_path):
    _put(tmp_path, "README.md", "# the folder's own page\n")
    _put(tmp_path, ".hidden.md", _task("id: x\n"))
    _put(tmp_path, "notes.txt", "not a task")
    _put(tmp_path, "queued-one.md", _task("id: queued-one\nseverity: minor\nacceptance: ok\n"), folder="")
    _put(tmp_path, "done-one.md", _task("id: done-one\n"), folder="done")
    assert pp.read_project(str(tmp_path), "demo", NOW) == []
    assert pp.read_project(str(tmp_path / "nowhere"), "demo", NOW) == []


def test_read_all_groups_by_project_skips_the_empty_ones_and_puts_the_fullest_first(tmp_path):
    for project, ids in (("alpha", ["a-1"]), ("beta", ["b-1", "b-2", "b-3"]), ("libs/gamma", ["g-1", "g-2"]), ("empty", [])):
        root = tmp_path / project
        os.makedirs(str(root / "docs" / "TASKS" / "proposed"), exist_ok=True)
        for name in ids:
            _put(root, name + ".md", _task("id: %s\nseverity: minor\nacceptance: ok\n" % name))
    answer = pp.read_all(str(tmp_path), ["alpha", "beta", "libs/gamma", "empty", "libs", "missing"], NOW)
    assert [(entry["project"], entry["count"]) for entry in answer["projects"]] == [("beta", 3), ("libs/gamma", 2), ("alpha", 1)]
    assert answer["total"] == 6 and answer["severities"] == ["critical", "major", "moderate", "minor"]
    assert [row["id"] for row in answer["projects"][1]["tasks"]] == ["g-1", "g-2"] and answer["projects"][1]["tasks"][0]["project"] == "libs/gamma"


def test_a_summary_is_cut_at_a_word_and_holds_no_secret(tmp_path):
    long_words = " ".join(["word%d" % n for n in range(120)])
    _put(tmp_path, "demo-long.md", _task("id: demo-long\nseverity: minor\nacceptance: ok\n", body=long_words + "\n"))
    _put(tmp_path, "demo-key.md", _task("id: demo-key\nseverity: minor\nacceptance: ok\n", body="Use key sk-abcdefghijklmnopqrstuvwxyz0123456789 to log in.\n"))
    rows = {row["id"]: row for row in pp.read_project(str(tmp_path), "demo", NOW)}
    assert len(rows["demo-long"]["summary"]) <= pp.SUMMARY_LIMIT + 1 and rows["demo-long"]["summary"].endswith("…") and "word0 word1" in rows["demo-long"]["summary"]
    assert "sk-abcdefghijklmnopqrstuvwxyz" not in rows["demo-key"]["summary"]


def test_reading_writes_nothing(tmp_path):
    path = _put(tmp_path, "demo-ro.md", _task("id: demo-ro\nseverity: minor\nacceptance: ok\n"))
    before = (os.path.getmtime(path), sorted(os.listdir(str(tmp_path / "docs" / "TASKS" / "proposed"))))
    pp.read_all(str(tmp_path.parent), [tmp_path.name], NOW)
    assert (os.path.getmtime(path), sorted(os.listdir(str(tmp_path / "docs" / "TASKS" / "proposed")))) == before
    assert sorted(os.listdir(str(tmp_path))) == ["docs"]
