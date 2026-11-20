"""vbb-10 waited 4 days for a merge nothing would do and nothing said why (owner review of 2026-11-20/21).

Measured on CT 109: room c05e2ddb (ESLint 9: package.json + package-lock.json + eslint-suppressions.json), green, review `ok` twice, `merge_ok` True, the project on
auto-merge. Every pass ran `automerge_conditions` (condition_runs=1, acted=0) and the diff check answered "touched forbidden paths: package-lock.json"; the standing
refusal was on the record (`automerge_blocked`, since 16:14 UTC) and in the owner's card, the dispatcher said "waits for the owner's merge", and no notice was raised.
1. A lock file changed with the manifest beside it is one reviewed change: it does not stop auto-merge. A lone lock file and the other denied paths still do.
2. A branch mergeable for `automerge.unacted_notice_h` hours with no schedule raises ONE notice, with the reason.
"""
import importlib

import conftest  # noqa: F401
from rigcore.merge import policy

H = 3600.0


def test_a_lock_file_travels_with_its_manifest_only():
    touched = {"p/package.json", "p/package-lock.json", "p/src/a.ts"}
    assert policy.lockfile_travels_with_manifest("p/package-lock.json", touched)
    assert not policy.lockfile_travels_with_manifest("p/package-lock.json", {"p/package-lock.json"}), "a lone lock file is a drift nobody asked for"
    assert not policy.lockfile_travels_with_manifest("p/package-lock.json", {"p/other/package.json", "p/package-lock.json"}), "the manifest beside it, not any"
    assert policy.lockfile_travels_with_manifest("composer.lock", {"composer.json", "composer.lock"}), "a project root"
    assert not policy.lockfile_travels_with_manifest("p/db/migrations/001.sql", {"p/package.json"}), "not a lock file"


def _diff(monkeypatch, names, setting=True):
    out = "".join("1\t0\t%s\n" % n for n in names)
    monkeypatch.setattr(policy._canvas, "oh_post", lambda *a, **k: {"stdout": out})
    monkeypatch.setattr(policy._git, "base_branch_cmd", lambda root: "")
    monkeypatch.setattr(policy, "_lockfile_with_manifest_allowed", lambda: setting)
    monkeypatch.setattr(policy, "automerge_runaway_cap", lambda projects: (200, 5000))


def test_the_diff_check_lets_the_lock_file_through_with_its_manifest(monkeypatch):
    _diff(monkeypatch, ["package.json", "package-lock.json", "eslint-suppressions.json"])
    ok, why = policy.automerge_diff_check(["components/p"], "task/x")
    assert ok, why        # the 11000 generated lines of the lock file do not count toward the runaway cap (5000)


def test_the_diff_check_still_denies_a_lone_lock_file_a_migration_and_the_setting_off(monkeypatch):
    _diff(monkeypatch, ["package-lock.json"])
    ok, why = policy.automerge_diff_check(["components/p"], "task/x")
    assert not ok and "package-lock.json" in why
    _diff(monkeypatch, ["package.json", "package-lock.json", "db/migrations/001.sql"])
    ok, why = policy.automerge_diff_check(["components/p"], "task/x")
    assert not ok and "migrations" in why and "package-lock.json" not in why
    _diff(monkeypatch, ["package.json", "package-lock.json"], setting=False)
    ok, why = policy.automerge_diff_check(["components/p"], "task/x")
    assert not ok and "package-lock.json" in why, "the owner's off: the old rule"


def _decide(monkeypatch, store):
    decide = importlib.import_module("rigcore.decide")
    monkeypatch.setattr(decide._settings, "get", lambda key, project=None: 4 if key == "automerge.unacted_notice_h" else None)

    def update(cid, fn, light=False):
        base = store.get(cid) or {}
        done = fn(base)
        store[cid] = base if done is None else done
        return store[cid]
    monkeypatch.setattr(decide._records, "update_goal", update)
    said = []
    monkeypatch.setattr(decide._notify, "say_conv", lambda cid, text, keyboard=None: said.append((cid, text)))
    monkeypatch.setattr(decide, "automerge_why_not", lambda projects, task=None: "")
    return decide, said


def _row(**extra):
    row = {"branch": "task/x", "merge_ok": True, "merge_inputs": "abc", "review_verdict": "ok", "task": "t-1",
           "automerge_blocked": {"key": "h:ok", "why": "touched forbidden paths: package-lock.json", "at": 1.0}}
    row.update(extra)
    return row


def test_one_notice_with_the_reason_after_the_hours_and_not_every_pass(monkeypatch):
    store = {}
    decide, said = _decide(monkeypatch, store)
    row = _row()
    item = ("cid-1", row, ["p"], "task/x", "vbb-10")
    assert decide.automerge_unacted_notice([item], now=0.0) == 0 and store["cid-1"][decide.MERGEABLE_SINCE]["at"] == 0.0, "the clock starts"
    item = ("cid-1", dict(row, **store["cid-1"]), ["p"], "task/x", "vbb-10")
    assert decide.automerge_unacted_notice([item], now=3.9 * H) == 0 and not said
    assert decide.automerge_unacted_notice([item], now=4.1 * H) == 1
    assert len(said) == 1 and "package-lock.json" in said[0][1] and "vbb-10" in said[0][1]
    item = ("cid-1", dict(row, **store["cid-1"]), ["p"], "task/x", "vbb-10")
    assert decide.automerge_unacted_notice([item], now=9 * H) == 0 and len(said) == 1, "once per head, not once per pass"
    moved = dict(row, merge_inputs="def", **{k: v for k, v in store["cid-1"].items() if k != "merge_inputs"})
    assert decide.automerge_unacted_notice([("cid-1", moved, ["p"], "task/x", "vbb-10")], now=10 * H) == 0, "a new head restarts the clock"


def test_a_scheduled_or_not_mergeable_row_is_not_told_about(monkeypatch):
    store = {}
    decide, said = _decide(monkeypatch, store)
    scheduled = _row(automerge_at=1e12, automerge_stopped=False, mergeable_since={"key": "task/x|abc", "at": 0.0})
    assert decide.automerge_unacted_notice([("c1", scheduled, ["p"], "task/x", "t")], now=50 * H) == 0
    closed = _row(merge_ok=False, mergeable_since={"key": "task/x|abc", "at": 0.0})
    assert decide.automerge_unacted_notice([("c2", closed, ["p"], "task/x", "t")], now=50 * H) == 0 and not said
    assert decide.MERGEABLE_SINCE not in store["c2"], "the clock is dropped when the row stops being mergeable"


def test_the_pass_calls_it_and_the_settings_are_registered():
    import os
    text = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks/rig-core/rigcore/decide.py"), encoding="utf-8").read()
    assert "automerge_unacted_notice(all_rows)" in text
    import rigcore.common.settings as settings
    assert settings.BY_KEY["automerge.lockfile_with_manifest"].default is True
    assert settings.BY_KEY["automerge.unacted_notice_h"].default == 4
