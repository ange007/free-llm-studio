"""A closed task file said nothing about how it closed - no merge sha, no test result, no review
verdict, no room. `/api/dash/tasks` gave only a bare `done` count, and the file itself carried
whatever the room happened to append, in no common shape (pie-js-18: "## Closed" checklist;
pie-js-19: "## Verification log"; agents: "## Outcome", no date).

Task: docs/TASKS/rig-panel-2026-09-28-a-closed-task-says-nothing-about-what-was-done.md

This proves, against the real deployed code (imported, never re-implemented):
  * `render_outcome_section()`/`append_outcome_section()` (review-server) build the
    `## Outcome (rig, <date>)` section and are idempotent - a second append is a no-op.
  * `move_task_file_committed()` writes that section into the very same commit that moves the file,
    when a caller passes `outcome=`.
  * `close_task_by_hand()` and `close_task_on_verdict()` (the two real callers) each build a real one -
    the owner's note, and the merge's own facts (sha, target branch, diff, test summary from
    `mergewhy`), respectively.
  * `_parse_done_task()`/`dash_tasks()`'s `done_recent` read that section back (or fall back to a
    room's own closing heading when no rig section exists), in the shape `/api/dash/tasks` now
    returns.
  * `bridge.py`'s own duplicate of the same rendering (`render_outcome_section`,
    `_task_close_move_commands`) - the path that actually lands a Telegram-dispatched merge - builds
    the same shell fragment, idempotently, and only when it has text to add.

Run: `pytest tests/test_a_closed_task_says_what_was_done.py -q` (tier 1 - no network, no live host).
"""
import subprocess

import conftest


def _git(root, *args, timeout=30):
    out = subprocess.run(("git", "-c", "safe.directory=" + str(root), "-C", str(root)) + args,
                         capture_output=True, text=True, timeout=timeout)
    assert out.returncode == 0, "git %s failed: %s" % (" ".join(args), out.stderr)
    return out.stdout


def _init_project(projects_root, project="demo-proj"):
    root = projects_root / project
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "master")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    (root / "README.md").write_text("hi\n", encoding="utf-8")
    _git(root, "add", "README.md")
    _git(root, "commit", "-q", "-m", "init")
    (root / "docs" / "TASKS").mkdir(parents=True, exist_ok=True)
    return root


def _write_and_commit_task(root, task_id, body="# %s\n"):
    path = root / "docs" / "TASKS" / (task_id + ".md")
    path.write_text(
        "---\nid: %s\nproject: demo-proj\nsource: owner\nseverity: minor\n"
        "acceptance: \"it works\"\ngenerated_by: test\nproposed_on: 2026-09-27\n---\n\n"
        % task_id + (body % task_id), encoding="utf-8")
    _git(root, "add", "docs/TASKS/%s.md" % task_id)
    _git(root, "commit", "-q", "-m", "task: %s" % task_id)
    return path


# ----------------------------------------------------------------------------------------------
# render_outcome_section() / append_outcome_section() (review-server) - pure text builders
# ----------------------------------------------------------------------------------------------

def test_render_outcome_section_includes_every_given_fact(review_server):
    rs = review_server
    text = rs.render_outcome_section({
        "how": "merged", "closed_at": "2026-09-28",
        "merged_sha": "abc1234567890", "target_branch": "master",
        "rooms": ["0b043ca4", "61d5eee1"], "diffstat": "3 files changed, 10(+) 2(-)",
        "test_summary": "OK (111 tests, 300 assertions)",
        "review_verdict": "ok", "reviewer": "claude-opus",
        "closing_note": "did the thing\nand another line",
    })
    assert text.startswith("\n## Outcome (rig, 2026-09-28)\n")
    assert "- how: merged" in text
    assert "- merged commit: `abc1234567890`"[:26] in text  # sha truncated to 12 chars
    assert "into `master`" in text
    assert "- rooms: `0b043ca4`, `61d5eee1`" in text
    assert "- diff: 3 files changed, 10(+) 2(-)" in text
    assert "- tests: OK (111 tests, 300 assertions)" in text
    assert "- review: ok (reviewer: claude-opus)" in text
    assert "did the thing\nand another line" in text


def test_render_outcome_section_omits_absent_optional_fields(review_server):
    rs = review_server
    text = rs.render_outcome_section({"how": "closed by hand"})
    assert "- how: closed by hand" in text
    for absent in ("merged commit", "- rooms:", "- diff:", "- tests:", "- review:"):
        assert absent not in text, "unexpected %r in a fields-free section:\n%s" % (absent, text)


