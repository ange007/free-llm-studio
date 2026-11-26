"""Task files committed around the door are checked here (2026-11-26).

The door (`POST /api/dash/add-task`, rig-ops `task_propose`) runs `rigcore.common.taskready` on a task before it is written; a task file committed by
hand never meets it, and was found out only when `task_check` refused it later (a check no runner takes, a new file missing from `new_files`, host paths,
a scratch path, evidence that is not there). This ratchet runs the same function, offline, over every `docs/TASKS/proposed/*.md` of this repo:

* a task file is ready, or its id is in `tests/proposed-tasks-not-ready.json` with the codes it is refused for today;
* the baseline may shrink, never grow: a new task file that is not ready, or a listed one with a refusal the baseline does not hold (a code, or one more
  of the same code), fails; a listed task that is ready now, or refused for fewer reasons, fails until the baseline says so (`--write` below).
* a task listed whose file is gone (moved to the queue or done) is not asked about.

Offline, never a live host: the measurability rule (`check_unmeasurable`) is the planner's own (`checkplan.plan_check`, packs read from this checkout's
`devtools-stacks/app-host-scripts/toolchains`) with no `runner_facts` - the part of the rule that needs a host (`runner_absent`) is not asked, and the
project's kind is not read from the app host's published shapes. Notes (`needs_split`) never refuse and are not recorded.

Shrink the baseline after fixing tasks: `python3 tests/test_proposed_tasks_are_ready_2026_11_26.py --write` (a python with tomllib, 3.11+; it only ever
removes what is fixed, and records the whole state only when the baseline is empty).
"""
import collections
import glob
import importlib
import json
import os
import sys

import conftest

BASELINE = os.path.join(conftest.REPO_ROOT, "tests", "proposed-tasks-not-ready.json")
PROPOSED = os.path.join(conftest.REPO_ROOT, "docs", "TASKS", "proposed")


def refused_codes(root=None):
    """`{task id: {refusal code: how many}}` for every proposed task file of the checkout at `root` that `taskready` refuses; ready ones are absent."""
    root = root or conftest.REPO_ROOT
    taskready = importlib.import_module("rigcore.common.taskready")
    tree = taskready.project_tree(root)
    out = {}
    for path in sorted(glob.glob(os.path.join(root, "docs", "TASKS", "proposed", "*.md"))):
        if os.path.basename(path) == "README.md":
            continue
        with open(path, encoding="utf-8") as handle:
            found = taskready.refusals(taskready.check_ready_text(root, handle.read(), tree=tree))
        if found:
            out[os.path.basename(path)[:-3]] = dict(sorted(collections.Counter(item["code"] for item in found).items()))
    return out


def _offline(monkeypatch):
    conftest._reassert_rigcore_path_priority()
    projectkind = importlib.import_module("rigcore.common.projectkind")
    monkeypatch.setattr(projectkind, "published_kinds", lambda path=None: {})
    monkeypatch.setenv("RIG_TOOLCHAINS", os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "toolchains"))


def _baseline():
    with open(BASELINE, encoding="utf-8") as handle:
        return json.load(handle).get("not_ready", {})


def _report(rows):
    return "\n".join("  %s: %s" % (name, ", ".join("%s x%d" % pair for pair in sorted(codes.items()))) for name, codes in sorted(rows.items()))


def test_every_proposed_task_is_ready_or_in_the_baseline_and_none_got_worse(monkeypatch):
    _offline(monkeypatch)
    base, now = _baseline(), refused_codes()
    worse = {}
    for task, codes in now.items():
        extra = collections.Counter(codes) - collections.Counter(base.get(task, {}))
        if extra:
            worse[task] = extra
    assert not worse, ("a proposed task file is not ready (the one check of `rigcore.common.taskready`, the door's and `task_check`'s): fix the file, or file it through "
                       "`rig-ops task_propose` (dry_run first). Never add it to tests/proposed-tasks-not-ready.json.\n" + _report(worse))


def test_the_baseline_holds_only_what_is_still_not_ready(monkeypatch):
    _offline(monkeypatch)
    base, now = _baseline(), refused_codes()
    stale = {}
    for task, codes in base.items():
        if not os.path.exists(os.path.join(PROPOSED, task + ".md")):
            continue                                         # moved to the queue or done: nothing to ask
        gone = collections.Counter(codes) - collections.Counter(now.get(task, {}))
        if gone:
            stale[task] = gone
    assert not stale, ("the baseline lists reasons a task no longer has: shrink it (`python3 tests/test_proposed_tasks_are_ready_2026_11_26.py --write`).\n"
                       + _report(stale))


def test_the_baseline_is_sorted_json_of_code_counts():
    with open(BASELINE, encoding="utf-8") as handle:
        data = json.load(handle)
    assert list(data) == ["comment", "not_ready"] and list(data["not_ready"]) == sorted(data["not_ready"])
    assert all(isinstance(codes, dict) and codes and all(isinstance(n, int) and n > 0 for n in codes.values()) for codes in data["not_ready"].values())


if __name__ == "__main__" and "--write" in sys.argv[1:]:
    class _Patch:
        @staticmethod
        def setattr(target, name, value):
            setattr(target, name, value)

        @staticmethod
        def setenv(name, value):
            os.environ[name] = value
    _offline(_Patch)
    rows = refused_codes()
    old = _baseline() if os.path.exists(BASELINE) else {}
    if old:                                                     # a write only ever shrinks: a reason the baseline lacks is a task to fix, not to record
        rows = {task: dict(collections.Counter(rows.get(task, {})) & collections.Counter(codes)) for task, codes in old.items()}
        rows = {task: codes for task, codes in rows.items() if codes}
    with open(BASELINE, "w", encoding="utf-8", newline="\n") as handle:
        json.dump({"comment": "Proposed task files that taskready refuses today (tests/test_proposed_tasks_are_ready_2026_11_26.py): a ratchet, it may shrink, never grow.",
                   "not_ready": dict(sorted(rows.items()))}, handle, indent=1, ensure_ascii=False)
        handle.write("\n")
    print("%d proposed task files not ready" % len(rows))
