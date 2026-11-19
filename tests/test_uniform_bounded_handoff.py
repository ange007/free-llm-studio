"""F3: the uniform bounded handoff (docs/plans/PLAN-fl-orchestrate-integration.md, phase F3.2).

The handoff brief a successor reads - a fresh room (heir), a clean-round note, a re-cut stage, or a stage
cut from a task whose rooms burned - is produced in several places, not one. F3 keeps them the single set
of handoff fields, ALL size-capped, on every end_ladder / recut / heir transition, so a long-lived branch
or a long findings list cannot grow a stage's brief without bound (the stage body is written straight to
the task file and is not token-cut the way the heir note is).

What is pinned (the measured fix):
  * `roomplan.failure_text` is capped (limit=1800) even for a huge prior room and findings list
  * `handover_note._work_lines` / `burned_sections` / `branch_holds` are bounded even for a branch with
    hundreds of commits and files (before F3 they dumped every commit subject and file name, uncapped)
  * `split.recut_note`'s burned-findings (`told`) is capped, so the re-cut brief is bounded regardless of
    what a caller passes
  * the heir note (`render_note`) stays within `NOTE_CHARS`
  * the fixed field list `handover.CARRY_KEYS` carries the review history and the repeat escalations, and
    never carries the ladder (the ladder keys stay out, kept as history instead)
"""
import conftest  # noqa: F401  - puts this checkout's rigcore on the path

import rigcore.roomplan as _roomplan
import rigcore.split as _split
import rigcore.handover as _handover
import rigcore.common.handover_note as _note
import rigcore.common.ladder as _ladder


def _huge_findings(n=60):
    return [{"where": "file%d.py:line%d" % (i, i), "what": ("finding body " * 30)} for i in range(n)]


def _huge_work(commits=400, files=900):
    return {"ahead": commits,
            "subjects": ["commit subject number %d, a fairly long one that should be truncated" % i for i in range(commits)],
            "files": ["src/module_%d/file_%d.py" % (i // 10, i % 10) for i in range(files)],
            "more": 0}


def test_failure_text_is_capped():
    prior = {"steps_out": {"lane": "code"}, "outcome_note": "note " * 400, "test_line": "test " * 400}
    out = _roomplan.failure_text(prior, _huge_findings(), limit=1800)
    assert len(out) <= 1800, "failure_text must not outgrow its limit"


def test_burned_sections_is_bounded_for_a_long_branch():
    # boundedness is INVARIANCE: a 400-commit branch must not grow the section beyond a 15-commit one
    # (only the "(and N more)" count differs). Before F3 the section carried every subject and every file.
    big = _note.burned_sections("task-1", "task/task-1", _huge_work(400, 900), _huge_findings(), source="room00001", kept="deadbeef")
    above = _note.burned_sections("task-1", "task/task-1", _huge_work(15, 45), _huge_findings(), source="room00001", kept="deadbeef")
    assert len(big) <= len(above) + 32, "burned_sections grew with branch size (%d vs %d chars)" % (len(big), len(above))
    # and it says how much was cut, not that it dropped the rest silently
    assert "more" in big


def test_work_lines_are_capped():
    work = _huge_work()
    lines = _note._work_lines(work)
    joined = "\n".join(lines)
    assert joined.count("- ") <= 12, "commit subjects are capped at 12"
    assert "and %d more" % (900 - 40) in joined or "more" in joined
    # a small branch is not cut at all
    small = _note._work_lines({"ahead": 2, "subjects": ["a", "b"], "files": ["x.py"], "more": 0})
    assert "a" in small[0] and "b" in small[0] and "x.py" in small[1]


def test_branch_holds_is_bounded_for_a_long_branch():
    big = _note.branch_holds("task/task-1", _huge_work(400, 900), _huge_findings(), source="room00001")
    above = _note.branch_holds("task/task-1", _huge_work(15, 45), _huge_findings(), source="room00001")
    assert len(big) <= len(above) + 32, "branch_holds grew with branch size (%d vs %d chars)" % (len(big), len(above))


def test_recut_note_told_is_capped():
    told = "finding " * 5000            # an unbounded caller input must not outgrow the note
    out = _split.recut_note("/nonexistent", "task-1", "task-1-s3", told=told, why="")
    # the fixed re-cut lines plus the capped told
    assert len(out) <= 2400 + 800, "recut_note's told is capped (got %d chars)" % len(out)
    assert "finding" in out


def test_heir_note_stays_within_note_chars():
    row = {"task": "task-1", "objective": "do the thing", "task_block": "TASK: " + ("x " * 800),
           "review_findings": _huge_findings(), "round_regressions": [{"what": "w " * 400} for _ in range(8)]}
    note = _note.render_note(row, _huge_findings(), tried=["t" * 300] * 10, branch="task/task-1")
    assert len(note) <= _note.NOTE_CHARS + 64, "the heir note must stay within NOTE_CHARS (got %d)" % len(note)


def test_carry_keys_is_the_fixed_field_list():
    # the fixed set a change must not break: it carries the review history and the repeat escalations...
    for key in ("review_rounds_history", "repeat_escalations", "review_findings", "escalated", "escalated_lane"):
        assert key in _handover.CARRY_KEYS, key
    # ...and never the ladder (an heir decides on its own rejections; the predecessor's ladder is history)
    for key in _ladder.LADDER_KEYS:
        assert key not in _handover.CARRY_KEYS, key


def test_recut_note_told_keeps_its_line_structure_within_the_cap():
    # B12: the findings are a list; collapsing every whitespace (newlines included) flattened it into one paragraph
    told = ("The review rejected this task.\n\n\n\n  - finding one:   the   check   fails  \n- finding two: the edge is open\n"
            "   \n- finding three\n")
    out = _split.recut_note("/nonexistent", "task-1", "task-1-s3", told=told, why="")
    tail = out.split("\n\n", 1)[1]
    assert tail == ("The review rejected this task.\n\n- finding one: the check fails\n- finding two: the edge is open\n\n- finding three"), repr(tail)
    long_lines = "\n".join("- finding %d %s" % (i, "word " * 20) for i in range(200))
    out = _split.recut_note("/nonexistent", "task-1", "task-1-s3", told=long_lines, why="")
    assert len(out.split("\n\n", 1)[1]) <= 2400 and out.count("\n- finding") > 10, "still bounded, still a list"
