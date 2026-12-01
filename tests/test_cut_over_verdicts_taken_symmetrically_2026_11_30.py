"""The cut-over's one moved verdict, taken symmetrically.

`rigcore.onbase.dispatch_verdict` caches one base run per `(project, base head, command, class)`, keyed on the base head the
checkout stands on when the record is written and read. A cut-over's own base commit (`tasks leave the branch`, the runbook's
step 7) moves that head. So a `verdicts` map read with the old head still warm in the cache and a map read under the new head
are not the same measurement: a cached `red` holds its task (`check_base_unrunnable`), while a cache miss with a dry pass
(`run` False - no ServerKit run is asked, `eligibility.check_on_base` passes `run=live` to the dispatcher) holds nothing.

Measured 2026-11-30 in the first window on the pilot project: 26 tasks compared before and after the cutover, 25 identical
and ONE moved for exactly this reason - a warm record under the old head against a cold key under the new one - while the only
thing the two passes disagreed about was the base head the cutover's index-only commit moved. The check itself did not change:
the cutover touches no file the check reads, and a bare suite (`npm run lint`) names no test, so its class is `regression` on
both heads.

The fix is a method, not a product change: take both maps at the same temperature. Both cold (a fresh, empty cache, `run=False`,
no ServerKit run, nothing written) or both fresh (a fresh, empty cache, `run=True`, the one base run asked once per head) - and
record the base head each map was taken at, never carrying a record measured under one head under another. Exact equality on
the normalized verdicts is kept. This test reproduces all of that offline (real git, and the runner boundary mocked the same way
the rest of `test_check_measurable_before_dispatch.py` does it):

* the cutover moves the base head, not the check's inputs (its class and measurability are the same on both heads);
* two cold dry snapshots, and two fresh snapshots of the one base check, agree exactly on both heads;
* the warm-old-vs-cold-new combination - the window's one moved verdict - is the one pair that must not be compared.
"""
import json
import subprocess

import conftest  # noqa: F401  (puts this checkout's rigcore first on sys.path)
import test_check_measurable_before_dispatch as measurable  # noqa: E402 - the dispatch guard's own fixtures (its runner mock, its verdict call)

PROJECT = "demo-app"                 # not under components/ or libs/: an `application`, whose sk-run verb allow-list is open
TASK_ID = "demo-1"
TASK = ("---\nid: %s\nproject: %s\nseverity: minor\nfiles: src/a.js\ncheck: npm run lint\ngenerated_by: split\n"
        "acceptance: \"the check passes\"\n---\n\n# %s\n" % (TASK_ID, PROJECT, TASK_ID))
# the measured runner answer of the window's one task, as the dispatcher recorded it: a call that cannot run, nothing reported
CANNOT_START = {"exit_code": 127, "output": ""}


