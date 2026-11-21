"""A brief names only what the room can run (rig-prompts-2026-11-09, items 1 and 2).

2026-11-09: room dc51da04's brief told it `git checkout 794077f1 -- <spec>`, which the git-writes hook refuses (4 refusals, the room kept trying);
room 6088833b's steps named the worktree of the retired room ff6e291b, so every ServerKit call answered `DENIED: room retired`. The task file stays as
it is; the brief (first message, heir and fix-round task block alike) says the same thing in a form the room can run (`prompts.runnable_text`).
"""
import rigcore.common.prompts as prompts

OWN = "22514e8d"


def test_a_restore_from_a_commit_becomes_git_show_per_path():
    got = prompts.runnable_text("Run `git checkout 794077f1 -- packages/pie/e2e/flow.spec.ts` and read it.")
    assert got == "Run `git show 794077f1:packages/pie/e2e/flow.spec.ts > packages/pie/e2e/flow.spec.ts` and read it."
    two = prompts.runnable_text("git checkout HEAD~1 -- src/a.ts src/b.vue, then compare")
    assert two == "git show HEAD~1:src/a.ts > src/a.ts && git show HEAD~1:src/b.vue > src/b.vue, then compare"
    assert prompts.runnable_text("git restore --source=abc1234 -- README.md") == "git show abc1234:README.md > README.md"
    assert prompts.runnable_text("git restore --source abc1234 src/x.ts") == "git show abc1234:src/x.ts > src/x.ts"


def test_words_after_the_paths_and_other_git_lines_are_left_alone():
    text = "git checkout 794077f1 -- src/a.spec.ts and run it."
    assert prompts.runnable_text(text) == "git show 794077f1:src/a.spec.ts > src/a.spec.ts and run it."
    for keep in ("git show 794077f1:src/a.ts", "git log --oneline -3", "git diff main -- src/a.ts", "check out the panel", "git checkout -- src/a.ts"):
        assert prompts.runnable_text(keep) == keep, keep


def test_a_worktree_key_that_is_not_the_rooms_own_becomes_its_own():
    step = 'Call run_unit_spec(app="pie-js", spec="src/a.spec.ts", worktree="ff6e291b") and sk-run unit pie-js --in=ff6e291b'
    got = prompts.runnable_text(step, OWN)
    assert 'worktree="%s"' % OWN in got and "--in=%s" % OWN in got and "ff6e291b" not in got
    assert prompts.runnable_text(step, "") == step, "no own key known: nothing is guessed"
    assert prompts.runnable_text("commit ff6e291b fixed it", OWN) == "commit ff6e291b fixed it", "a bare sha is not a worktree key"


def test_worker_steps_and_the_task_block_carry_the_runnable_form():
    steps = prompts.worker_steps(["git checkout 794077f1 -- src/a.ts", 'run_e2e(worktree="ff6e291b")'], worktree=OWN)
    assert "git show 794077f1:src/a.ts > src/a.ts" in steps and 'run_e2e(worktree="%s")' % OWN in steps
    assert steps[0] == prompts.WORKER_STEPS_FIRST and steps[-1] == prompts.WORKER_STEPS_LAST
    block = prompts.task_block({"task": "t-1", "title": "T", "check": "", "acceptance": "a", "worktree": OWN,
                                "steps": ["git checkout 794077f1 -- src/a.ts"]})
    assert "git show 794077f1:src/a.ts > src/a.ts" in block and "git checkout" not in block


def test_flags_directories_prohibitions_suffixes_and_other_lines_are_never_rewritten():
    for keep in ("git checkout -f -- src/a.ts",                 # a flag is no ref: `git show -f:src/a.ts > src/a.ts` would empty the file
                 "git checkout --ours -- src/a.ts", "git checkout --theirs -- src/a.ts",
                 "git checkout abc1234 -- src/components",       # a directory: `git show ... >` cannot write it
                 "Do not run `git checkout abc1234 -- src/a.ts`.",
                 "never git checkout abc1234 -- src/a.ts",
                 "git checkout abc1234 -- src/a.ts:12",          # a line suffix is not a path
                 "git checkout abc1234 -- src/*.ts"):
        assert prompts.runnable_text(keep) == keep, keep


def test_a_path_on_the_next_line_is_not_taken_in():
    text = "git checkout abc1234 -- src/a.ts\nsrc/b.ts is next"
    assert prompts.runnable_text(text) == "git show abc1234:src/a.ts > src/a.ts\nsrc/b.ts is next"


def test_a_successors_block_rewrites_a_foreign_key_into_the_slot_the_dispatcher_fills():
    block = prompts.task_block({"task": "t-1", "title": "T", "check": "", "acceptance": "a", "worktree": prompts.WORKTREE_SLOT,
                                "steps": ['run_e2e(app="pie-js", worktree="ff6e291b")']})
    assert 'worktree="%s"' % prompts.WORKTREE_SLOT in block and "ff6e291b" not in block
