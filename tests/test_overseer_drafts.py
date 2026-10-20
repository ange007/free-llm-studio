"""rig-overseer-2026-10-18-overseer-drafts-land-untracked-and-nothing-triages-them.

The overseer's drafts used to be loose files in the owner's checkout, and "already filed" looked only at that directory:
20 of 20 drafts untracked and unreal, closed tasks filed again under a new title. Now the task index is read from git
(queued, proposed, closed with why), and a draft is one commit on the branch `overseer-drafts`, made with plumbing so
the checkout is never touched. Real throwaway git repositories; no network, no host."""
import json
import os
import subprocess
import time

import conftest
import overseer_drafts as od

SCRIPT = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-overseer")

OPEN = "rig-x-2026-10-01-an-open-task"
PROPOSED = "rig-overseer-2026-10-10-lane-y-slow-answers"
DONE = "rig-overseer-2026-10-08-fixed-thing"
REJECTED = "rig-overseer-2026-10-05-shared-probe-looks-missing"


def git(root, *args, env=None, check=True):
    full = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@l", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@l")
    full.update(env or {})
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, env=full)
    if check:
        assert done.returncode == 0, done.stderr
    return done.stdout


def task(**fields):
    head = "\n".join("%s: %s" % (k, v) for k, v in fields.items() if k != "title")
    return "---\n%s\n---\n\n# %s\n\nBody.\n" % (head, fields.get("title", "A task"))


def put(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def make_repo(tmp_path):
    root = tmp_path / "rig"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    put(root, "docs/TASKS/%s.md" % OPEN, task(id=OPEN, severity="minor", title="An open task"))
    put(root, "docs/TASKS/BACKLOG.md", "# Backlog\n")
    put(root, "docs/TASKS/proposed/%s.md" % PROPOSED,
        task(id=PROPOSED, severity="minor", generated_by="rig-overseer", proposed_on="2026-10-10", title="Lane y slow answers"))
    put(root, "docs/TASKS/done/%s.md" % DONE,
        task(id=DONE, status="done", outcome='"fixed by abc123 on 2026-10-09; re-measured"', title="Fixed thing"))
    put(root, "docs/TASKS/rejected/%s.md" % REJECTED,
        task(id=REJECTED, status="rejected", triage='"by design: the lane shares one probe"', title="Shared probe looks missing"))
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "seed")
    return root


def test_the_index_comes_from_git_and_a_stale_copy_in_the_tree_is_not_filed(tmp_path):
    root = make_repo(tmp_path)
    put(root, "docs/TASKS/proposed/rig-overseer-2026-10-12-stale-copy.md", task(id="stale", title="Stale"))   # untracked, as MEGA leaves them
    index = od.read_index(str(root), time.time())
    assert index.error == ""
    assert {i: e.where for i, e in index.by_id.items()} == {OPEN: "open", PROPOSED: "proposed", DONE: "closed", REJECTED: "closed"}
    assert "rig-overseer-2026-10-12-stale-copy" not in index.by_id, "an untracked file is not a filed task"
    assert "BACKLOG" not in index.by_id


def test_the_prompt_block_carries_every_closed_id_with_its_reason_and_the_queued_and_proposed_ones(tmp_path):
    root = make_repo(tmp_path)
    block = od.read_index(str(root), time.time()).block()
    assert "%s | done: fixed by abc123 on 2026-10-09; re-measured" % DONE in block
    assert "%s | rejected: by design: the lane shares one probe" % REJECTED in block, "the closed ones say why they were closed"
    assert OPEN in block and "%s | Lane y slow answers" % PROPOSED in block
    assert block.index("CLOSED") < block.index("QUEUED") < block.index("PROPOSED drafts")


def test_a_closed_task_outside_the_thirty_days_is_found_by_id_but_not_listed(tmp_path):
    root = make_repo(tmp_path)
    old = "rig-overseer-2026-08-01-long-closed"
    put(root, "docs/TASKS/rejected/%s.md" % old, task(id=old, status="rejected", triage="noise", title="Long closed"))
    git(root, "add", "-A")
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - 60 * 86400))
    git(root, "commit", "-q", "-m", "old close", env={"GIT_COMMITTER_DATE": stamp, "GIT_AUTHOR_DATE": stamp})
    index = od.read_index(str(root), time.time())
    assert index.get(old).where == "closed", "it still stops a restatement"
    assert old not in index.block(), "but it does not cost prompt tokens"
    assert DONE in index.block()


