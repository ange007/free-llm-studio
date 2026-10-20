"""rig-host-2026-09-29-the-notice-feed-repeats-itself.

Measured on 109's live notices.jsonl (2026-09-29): 788 lines, the panel's own badge reading 244 "unread".
~280 of those lines were `room-outcome-audit`'s `committed_no_writeup` notice repeating for the same few
rooms (73 of them for one room, `3e0b594c`, task `kontrl-tariff-34-benefits-not-editable`, in ~22 h); 18
were "a room is running without a key of its own"; 22 were `rig-autodispatch`'s "paused rooms released"
from host `hypervisor`. rig-notify's own append-only notices file had no dedup at all before this fix -
only the (separate, and `--no-hold`-skippable) Telegram-repeat book did - so every caller's own in-script
guard was the only thing standing between one occurrence and one row, and at least two of them
(`room-outcome-audit`'s static `--kind` and `rig-autodispatch`'s list-shaped `--kind`) never gave
rig-notify a stable subject to fold repeats on in the first place.

This covers, in order: rig-notify's own central fold (dedup + repeats + last_at, the re-notify window,
materially-different content starting a fresh row); `room-outcome-audit`'s `task_has_rig_outcome()` (item
2 - a task the rig itself already closed with an Outcome downgrades to info); the panel's severity-tier
unread counting (item 3); and the one-off `notices.jsonl` cleanup (item 4).
"""
import json
import os
import subprocess
import sys
import time

import conftest

RIG_NOTIFY_PATH = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "litellm", "rig-notify")
CLEANUP_PATH = os.path.join(
    conftest.REPO_ROOT, "rig", ".rig-host-2026-09-29-the-notice-feed-repeats-itself-cleanup.py")


# ───────────────────────────── rig-notify: the central fold ─────────────────────────────

def _run_notify(tmp_path, *args):
    env = dict(os.environ)
    env.update({
        "RIG_NOTIFY_STATE_DIR": str(tmp_path),
        "RIG_NOTIFY_NOTICES": str(tmp_path / "notices.jsonl"),
        "LITELLM_ENV": str(tmp_path / "no-such-env"),
        "RIG_NOTIFY_CONF": str(tmp_path / "no-such-conf"),
        "RIG_NOTIFY_SETTINGS": str(tmp_path / "no-such-settings2"),
    })
    return subprocess.run([sys.executable, RIG_NOTIFY_PATH, "--quiet"] + list(args),
                           capture_output=True, text=True, env=env, timeout=30)


def _notices(tmp_path):
    path = tmp_path / "notices.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_a_repeat_of_the_same_subject_folds_into_one_row(tmp_path):
    """The exact bug: `--kind` names a stable subject, the text differs only by a running number (a
    room's own elapsed minutes) - the second call must update the first row, not add a second."""
    r1 = _run_notify(tmp_path, "--kind", "committed_no_writeup:demo-task:abcd1234",
                      "room abcd1234 ran 10 min on review")
    assert r1.returncode in (0, 1, 3), r1.stderr
    _run_notify(tmp_path, "--kind", "committed_no_writeup:demo-task:abcd1234",
                "room abcd1234 ran 25 min on review")
    rows = [r for r in _notices(tmp_path) if "text" in r]
    assert len(rows) == 1, "a repeat of the same subject must fold into the existing row, not add one"
    assert rows[0]["repeats"] == 2
    assert rows[0]["last_at"] >= rows[0]["at"]


def test_a_different_subject_never_folds_with_another(tmp_path):
    """Two different `--kind` subjects (two different rooms) never fold into each other's row, even with
    near-identical wording."""
    _run_notify(tmp_path, "--kind", "committed_no_writeup:demo-task:aaaaaaaa", "room aaaaaaaa ran 10 min")
    _run_notify(tmp_path, "--kind", "committed_no_writeup:demo-task:bbbbbbbb", "room bbbbbbbb ran 10 min")
    rows = [r for r in _notices(tmp_path) if "text" in r]
    assert len(rows) == 2


def test_materially_different_text_starts_a_fresh_row_even_for_the_same_subject(tmp_path):
    """The same `--kind`, but wording that is not just a changed number, gets its own row - a repeat only
    folds when the content is actually unchanged in substance."""
    _run_notify(tmp_path, "--kind", "k1", "the lane review does not answer")
    _run_notify(tmp_path, "--kind", "k1", "the branch now holds three real commits")
    rows = [r for r in _notices(tmp_path) if "text" in r]
    assert len(rows) == 2


