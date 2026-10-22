"""Tier 2: the readiness check at the doors of the queue (2026-10-23), through the real review-server and scratch git projects.

`rigcore.common.taskready` is the one check; here it is shown at its doors: the move to the queue (`POST /api/dash/task-edit`) refuses a task a room could not
carry out alone and names each reason in the panel's language, the owner's explicit `anyway` is the only way past and the commit says so, the edit form and the
Proposals list carry the findings in both languages, and the add-task door (`POST /api/dash/add-task`, the one the rig-ops MCP's `task_propose` uses)
refuses on a `strict` request and only notes otherwise.
"""
import test_panel_controls_api as controls
from conftest import get_json

WEAK, GOOD = "demo-5-weak", "demo-3-idea"
WEAK_TEXT = ("---\nid: %s\nproject: demo\nseverity: minor\nevidence:\n  - \"docs/gone.md:3 is where it breaks\"\n  - \"free-llm/.scratch/shot.png shows it\"\n"
             "acceptance: \"it works\"\nestimate_h: 24\n---\n\n# A weak one\n\nMake it work.\n") % WEAK


def _world(rs, tmp_path):
    root = controls._world(rs, tmp_path)
    path = root / "docs" / "TASKS" / "proposed" / (WEAK + ".md")
    path.write_text(WEAK_TEXT, encoding="utf-8")
    controls._git(root, "add", "-A")
    controls._git(root, "commit", "-q", "-m", "a weak proposal")
    return root


def _codes(findings):
    return [item["code"] for item in findings]


def test_the_proposals_list_and_the_edit_form_carry_each_finding_in_both_languages(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    rows = {row["id"]: row for entry in get_json(base_url, "/api/dash/proposed")[1]["projects"] for row in entry["tasks"]}
    assert rows[GOOD]["ready"] == [], "a task that names its check and leans on nothing is ready"
    found = rows[WEAK]["ready"]
    assert _codes(found) == ["evidence_missing", "no_check", "scratch", "needs_split"], found
    assert [item["note"] for item in found] == [False, False, False, True], "the size is a note, the others refuse"
    assert "docs/gone.md" in found[0]["text"]["en"] and "docs/gone.md" in found[0]["text"]["uk"] and found[0]["text"]["en"] != found[0]["text"]["uk"]
    form = get_json(base_url, "/api/dash/task-edit?project=demo&task=" + WEAK)[1]
    assert _codes(form["ready"]) == _codes(found)


def test_a_move_to_the_queue_is_refused_with_every_reason_and_writes_nothing(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    root = _world(rs, tmp_path)
    before = controls._commits(root)
    status, body = controls._post(base_url, "/api/dash/task-edit", {"project": "demo", "task": WEAK, "to": "queue"}, token)
    assert (status, body["ok"], body["code"]) == (422, False, "not_ready"), body
    assert "docs/gone.md" in body["error"] and "shot.png" in body["error"] and "Задача не готова до черги" in body["error"], "each reason, in the language in effect"
    assert _codes(body["findings"]) == ["evidence_missing", "no_check", "scratch", "needs_split"] and "24" not in body["error"], "a note is told, never a reason to refuse"
    assert controls._commits(root) == before and (root / "docs" / "TASKS" / "proposed" / (WEAK + ".md")).is_file() and not (root / "docs" / "TASKS" / (WEAK + ".md")).exists()
    status, body = controls._post(base_url, "/api/dash/task-edit", {"project": "demo", "task": GOOD, "to": "queue"}, token)
    assert status == 200 and body["moved"], "a ready task goes through as it did"


def test_the_owner_can_queue_it_anyway_and_the_commit_says_what_was_open(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    root = _world(rs, tmp_path)
    status, body = controls._post(base_url, "/api/dash/task-edit", {"project": "demo", "task": WEAK, "to": "queue", "anyway": True}, token)
    assert status == 200 and body["state"] == "queue", body
    subject = controls._git(root, "log", "-1", "--format=%s").strip()
    assert subject == "task: %s moved proposed -> queue by the owner (queued anyway: evidence_missing, no_check, scratch)" % WEAK, subject


def test_the_check_reads_the_task_as_it_would_be_written_with_the_request_applied(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    fix = {"project": "demo", "task": WEAK, "to": "queue", "acceptance": "it works: tests/test_weak.py::test_weak passes", "goal": "Make it work.\n\nSee docs/gone.md.\n"}
    status, body = controls._post(base_url, "/api/dash/task-edit", fix, token)
    assert (status, body["code"]) == (422, "not_ready") and _codes(body["findings"]) == ["evidence_missing", "scratch", "needs_split"], "the check reads the file as it would be written"


def test_the_add_task_door_refuses_a_weak_task_when_strict_and_only_notes_it_otherwise(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    root = _world(rs, tmp_path)
    before = controls._commits(root)
    weak = {"project": "demo", "title": "A weak new one", "goal": "Make it work.", "acceptance": "it works", "severity": "minor",
            "fields": {"evidence": ["docs/gone.md:3 is where it breaks"], "estimate_h": "24"}}
    status, body = controls._post(base_url, "/api/dash/add-task", dict(weak, strict=True), token)
    assert (status, body["ok"]) == (422, False) and _codes(body["findings"]) == ["evidence_missing", "no_check", "needs_split"] and controls._commits(root) == before, body
    status, body = controls._post(base_url, "/api/dash/add-task", dict(weak, strict=True, dry_run=True, acceptance="it works: tests/test_w.py::test_w passes"), token)
    assert (status, body["ok"]) == (422, False), "a dry run answers what a real one would"
    status, body = controls._post(base_url, "/api/dash/add-task", dict(weak, fields={"evidence": ["docs/TASKS/proposed/%s.md" % WEAK], "estimate_h": "2"},
                                                                       strict=True, acceptance="it works: tests/test_w.py::test_w passes"), token)
    assert status == 200 and body["ok"] and body["path"].startswith("docs/TASKS/proposed/") and body["findings"] == [], body
    text = (root / body["path"]).read_text(encoding="utf-8")
    assert "estimate_h: 2" in text and "evidence:" in text and "docs/TASKS/proposed/%s.md" % WEAK in text and controls._commits(root) == before + 1
    status, body = controls._post(base_url, "/api/dash/add-task", weak, token)
    assert status == 200 and body["ok"] and _codes(body["findings"]) == ["evidence_missing", "no_check", "needs_split"], "the owner's own form files a draft and is told"


def test_a_writer_that_follows_its_projects_naming_says_the_id_and_never_over_an_existing_one(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    root = _world(rs, tmp_path)
    good = {"project": "demo", "id": "rig-demo-2026-10-23-a-named-one", "title": "A named one", "goal": "Do it.", "acceptance": "tests/test_n.py::test_n passes", "severity": "minor",
            "strict": True, "fields": {"evidence": ["docs/TASKS/proposed/%s.md" % WEAK]}}
    status, body = controls._post(base_url, "/api/dash/add-task", good, token)
    assert (status, body["ok"], body["id"]) == (200, True, "rig-demo-2026-10-23-a-named-one") and (root / body["path"]).is_file(), body
    status, body = controls._post(base_url, "/api/dash/add-task", good, token)
    assert (status, body["code"]) == (409, "id_taken"), "the same id is never written twice"
    status, body = controls._post(base_url, "/api/dash/add-task", dict(good, id="not an id!"), token)
    assert (status, body["code"]) == (400, "bad_id")
    status, body = controls._post(base_url, "/api/dash/add-task", dict(good, id=WEAK), token)
    assert (status, body["code"]) == (409, "id_taken"), "an id that is in another place counts too"