def test_render_outcome_section_trims_closing_note_to_about_fifteen_lines(review_server):
    rs = review_server
    note = "\n".join("line %d" % i for i in range(40))
    text = rs.render_outcome_section({"how": "merged", "closing_note": note})
    kept = text.splitlines()
    assert "line 14" in kept[-1] or "line 14" in "\n".join(kept[-2:]), (
        "expected the note cut to 15 lines, got tail: %r" % kept[-3:])
    assert "line 20" not in text and "line 39" not in text


def test_append_outcome_section_adds_the_marker_once(review_server):
    rs = review_server
    once = rs.append_outcome_section("# a task\n\nbody text\n", {"how": "merged"})
    assert once.count(rs.OUTCOME_MARKER) == 1
    assert "body text" in once            # whatever the room wrote stays, verbatim


def test_append_outcome_section_is_idempotent(review_server):
    """rig-panel-2026-09-28-a-closed-task-says-nothing-about-what-was-done, acceptance: "Idempotent
    (don't add twice)"."""
    rs = review_server
    once = rs.append_outcome_section("# a task\n", {"how": "merged", "merged_sha": "aaa111"})
    twice = rs.append_outcome_section(once, {"how": "merged", "merged_sha": "different-sha-now"})
    assert twice == once, "a second append must change nothing, not even with different fields"
    assert twice.count(rs.OUTCOME_MARKER) == 1


# ----------------------------------------------------------------------------------------------
# move_task_file_committed(outcome=...) - the section rides in the very same commit
# ----------------------------------------------------------------------------------------------

def test_move_task_file_committed_writes_the_outcome_section_in_the_same_commit(review_server, tmp_path):
    rs = review_server
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    _write_and_commit_task(root, "demo-a")

    done_rel, why = rs.move_task_file_committed(
        "demo-proj", "demo-a", "file: demo-a merged, task moved to done/",
        name="agent", email="agent@local",
        outcome={"how": "merged", "merged_sha": "cafef00d", "target_branch": "master"})

    assert done_rel == "docs/TASKS/done/demo-a.md", why
    done_text = (root / "docs" / "TASKS" / "done" / "demo-a.md").read_text(encoding="utf-8")
    assert rs.OUTCOME_MARKER in done_text
    assert "- how: merged" in done_text
    assert "cafef00d" in done_text
    # one commit, not two: the move and the outcome text land together
    log = _git(root, "log", "--format=%s", "-3").strip().splitlines()
    assert log[0] == "file: demo-a merged, task moved to done/"
    assert _git(root, "status", "--porcelain").strip() == ""


def test_move_task_file_committed_with_no_outcome_changes_nothing_about_the_file(review_server, tmp_path):
    """`outcome=None` (the default) is the pre-existing behaviour, byte for byte."""
    rs = review_server
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    _write_and_commit_task(root, "demo-a")
    original = (root / "docs" / "TASKS" / "demo-a.md").read_text(encoding="utf-8")

    done_rel, why = rs.move_task_file_committed("demo-proj", "demo-a", "file: demo-a merged")
    assert done_rel, why
    done_text = (root / "docs" / "TASKS" / "done" / "demo-a.md").read_text(encoding="utf-8")
    assert done_text == original
    assert rs.OUTCOME_MARKER not in done_text


# ----------------------------------------------------------------------------------------------
# A leftover-salvage regression this feature could have caused: `_identical_untracked_file()`'s own
# byte-for-byte comparison is what acceptance 2/3 (rig-bridge-2026-09-28) rely on to salvage a leftover
# instead of refusing forever - and a task's own `done/` file now always carries a freshly-stamped
# Outcome section, which a genuine leftover (no such section, or a differently-stamped one) will never
# match exactly any more. Measured live: this exact shape broke `bridge.py`'s own equivalent test
# (`test_untracked_task_file_identical_to_the_incoming_blob_is_salvaged_and_the_merge_lands`) the
# moment `git_finish_branch()` started always passing `outcome=`; `close_task_on_verdict()` and
# `close_task_by_hand()` do the same here, unconditionally, so the same risk applies to this path too.
# ----------------------------------------------------------------------------------------------