def sh(root, *args):
    done = subprocess.run(("git", "-c", "safe.directory=*", "-C", str(root)) + args, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, "git %s: %s" % (" ".join(args), done.stderr)
    return done.stdout.strip()


def _heads(tmp_path):
    """One fixture repository at the OLD head and, one commit later, at the CUTOVER head the door makes: the same task file,
    `git rm --cached`'d out of the index and the tasks directory ignored, the files kept on disk as the store's copy (the
    runbook's step 7)."""
    root = tmp_path / "projects" / PROJECT
    (root / "docs" / "TASKS").mkdir(parents=True)
    (root / "src").mkdir(parents=True)
    measurable._write(root, "package.json", json.dumps({"name": PROJECT, "scripts": {"lint": "eslint ."}}))
    measurable._write(root, "src/a.js", "// a\n")
    measurable._write(root, "docs/TASKS/%s.md" % TASK_ID, TASK)
    measurable._write(root, ".gitignore", "other/\n")
    for args in (["init", "-q", "-b", "main"], ["config", "user.email", "t@t"], ["config", "user.name", "t"],
                 ["add", "-A"], ["commit", "-qm", "base"]):
        sh(root, *args)
    old = sh(root, "rev-parse", "HEAD")
    # the cutover's index-only commit, exactly the door's shape
    sh(root, "rm", "-r", "-q", "--cached", "docs/TASKS")
    measurable._write(root, ".gitignore", "other/\n/docs/TASKS/\n")
    sh(root, "add", "-A")
    sh(root, "commit", "-qm", "tasks leave the branch")
    cut = sh(root, "rev-parse", "HEAD")
    assert old != cut, "the cutover's own commit must move the base head"
    return root, old, cut


def _checkout(root, head):
    sh(root, "checkout", "-q", head)


def _snap(mods, root, text, cache, run, sk=None):
    """One `dispatch_verdict` answer, the way the dispatcher asks it (its cache dict, a dry pass or a live one)."""
    _measure, onbase, _plan = mods
    code, why, mark = measurable._verdict(onbase, sk or measurable._Sk(*(([CANNOT_START]) if run else [])), PROJECT, str(root),
                                          text, cache, run)
    return code, why, mark


def _tracked(root):
    return set(sh(root, "ls-files", "docs/TASKS").split())


def test_the_cut_over_moves_the_head_not_the_check_inputs(tmp_path):
    measure, _onbase, plan = measurable._mods()
    root, old, cut = _heads(tmp_path)
    # the check's inputs: what class a bare suite must do on the base, and whether the line can be measured at all
    for head in (old, cut):
        _checkout(root, head)
        have = _tracked(root) | {"src/a.js", "package.json", ".gitignore"}
        files = plan.file_list(plan.field(TASK, "files"))
        assert measure.base_class("npm run lint", files, lambda p: p in have) == "regression", head
        assert measure.unmeasurable("npm run lint", PROJECT, measure.runner_facts(str(root))) is None, head
    # what the cutover did to the index: the task file leaves it. Its disk copy is the store's (the door's `sync` lays it
    # down after the commit, and the runbook's step 7 keeps it out of the branch), so this fixture writes it back the way
    # `sync` would; the byte-identical content is what matters, never a second copy of the task.
    _checkout(root, old)
    assert "docs/TASKS/%s.md" % TASK_ID in _tracked(root)
    _checkout(root, cut)
    assert "docs/TASKS/%s.md" % TASK_ID not in _tracked(root)
    measurable._write(root, "docs/TASKS/%s.md" % TASK_ID, TASK)          # the store's copy, laid down after the cutover
    assert (root / "docs" / "TASKS" / ("%s.md" % TASK_ID)).read_text(encoding="utf-8") == TASK, "the store's copy stays byte for byte"


def test_two_cold_dry_snapshots_agree_and_ask_no_runner(tmp_path):
    mods = measurable._mods()
    root, old, cut = _heads(tmp_path)
    sk, results = measurable._Sk(), {}
    for name, head in (("old", old), ("cut", cut)):
        _checkout(root, head)
        cache = {}
        results[name] = _snap(mods, root, TASK, cache, run=False, sk=sk)
        assert cache == {}, "a dry pass neither writes its own cache nor the live one: nothing is measured"
    assert results["old"] == results["cut"], "the same task, two cold dry snapshots, must not differ"
    assert results["old"] == ("", "", "regression")
    assert sk.calls == [], "a dry snapshot asks no ServerKit run"


def test_two_fresh_snapshots_of_the_measured_check_agree_on_both_heads(tmp_path):
    mods = measurable._mods()
    root, old, cut = _heads(tmp_path)
    records, verdicts = {}, {}
    for name, head in (("old", old), ("cut", cut)):
        _checkout(root, head)
        cache, sk = {}, measurable._Sk(CANNOT_START)
        verdicts[name] = _snap(mods, root, TASK, cache, run=True, sk=sk)
        records[name] = cache
        assert len(sk.calls) == 1 and sk.calls[0][0] == "run_npm_script", (name, sk.calls)
    # the one base check asked once per head, equivalently: the same verdict and the same recorded line on both
    assert verdicts["old"] == verdicts["cut"], "fresh on both heads, the check must not disagree"
    assert verdicts["old"][0] == "check_base_unrunnable", "a red base holds the bare suite - on both heads alike"
    assert len(records["old"]) == len(records["cut"]) == 1
    a, b = list(records["old"].values())[0], list(records["cut"].values())[0]
    assert a["state"] == b["state"] == "red", (a, b)
    assert a["line"] == b["line"] and "127" in a["line"], (a, b)
    assert list(records["old"]) != list(records["cut"]), "each record is keyed on its own base head"


def test_a_warm_record_under_the_old_head_against_a_cold_new_key_is_the_mismatch(tmp_path):
    mods = measurable._mods()
    root, old, cut = _heads(tmp_path)
    # the window's one moved verdict, exactly: the dispatcher carried the old head's measured `red` (a call that could not
    # run, 127, nothing reported), and the new head's key had no record, so a dry pass held the old one and let the new one go
    _checkout(root, old)
    old_cache = {}
    sk = measurable._Sk(CANNOT_START)
    assert _snap(mods, root, TASK, old_cache, run=True, sk=sk)[0] == "check_base_unrunnable", "a red base holds the bare suite"
    warm_old = _snap(mods, root, TASK, old_cache, run=False)[0]
    assert warm_old == "check_base_unrunnable", "the old head, read again dry, keeps its warm record"
    _checkout(root, cut)
    cold_cut = _snap(mods, root, TASK, {}, run=False)[0]
    assert cold_cut == "" and warm_old != cold_cut, "the window's before/after pair, reproduced: this is the one pair that must not be compared"