def test_a_closed_id_outranks_a_queued_and_a_proposed_one_across_refs(tmp_path):
    root = make_repo(tmp_path)
    git(root, "checkout", "-q", "-b", "triage")
    git(root, "mv", "docs/TASKS/proposed/%s.md" % PROPOSED, "docs/TASKS/done/%s.md" % PROPOSED)
    git(root, "commit", "-q", "-m", "close it")
    git(root, "checkout", "-q", "main")
    index = od.read_index(str(root), time.time(), "HEAD triage")
    assert index.get(PROPOSED).where == "closed", "the owner's triage lives on another line than the checkout"
    assert od.read_index(str(root), time.time(), "HEAD").get(PROPOSED).where == "proposed"


def test_an_unreadable_repository_is_an_error_not_an_empty_index(tmp_path):
    index = od.read_index(str(tmp_path), time.time())
    assert index.error and not index.by_id
    assert "could not be read" in index.block()


def test_a_draft_is_one_commit_on_its_own_branch_and_the_checkout_is_not_touched(tmp_path):
    root = make_repo(tmp_path)
    head = git(root, "rev-parse", "HEAD").strip()
    rel = od.draft_path("rig-overseer-2026-10-19-new-fault.md")
    sha, why = od.land(str(root), {rel: task(id="rig-overseer-2026-10-19-new-fault", title="New fault")}, "overseer: 1 draft")
    assert why == "" and sha
    assert git(root, "rev-parse", "HEAD").strip() == head, "HEAD does not move"
    assert git(root, "status", "--porcelain").strip() == "", "nothing untracked, nothing modified in the checkout"
    assert not (root / rel).exists(), "the working tree never gets the file"
    assert git(root, "rev-parse", "overseer-drafts").strip() == sha
    assert "# New fault" in git(root, "show", "overseer-drafts:" + rel)
    assert git(root, "rev-list", "--count", "HEAD..overseer-drafts").strip() == "1"
    assert "rig-overseer-2026-10-19-new-fault" in od.read_index(str(root), time.time()).by_id, "the next pass sees it as filed: never written twice"


def test_landing_the_same_text_again_makes_no_second_commit(tmp_path):
    root = make_repo(tmp_path)
    rel = od.draft_path("rig-overseer-2026-10-19-same.md")
    first, _ = od.land(str(root), {rel: "text\n"}, "m")
    again, why = od.land(str(root), {rel: "text\n"}, "m")
    assert first and again == "" and why == ""
    assert git(root, "rev-list", "--count", "HEAD..overseer-drafts").strip() == "1"


def test_unmerged_drafts_stack_and_a_merged_branch_starts_fresh_from_the_line(tmp_path):
    root = make_repo(tmp_path)
    od.land(str(root), {od.draft_path("rig-overseer-2026-10-19-a.md"): "a\n"}, "a")
    od.land(str(root), {od.draft_path("rig-overseer-2026-10-20-b.md"): "b\n"}, "b")
    assert git(root, "rev-list", "--count", "HEAD..overseer-drafts").strip() == "2", "the second goes on top of the first, which nobody merged"
    assert git(root, "ls-tree", "--name-only", "overseer-drafts", "docs/TASKS/proposed/").count("rig-overseer-2026-10-") == 3
    git(root, "merge", "-q", "--ff-only", "overseer-drafts")                      # the owner promotes
    od.land(str(root), {od.draft_path("rig-overseer-2026-10-21-c.md"): "c\n"}, "c")
    assert git(root, "rev-list", "--count", "HEAD..overseer-drafts").strip() == "1", "a merged branch is not stacked on"