def test_close_task_on_verdict_still_salvages_a_pre_feature_leftover_with_no_outcome_section(
        review_server, tmp_path):
    rs = review_server
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    _write_and_commit_task(root, "demo-a")
    source_body = (root / "docs" / "TASKS" / "demo-a.md").read_text(encoding="utf-8")
    # a leftover from an incomplete attempt under the *old* code - byte-for-byte the task's own
    # content, but with no `## Outcome` section at all (this feature did not exist yet).
    (root / "docs" / "TASKS" / "done").mkdir(parents=True, exist_ok=True)
    (root / "docs" / "TASKS" / "done" / "demo-a.md").write_text(source_body, encoding="utf-8")
    tags = {"source": "panel-dispatch", "project": "demo-proj", "task": "demo-a", "merged": "True",
            "mergedcommit": _git(root, "rev-parse", "HEAD").strip()}

    target = rs.close_task_on_verdict("cid1", tags)

    assert target, "the leftover must be salvaged, not read as a real conflict"
    done_text = (root / "docs" / "TASKS" / "done" / "demo-a.md").read_text(encoding="utf-8")
    assert rs.OUTCOME_MARKER in done_text
    salvage = list((root / ".merge-salvage").rglob("*.md"))
    assert salvage, "expected the pre-feature leftover to be salvaged, not silently overwritten"
    assert any(f.read_text(encoding="utf-8") == source_body for f in salvage)


def test_close_task_by_hand_writes_an_outcome_section_with_the_owners_note(review_server, tmp_path):
    rs = review_server
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    _write_and_commit_task(root, "demo-a")

    target, why = rs.close_task_by_hand("demo-proj", "demo-a", note="looked at it, it is done")

    assert target, why
    text = (root / "docs" / "TASKS" / "done" / "demo-a.md").read_text(encoding="utf-8")
    assert rs.OUTCOME_MARKER in text
    assert "- how: closed by hand" in text
    assert "looked at it, it is done" in text


def test_close_task_on_verdict_writes_an_outcome_section_with_merge_facts(review_server, tmp_path):
    rs = review_server
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    _write_and_commit_task(root, "pie-js-19")
    before_head = _git(root, "rev-parse", "HEAD").strip()
    tags = {"source": "panel-dispatch", "project": "demo-proj", "task": "pie-js-19",
            "merged": "True", "mergedcommit": _git(root, "rev-parse", "HEAD").strip(), "mergeok": "False",
            "mergewhy": "review завершилось без вердикту", "reviewverdict": "changes",
            "reviewmodel": "claude-opus", "outcomenote": "room's own closing note",
            "outcome": "done"}

    target = rs.close_task_on_verdict("0b043ca4", tags)

    assert target, "expected the file to move to done/"
    text = (root / "docs" / "TASKS" / "done" / "pie-js-19.md").read_text(encoding="utf-8")
    assert rs.OUTCOME_MARKER in text
    assert "- how: merged" in text
    # HEAD, at the point close_task_on_verdict() ran, *is* the merge commit it names.
    assert before_head[:10] in text
    assert "into `master`" in text
    assert "- tests: review завершилось без вердикту" in text
    assert "- review: changes (reviewer: claude-opus)" in text
    assert "room's own closing note" in text


def test_close_task_on_verdict_outcome_section_is_never_added_twice(review_server, tmp_path):
    """Calling close_task_on_verdict() again after the file is already gone is a documented no-op
    (`why == "no such open task file"`) - this only guards that *if* the file were re-processed with
    an outcome already in it, append_outcome_section()'s own idempotence (proven above) is what
    move_task_file_committed() actually relies on, not a second, separate check."""
    rs = review_server
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    _write_and_commit_task(root, "pie-js-19")
    tags = {"source": "panel-dispatch", "project": "demo-proj", "task": "pie-js-19", "merged": "True",
            "mergedcommit": _git(root, "rev-parse", "HEAD").strip()}

    first = rs.close_task_on_verdict("0b043ca4", tags)
    assert first
    second = rs.close_task_on_verdict("0b043ca4", tags)   # file already moved - documented no-op
    assert second == ""
    text = (root / "docs" / "TASKS" / "done" / "pie-js-19.md").read_text(encoding="utf-8")
    assert text.count(rs.OUTCOME_MARKER) == 1


# ----------------------------------------------------------------------------------------------
# _parse_done_task() / dash_tasks()'s "done_recent"
# ----------------------------------------------------------------------------------------------

def test_parse_done_task_reads_the_rigs_own_outcome_section(review_server, tmp_path):
    rs = review_server
    path = tmp_path / "pie-js-23.md"
    path.write_text(
        "# pie-js-23\n\nsome body text\n" +
        rs.render_outcome_section({"how": "merged", "merged_sha": "deadbeef01",
                                   "target_branch": "master", "rooms": ["abcd1234"]}),
        encoding="utf-8")
    facts = rs._parse_done_task(str(path))
    assert facts["how"] == "merged"
    assert facts["merged_sha"] == "deadbeef01"
    assert facts["rooms"] == ["abcd1234"]
    assert facts["summary"]


