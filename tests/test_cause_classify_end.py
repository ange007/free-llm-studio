"""`rigcore.common.cause.classify_end`: what a finished room whose task file did not change LEFT (design 4, 2026-10-15).

Work is only a commit the room made itself (the bridge's `agent` identity) inside `start_head..`, changing a non-junk file. The five cases of
2026-10-14 are fixtures. The git half (`endfacts.gather`) is checked on a real throwaway repository.
"""
import os
import subprocess

import conftest  # noqa: F401
from rigcore.common import cause, endfacts, taskfile

NOW = 1_000_000.0


def junk(path):
    return path.startswith("test-results/") or path.endswith(".log")


def commit(author="agent", paths=("src/a.py",), sha="c1"):
    return {"sha": sha, "author": author, "paths": list(paths)}


def facts(**kw):
    base = {"now": NOW, "ended_at": NOW - 600, "pending": False, "branch_exists": True, "start_head": "s0", "commits": [], "tip_ahead": 0,
            "heads": [], "is_junk": junk}
    base.update(kw)
    return base


def kind(goal=None, **kw):
    return cause.classify_end({}, goal if goal is not None else {"left_work_state": "clean"}, facts(**kw))


def test_the_agents_own_commit_with_a_real_file_is_work():
    assert kind(commits=[commit()])["kind"] == "committed"


def test_a_rig_commit_hygiene_or_autofix_is_not_work():
    assert kind(commits=[commit(author="rig", paths=["src/a.py"])])["kind"] == "empty"


def test_an_agent_commit_of_junk_or_only_the_task_file_is_not_work():
    assert kind(commits=[commit(paths=["test-results/x/y.png", "run.log"])])["kind"] == "empty"
    assert kind(commits=[commit(paths=["docs/TASKS/t.md"])])["kind"] == "empty"


def test_an_inherited_branch_with_no_new_agent_commit_is_empty_not_work():
    # `tip_ahead` says the branch is ahead of the base (inherited from the previous attempt) but nothing is after start_head
    got = kind(commits=[], tip_ahead=7)
    assert got["kind"] == "empty"


def test_an_inherited_best_ref_is_not_work():
    inherited = {"sha": "b1", "commits": [], "attempt_only": False}          # `refs/rig/best/<cid>` copied from the parent: not after start_head
    assert kind(heads=[inherited])["kind"] == "empty"


def test_a_head_the_room_made_itself_counts():
    mine = {"sha": "h1", "commits": [commit()], "attempt_only": False}
    assert kind(heads=[mine])["kind"] == "committed"


def test_heads_that_survive_only_under_an_attempt_tag_are_superseded():
    gone = {"sha": "h1", "commits": [], "attempt_only": True}
    assert kind(heads=[gone], branch_exists=True, start_head="")["kind"] == "superseded"


def test_a_missing_branch_is_empty_with_a_clean_look_and_unknown_without_one():
    assert kind(branch_exists=False, commits=None)["kind"] == "empty"
    assert kind({"left_work_state": ""}, branch_exists=False, commits=None)["kind"] == "unknown"


def test_no_look_yet_is_deferred_and_after_the_grace_it_is_unknown():
    assert kind({}, pending=True)["kind"] == "deferred"
    late = kind({}, pending=True, ended_at=NOW - cause.LOOK_GRACE_S - 1)
    assert late["kind"] == "unknown"


def test_a_room_without_a_start_head_is_empty_only_by_the_old_evidence_and_a_clean_look():
    assert kind(start_head="", tip_ahead=0)["kind"] == "empty"
    assert kind(start_head="", tip_ahead=3)["kind"] == "unknown"
    assert kind({"left_work_state": "refused"}, start_head="", tip_ahead=0)["kind"] == "unknown"


def test_unreadable_commits_are_unknown_not_empty():
    assert kind(commits=None)["kind"] == "unknown"


def test_the_rooms_own_claim_is_kept_beside_the_verdict():
    got = kind({"left_work_state": "clean", "outcome_note": "updated package.json"})
    assert got["kind"] == "empty" and got["claim"] == "updated package.json"


def test_6296c655_the_look_decides_not_the_audit_race():
    """Ended 19:19:59; the audit read it at 19:21:21 and the look came at 19:22:46: until then it is `deferred`, then `empty` with the claim."""
    early = cause.classify_end({}, {"outcome_note": "updated package.json"}, facts(pending=True, ended_at=NOW - 82))
    assert early["kind"] == "deferred"
    late = cause.classify_end({}, {"left_work_state": "clean", "outcome_note": "updated package.json"}, facts())
    assert (late["kind"], late["claim"]) == ("empty", "updated package.json")


# ------------------------------------------------------------------------------------------------------- brief_sig