def test_an_edit_gets_the_old_text_and_none_skips_the_file(tmp_path):
    root = make_repo(tmp_path)
    rel = "docs/TASKS/done/%s.md" % DONE
    seen = {}

    def edit(old):
        seen["old"] = old
        return old + "\n> annotated\n"

    sha, why = od.land(str(root), {rel: edit, od.draft_path("rig-overseer-x.md"): lambda old: None}, "m")
    assert why == "" and "outcome" in seen["old"]
    assert git(root, "show", "overseer-drafts:" + rel).endswith("> annotated\n")
    assert "rig-overseer-x.md" not in git(root, "ls-tree", "-r", "--name-only", "overseer-drafts")


def test_the_gate_refuses_a_path_outside_proposed():
    assert od.draft_path("rig-overseer-2026-10-19-ok.md") == "docs/TASKS/proposed/rig-overseer-2026-10-19-ok.md"
    for bad in ("../x.md", "a/b.md", "x.txt", ".hidden.md", "../../etc/passwd"):
        try:
            od.draft_path(bad)
        except RuntimeError:
            continue
        raise AssertionError("accepted %r" % bad)


def test_a_recurrence_line_is_dated_once_counted_and_raises_a_minor_draft_but_only_annotates_a_closed_one():
    text = task(id="x", severity="minor", title="X")
    first, count, raised = od.recurrence_text(text, "2026-10-19", 2, "proposed")
    assert count == 1 and not raised and "> Seen again on 2026-10-19" in first
    assert od.recurrence_text(first, "2026-10-19", 2, "proposed") is None, "one pass, one line"
    second, count, raised = od.recurrence_text(first, "2026-10-20", 2, "proposed")
    assert count == 2 and raised and "severity: major" in second
    closed, _c, raised = od.recurrence_text(text, "2026-10-19", 1, "closed")
    assert not raised and "severity: minor" in closed and "after it was closed" in closed


def test_a_draft_older_than_seven_days_is_named_once(tmp_path):
    root = make_repo(tmp_path)
    index = od.read_index(str(root), time.time())
    now = time.mktime(time.strptime("2026-10-19", "%Y-%m-%d"))
    assert [i for i, _a in index.aged(now, set())] == [PROPOSED]
    assert index.aged(now, {PROPOSED}) == []
    assert index.aged(time.mktime(time.strptime("2026-10-12", "%Y-%m-%d")), set()) == [], "two days old is not waiting yet"


# ---------------------------------------------------------------- the whole pass, over a throwaway repository


FINDING = {"title": "Lane x stopped answering on the shared head", "same_as": "", "severity": "major",
           "why": "The digest shows it.", "evidence": ["lane x dead 15 min"], "acceptance": "Lane x answers again."}


class Pass:
    """`rig-overseer` loaded against a throwaway repo, its model answering with `findings`."""

    def __init__(self, tmp_path, monkeypatch):
        self.root = make_repo(tmp_path)
        self.module = conftest._load_module_from_path(
            SCRIPT, "rig_overseer", {"LITELLM_URL": "http://127.0.0.1:9", "RIG_ROOT": str(self.root),
                                     "PROJECTS_ROOT": str(tmp_path / "projects"), "PANEL_URL": "http://127.0.0.1:9"})
        m = self.module
        m.STATE_DIR = str(tmp_path / "state")
        m.STATE = os.path.join(m.STATE_DIR, "state.json")
        m.KEY_FILE = os.path.join(m.STATE_DIR, "key")
        m.room_keys = None
        monkeypatch.setattr(m, "panel", lambda path: None)
        monkeypatch.setattr(m, "key_value", lambda mint_if_missing=True: "k")
        self.reports, self.prompts, self.findings = [], [], []
        monkeypatch.setattr(m, "tell", lambda text, log, send=True: self.reports.append(text) or [])

        def fake_http(url, body=None, headers=None, method=None, timeout=90):
            self.prompts.append(body["messages"][0]["content"])
            text = "PART 1\n- calm\n```json\n%s\n```" % json.dumps(self.findings)
            return 200, json.dumps({"choices": [{"message": {"content": text}}], "usage": {}, "model": "m"})

        monkeypatch.setattr(m, "http", fake_http)

    def run(self, *argv):
        assert self.module.main(list(argv)) == 0
        return self.reports[-1]

    def branch_files(self):
        if not git(self.root, "branch", "--list", "overseer-drafts").strip():
            return []
        return git(self.root, "ls-tree", "-r", "--name-only", "overseer-drafts", "docs/TASKS/proposed/").split()