def test_parse_done_task_falls_back_to_the_rooms_own_closing_heading(review_server, tmp_path):
    """No `## Outcome (rig, ...)` at all - pie-js-18's own shape (rig-panel-2026-09-28 evidence)."""
    rs = review_server
    path = tmp_path / "pie-js-18.md"
    path.write_text(
        "# pie-js-18\n\n## Closed 2026-09-28\n\n- [x] shipped the thing\n- [x] tests green\n",
        encoding="utf-8")
    facts = rs._parse_done_task(str(path))
    assert facts["how"] == "?"
    assert facts["merged_sha"] == ""
    assert "shipped the thing" in facts["summary"]


def test_dash_tasks_done_recent_shape_and_newest_first(review_server, tmp_path, monkeypatch):
    rs = review_server
    monkeypatch.setattr(rs, "canvas", lambda path, timeout=60: {"items": []})
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    done_dir = root / "docs" / "TASKS" / "done"
    done_dir.mkdir(parents=True)
    import os
    import time as _time
    for i, task_id in enumerate(("older-task", "newer-task")):
        p = done_dir / (task_id + ".md")
        p.write_text("# %s\n" % task_id +
                     rs.render_outcome_section({"how": "merged", "merged_sha": "sha%d" % i}),
                     encoding="utf-8")
        # newer-task must sort first: give it a later mtime, deterministically (mtime resolution).
        stamp = _time.time() + i
        os.utime(str(p), (stamp, stamp))

    found = rs.dash_tasks()
    entry = found["demo-proj"]
    assert entry["done"] == 2
    assert len(entry["done_recent"]) == 2
    assert entry["done_recent"][0]["id"] == "newer-task"
    assert entry["done_recent"][1]["id"] == "older-task"
    for row in entry["done_recent"]:
        assert set(row.keys()) >= {"id", "closed_at", "how", "merged_sha", "rooms", "summary"}
        assert row["how"] == "merged"


# ----------------------------------------------------------------------------------------------
# bridge.py's own duplicate (git_finish_branch()/apply_conflict_patch() - the Telegram-merge path)
# ----------------------------------------------------------------------------------------------

def test_bridge_render_outcome_section_matches_review_servers_own_shape(bridge, review_server):
    fields = {"how": "merged", "closed_at": "2026-09-28", "merged_sha": "1234567890ab",
             "target_branch": "master", "rooms": ["aaaa1111"], "diffstat": "1 file changed",
             "test_summary": "OK", "review_verdict": "ok", "reviewer": "m", "closing_note": "done"}
    assert bridge.module.render_outcome_section(fields) == review_server.render_outcome_section(fields)


def test_task_close_move_commands_includes_the_outcome_text_once_and_idempotently(bridge):
    lines = bridge.module._task_close_move_commands(
        "demo-a", "-c user.name=agent", "file: demo-a merged, task moved to done/",
        bridge.module.render_outcome_section({"how": "merged"}))
    script = "\n".join(lines)
    assert "mv docs/TASKS/demo-a.md docs/TASKS/done/demo-a.md" in script
    assert "grep -q '^## Outcome (rig,'" in script, "must never append a second Outcome section"
    assert "base64 -d >> docs/TASKS/done/demo-a.md" in script
    assert 'commit -q -m "file: demo-a merged, task moved to done/"' in script


def test_task_close_move_commands_adds_no_outcome_block_when_given_no_text(bridge):
    lines = bridge.module._task_close_move_commands(
        "demo-a", "-c user.name=agent", "file: demo-a merged", "")
    script = "\n".join(lines)
    assert "base64" not in script
    assert "grep -q" not in script


def test_bridge_mirrors_the_reviewer_model_onto_conversation_tags(bridge):
    """rig-panel-2026-09-28: `review-server`'s Outcome section names a reviewer model
    (`have.get("reviewmodel")`) - it can only read one back if `TAG_FIELDS` actually mirrors
    `review_verdict_model` onto the conversation's own tags under that key."""
    field_map = dict(bridge.module.TAG_FIELDS)
    assert field_map.get("review_verdict_model") == "reviewmodel"

    bridge.router.routes["oh_get:/conversations/cid1"] = {"tags": {"reviewmodel": "claude-opus"}}
    row = bridge.module.tags_recall("cid1")
    assert row.get("review_verdict_model") == "claude-opus"