BRIEF = "---\nid: t1\nfiles: [a.py]\ncheck: pytest -q\nacceptance: it works\nlane: code\nscouted: 2026-10-01\n---\n# Title\n\nDo the thing.\n"


def test_brief_sig_ignores_lane_scouted_cleared_on_and_whitespace():
    base = taskfile.brief_sig(BRIEF)
    other = BRIEF.replace("lane: code", "lane: strong").replace("scouted: 2026-10-01", "scouted: 2026-10-09\ncleared_on: 2026-10-10")
    assert taskfile.brief_sig(other) == base
    assert taskfile.brief_sig(BRIEF.replace("Do the thing.", "Do   the\nthing.\n\n")) == base


def test_brief_sig_changes_with_the_allow_listed_fields_and_the_body():
    base = taskfile.brief_sig(BRIEF)
    assert taskfile.brief_sig(BRIEF.replace("a.py", "b.py")) != base
    assert taskfile.brief_sig(BRIEF.replace("it works", "it works well")) != base
    assert taskfile.brief_sig(BRIEF.replace("Do the thing.", "Do another thing.")) != base


def test_brief_sig_ignores_a_rig_outcome_section_but_not_an_owners_note_after_it():
    outcome = "\n## Outcome (rig, 2026-10-12)\n\nclosed by the rig, sha abc\n"
    with_outcome = BRIEF + outcome
    assert taskfile.brief_sig(with_outcome) == taskfile.brief_sig(BRIEF)
    assert taskfile.brief_sig(with_outcome.replace("abc", "def")) == taskfile.brief_sig(BRIEF)
    noted = with_outcome + "\n## Owner's note (2026-10-13)\n\nuse the other API\n"
    assert taskfile.brief_sig(noted) != taskfile.brief_sig(BRIEF)


# ------------------------------------------------------------------------------------------------------- git facts

def git(root, *args):
    env = dict(os.environ, GIT_AUTHOR_NAME="x", GIT_AUTHOR_EMAIL="x@x", GIT_COMMITTER_NAME="x", GIT_COMMITTER_EMAIL="x@x")
    return subprocess.run(["git", "-C", str(root)] + list(args), capture_output=True, text=True, env=env, check=True).stdout.strip()


def make(root, who, name, text="x"):
    path = os.path.join(str(root), name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    git(root, "add", "-A")
    git(root, "-c", "user.name=" + who, "-c", "user.email=%s@local" % who, "commit", "-q", "-m", "m " + name, "--author=%s <%s@local>" % (who, who))
    return git(root, "rev-parse", "HEAD")


def repo(tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    make(root, "owner", "README.md")
    return root


def test_endfacts_reads_the_rooms_own_agent_commits_after_the_start_head(tmp_path):
    root = repo(tmp_path)
    git(root, "checkout", "-q", "-b", "task/x")
    inherited = make(root, "agent", "old.py")                 # an earlier attempt's commit, inherited by the room
    start = inherited
    make(root, "rig", "src/lint.py")                          # the rig's own commit
    got = endfacts.gather_end_facts(str(root), "task/x", start, {}, is_junk=junk, now=NOW)
    assert cause.classify_end({}, {"left_work_state": "clean"}, got)["kind"] == "empty"
    make(root, "agent", "src/a.py")
    got = endfacts.gather_end_facts(str(root), "task/x", start, {}, is_junk=junk, now=NOW)
    assert cause.classify_end({}, {"left_work_state": "clean"}, got)["kind"] == "committed"


def test_endfacts_reads_a_reset_branch_whose_old_head_is_only_under_an_attempt_tag_as_superseded(tmp_path):
    root = repo(tmp_path)
    git(root, "checkout", "-q", "-b", "task/x")
    old = make(root, "agent", "src/a.py")
    git(root, "tag", "attempt/x/1", old)
    git(root, "checkout", "-q", "main")
    git(root, "branch", "-f", "task/x", "main")               # the owner's "from scratch"
    row = {"checkpoint_heads": [old[:7]], "left_work_state": "clean"}
    got = endfacts.gather_end_facts(str(root), "task/x", "", row, is_junk=junk, now=NOW)
    assert got["heads"] and got["heads"][0]["attempt_only"] is True
    assert cause.classify_end({}, row, got)["kind"] == "superseded"


def test_endfacts_a_missing_branch(tmp_path):
    root = repo(tmp_path)
    got = endfacts.gather_end_facts(str(root), "task/never", "", {"left_work_state": "clean"}, is_junk=junk, now=NOW)
    assert got["branch_exists"] is False
    assert cause.classify_end({}, {"left_work_state": "clean"}, got)["kind"] == "empty"
    assert cause.classify_end({}, {}, got)["kind"] == "unknown"