def test_no_kind_given_still_folds_identical_text(tmp_path):
    """A caller with no stable subject at all still gets the fold, off the text's own shape."""
    _run_notify(tmp_path, "identical message with no stable subject at all")
    _run_notify(tmp_path, "identical message with no stable subject at all")
    rows = [r for r in _notices(tmp_path) if "text" in r]
    assert len(rows) == 1
    assert rows[0]["repeats"] == 2


def test_a_repeat_past_the_merge_window_starts_a_fresh_row(tmp_path):
    """A subject seen again after the 24 h merge window is a new occurrence, not a fold - so a subject
    that goes quiet and then fires again still reaches the owner as its own row."""
    _run_notify(tmp_path, "--kind", "k2", "stale occurrence")
    rows = [r for r in _notices(tmp_path) if "text" in r]
    assert len(rows) == 1
    row = rows[0]
    row["at"] = row["last_at"] = time.time() - 25 * 3600
    (tmp_path / "notices.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
    _run_notify(tmp_path, "--kind", "k2", "stale occurrence")
    rows_after = [r for r in _notices(tmp_path) if "text" in r]
    assert len(rows_after) == 2, "a subject silent for over the merge window must start a fresh row"


# ───────────────────────────── room-outcome-audit: item 2 ─────────────────────────────

def test_task_has_rig_outcome_reads_the_open_task_file(tmp_path):
    module = conftest.load_room_outcome_audit(tmp_path)
    tasks = os.path.join(module.PROJECTS, "demo", "docs", "TASKS")
    os.makedirs(tasks)
    with open(os.path.join(tasks, "demo-task.md"), "w", encoding="utf-8") as fh:
        fh.write("# demo-task\n\nacceptance: ...\n\n## Outcome (rig, 2026-09-29)\n\nmerged.\n")
    assert module.task_has_rig_outcome("demo", "demo-task") is True


def test_task_has_rig_outcome_reads_the_done_task_file(tmp_path):
    module = conftest.load_room_outcome_audit(tmp_path)
    done = os.path.join(module.PROJECTS, "demo", "docs", "TASKS", "done")
    os.makedirs(done)
    with open(os.path.join(done, "demo-task.md"), "w", encoding="utf-8") as fh:
        fh.write("# demo-task\n\n## Outcome (rig, 2026-09-29)\n\nmerged and closed.\n")
    assert module.task_has_rig_outcome("demo", "demo-task") is True


def test_task_has_rig_outcome_is_false_with_no_outcome_section(tmp_path):
    module = conftest.load_room_outcome_audit(tmp_path)
    tasks = os.path.join(module.PROJECTS, "demo", "docs", "TASKS")
    os.makedirs(tasks)
    with open(os.path.join(tasks, "demo-task.md"), "w", encoding="utf-8") as fh:
        fh.write("# demo-task\n\nacceptance: ...\n")
    assert module.task_has_rig_outcome("demo", "demo-task") is False


def test_task_has_rig_outcome_is_false_when_the_file_is_gone(tmp_path):
    module = conftest.load_room_outcome_audit(tmp_path)
    assert module.task_has_rig_outcome("demo", "no-such-task") is False


# ───────────────────────────── the panel: item 3 ─────────────────────────────

def _notice_row(**over):
    row = {"v": 1, "id": "id-1", "at": time.time(), "iso": "2026-09-29T00:00:00Z", "host": "devtools",
           "via": "", "source": "demo", "severity": "warning", "kind": "k", "dedup": "k",
           "event": "", "category": "rooms", "text": "demo", "telegram": "pending"}
    row.update(over)
    return row


def test_committed_no_writeup_info_severity_does_not_count_toward_unread(tmp_path):
    """The core of item 3: a `committed_no_writeup` notice sent with `severity=info` (a task the rig
    already closed with an Outcome) must not inflate the badge the owner reads first."""
    notices = tmp_path / "notices.jsonl"
    with open(notices, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(_notice_row(id="a", severity="info", kind="committed_no_writeup:t:aaaaaaaa",
                                         dedup="da")) + "\n")
        fh.write(json.dumps(_notice_row(id="b", severity="warning", kind="committed_no_writeup:t:bbbbbbbb",
                                         dedup="db")) + "\n")
    # BRIDGE_STATE must move too: NOTICE_FILES's second entry lives beside it
    # (notices-bridge.jsonl) - left at its live default this test would read 109's own real bridge
    # notices alongside the synthetic ones above.
    module = conftest.load_review_server(tmp_path, env={"RIG_NOTIFY_NOTICES": str(notices),
                                                          "BRIDGE_STATE": str(tmp_path / "state.json")})
    data = module.dash_notices({})
    assert data["unread"] == 1, "only the warn-tier subject should count toward the badge"
    # Both still show up in the list itself - info is filtered from the counter, not from the feed.
    assert data["rows"] == 2


def test_repeats_add_into_count_and_unread_instead_of_one_row_each(tmp_path):
    """A single already-folded row carrying `repeats: 5` must contribute 5 to `count`, matching how many
    times it actually happened, even though it is only one line in the file."""
    notices = tmp_path / "notices.jsonl"
    with open(notices, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(_notice_row(severity="warning", repeats=5, last_at=time.time())) + "\n")
    # BRIDGE_STATE must move too: NOTICE_FILES's second entry lives beside it
    # (notices-bridge.jsonl) - left at its live default this test would read 109's own real bridge
    # notices alongside the synthetic ones above.
    module = conftest.load_review_server(tmp_path, env={"RIG_NOTIFY_NOTICES": str(notices),
                                                          "BRIDGE_STATE": str(tmp_path / "state.json")})
    data = module.dash_notices({})
    assert data["notices"][0]["count"] == 5
    assert data["unread"] == 1, "one unread subject, however many times it repeated"


def test_notice_tier_maps_rig_notifys_five_severities_to_three(tmp_path):
    module = conftest.load_review_server(tmp_path)
    assert module.notice_tier("critical") == "action"
    assert module.notice_tier("urgent") == "action"
    assert module.notice_tier("warning") == "warn"
    assert module.notice_tier("info") == "info"
    assert module.notice_tier("test") == "info"


# ───────────────────────────── the one-off cleanup: item 4 ─────────────────────────────

def _write_notices(path, rows):
    with open(path, "w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row) + "\n")


def test_cleanup_collapses_duplicate_rows_and_keeps_a_backup(tmp_path):
    notices = tmp_path / "notices.jsonl"
    t0 = time.time() - 3600
    rows = [_notice_row(id="demo-%d" % i, at=t0 + i * 60,
                         kind="committed_no_writeup:demo-task:abcd1234", dedup="demokey",
                         text="room abcd1234 ran %d min on review" % (i * 15))
            for i in range(5)]
    rows.append(_notice_row(id="other-1", at=t0 + 10, severity="info", kind="k2", dedup="k2fold",
                             text="a totally unrelated notice"))
    _write_notices(notices, rows)

    result = subprocess.run([sys.executable, CLEANUP_PATH, str(notices)],
                             capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert "6 total line(s)" in result.stdout
    assert "6 text row(s) -> 2" in result.stdout

    collapsed = [json.loads(line) for line in notices.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(collapsed) == 2
    demo_row = next(r for r in collapsed if r["dedup"] == "demokey")
    assert demo_row["repeats"] == 5
    assert demo_row["id"] == "demo-0", "the surviving row keeps the FIRST occurrence's id"

    backup = tmp_path / "notices.jsonl.bak-dedup-20260929"
    assert backup.exists()
    backed_up = [json.loads(line) for line in backup.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(backed_up) == 6, "the backup holds every original row, uncollapsed"


def test_cleanup_is_idempotent_once_its_backup_exists(tmp_path):
    notices = tmp_path / "notices.jsonl"
    _write_notices(notices, [_notice_row(id="only-one")])
    subprocess.run([sys.executable, CLEANUP_PATH, str(notices)], capture_output=True, text=True, timeout=30)
    before = notices.read_text(encoding="utf-8")
    result = subprocess.run([sys.executable, CLEANUP_PATH, str(notices)],
                             capture_output=True, text=True, timeout=30)
    assert result.returncode == 0
    assert "already collapsed" in result.stdout
    assert notices.read_text(encoding="utf-8") == before


def test_cleanup_never_folds_two_different_subjects_together(tmp_path):
    notices = tmp_path / "notices.jsonl"
    _write_notices(notices, [
        _notice_row(id="x1", kind="committed_no_writeup:t:aaaaaaaa", dedup="dx"),
        _notice_row(id="x2", kind="committed_no_writeup:t:bbbbbbbb", dedup="dy"),
    ])
    subprocess.run([sys.executable, CLEANUP_PATH, str(notices)], capture_output=True, text=True, timeout=30)
    collapsed = [json.loads(line) for line in notices.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(collapsed) == 2