def test_two_passes_over_the_same_digest_leave_one_committed_draft_and_no_untracked_file(tmp_path, monkeypatch):
    p = Pass(tmp_path, monkeypatch)
    p.findings = [FINDING]
    first = p.run()
    assert "DRAFTS COMMITTED" in first and "overseer-drafts" in first
    assert git(p.root, "status", "--porcelain").strip() == "", "no untracked overseer file in the checkout"
    assert not [n for n in os.listdir(p.root / "docs/TASKS/proposed") if "shared-head" in n]
    after_first = git(p.root, "rev-parse", "overseer-drafts").strip()
    assert [f for f in p.branch_files() if "stopped-answering-on-the-shared-head" in f], "the draft is in git"
    p.run()                                                                         # the same day: the cached answer, no second request
    assert len(p.prompts) == 1
    assert git(p.root, "rev-parse", "overseer-drafts").strip() == after_first, "no second commit, no second file"
    p.run("--force")                                                                # even a second request naming it again
    assert git(p.root, "rev-parse", "overseer-drafts").strip() == after_first
    assert git(p.root, "status", "--porcelain").strip() == ""


def test_the_prompt_carries_the_closed_ids_and_why_they_were_closed(tmp_path, monkeypatch):
    p = Pass(tmp_path, monkeypatch)
    p.run()
    prompt = p.prompts[0]
    assert "%s | rejected: by design: the lane shares one probe" % REJECTED in prompt
    assert "%s | done: fixed by abc123" % DONE in prompt
    assert "CLOSED in the last 30 days" in prompt and OPEN in prompt


def test_a_finding_that_restates_a_closed_task_becomes_a_recurrence_line_on_it_not_a_new_draft(tmp_path, monkeypatch):
    p = Pass(tmp_path, monkeypatch)
    restated = dict(FINDING, title="The review lane has no probe of its own", same_as=REJECTED)
    p.findings = [restated]
    report = p.run()
    assert "recurrence on %s (rejected)" % REJECTED in report
    assert not [f for f in p.branch_files() if "no-probe" in f]
    text = git(p.root, "show", "overseer-drafts:docs/TASKS/rejected/%s.md" % REJECTED)
    assert text.count("> Seen again on") == 1 and "after it was closed" in text
    tip = git(p.root, "rev-parse", "overseer-drafts").strip()
    p.run("--force")
    assert git(p.root, "rev-parse", "overseer-drafts").strip() == tip, "a second pass the same day adds no second line"


def test_the_slug_of_a_title_finds_a_closed_overseer_task_even_when_the_pass_forgets_same_as(tmp_path, monkeypatch):
    p = Pass(tmp_path, monkeypatch)
    p.findings = [dict(FINDING, title="Shared probe looks missing", same_as="")]
    report = p.run()
    assert "recurrence on %s" % REJECTED in report
    assert not [f for f in p.branch_files() if f.endswith("shared-probe-looks-missing.md") and "2026-10-19" in f]


def test_a_finding_that_restates_a_queued_task_writes_nothing(tmp_path, monkeypatch):
    p = Pass(tmp_path, monkeypatch)
    p.findings = [dict(FINDING, same_as=OPEN)]
    report = p.run()
    assert "already queued: %s" % OPEN in report
    assert git(p.root, "branch", "--list", "overseer-drafts").strip() == "", "not even a branch: a room dispatches from that file"


def test_no_draft_is_written_when_the_index_cannot_be_read(tmp_path, monkeypatch):
    p = Pass(tmp_path, monkeypatch)
    p.findings = [FINDING]
    p.module.RIG = str(tmp_path / "not-a-repo")
    (tmp_path / "not-a-repo").mkdir()
    report = p.run()
    assert "no drafts" in report
    assert not (tmp_path / "not-a-repo" / "docs").exists(), "the old behaviour wrote a loose file here"


def test_an_undecided_draft_is_reported_once_with_its_age(tmp_path, monkeypatch):
    p = Pass(tmp_path, monkeypatch)
    first = p.run()
    assert "WAITING 7 DAYS OR MORE" in first and PROPOSED in first
    assert "WAITING 7 DAYS OR MORE" not in p.run("--force"), "named once"
