"""F5 (docs/plans/PLAN-fl-orchestrate-integration.md): the gateway's watcher for the panel's plan ask -
`lane-plan-ask` turns a fresh, unseen plan-ask.json (carried by litellm-usage-push) into the one
`gateway_store.request_plan` call, and nothing else. One test per safety property: no ask, nothing to do;
a fresh unseen id asks the planner once; the same ask repeated (the carry re-pushes the same file) never
asks twice; a stale ask (past its validity) never runs; a document that is not a plan ask is neither run
nor marked seen; the plan run's exit code and output are recorded in the seen state (a failed run is data,
the tool still exits 0); a plan run that overruns its budget is recorded as a timeout, not a crash; --check
says and does nothing. The installer: it writes exactly its three new files under a test root, is idempotent,
and rolls them back."""
import copy
import json
import os
import subprocess
import sys

import conftest

TOOL = conftest.RIG_GATEWAY_DIR + "/lane-plan-ask"
INSTALLER = conftest.REPO_ROOT + "/rig/lane-plan-ask-gateway.py"

NOW = 1_797_000_000.0


def ask_doc(id="ab12cd34ef56ab78", written=None, version=1):
    return {"version": version, "id": id, "written": NOW - 600 if written is None else written,
            "reason": "rig-autodispatch: 1 deployment(s) held across 2 plan interval(s) - a plan run between the scheduled ones",
            "evidence": {"snapshot_written": NOW - 900,
                         "holds": [{"alias": "alias-a", "model": "m1", "provider": "prov", "kind": "held",
                                    "until": NOW + 7200, "why": "a 429 held it"}]}}


class FakeGatewayStore:
    """The real read/update against tmp files (the shape gateway_store gives), request_plan recorded."""

    def __init__(self, plan_rc=0, raise_plan=None):
        self.plan_calls = []
        self.plan_rc = plan_rc
        self.raise_plan = raise_plan

    def read_json(self, where, default=None, **kw):
        try:
            with open(where, encoding="utf-8") as fh:
                return json.load(fh)
        except (FileNotFoundError, ValueError):
            return default

    def update_json(self, where, mutate, default=None, **kw):
        data = self.read_json(where, default if default is not None else {})
        replacement = mutate(copy.deepcopy(data))
        if replacement is not None:
            data = replacement
        with open(where, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        return True

    def request_plan(self, **kw):
        self.plan_calls.append(kw)
        if self.raise_plan is not None:
            raise self.raise_plan
        return subprocess.CompletedProcess(["model-plan"], self.plan_rc, "plan output line", "")


def _load(tmp_path, monkeypatch, ask=None, store=None):
    store = store or FakeGatewayStore()
    monkeypatch.setitem(sys.modules, "gateway_store", store)
    monkeypatch.setattr(sys, "argv", ["lane-plan-ask"])          # main() would otherwise parse pytest's flags
    mod = conftest._load_module_from_path(TOOL, "lane_plan_ask", {
        "LANE_PLAN_ASK_FILE": str(tmp_path / "plan-ask.json"),
        "LANE_PLAN_ASK_SEEN": str(tmp_path / "seen.json"),
    })
    if ask is not None:
        (tmp_path / "plan-ask.json").write_text(json.dumps(ask), encoding="utf-8")
    return mod, store


def _seen(tmp_path):
    with open(tmp_path / "seen.json", encoding="utf-8") as fh:
        return json.load(fh)


def test_no_ask_file_is_nothing_to_do(tmp_path, monkeypatch, capsys):
    mod, store = _load(tmp_path, monkeypatch)
    assert mod.main(now=NOW) == 0
    assert store.plan_calls == []
    assert "nothing to do" in capsys.readouterr().out


def test_a_fresh_unseen_ask_asks_the_planner_once_and_records_the_run(tmp_path, monkeypatch, capsys):
    mod, store = _load(tmp_path, monkeypatch, ask=ask_doc())
    assert mod.main(now=NOW) == 0
    assert store.plan_calls == [{"timeout": 1800}]
    state = _seen(tmp_path)
    assert state["seen"]["ab12cd34ef56ab78"]["rc"] == 0
    assert state["last"]["id"] == "ab12cd34ef56ab78"
    assert "plan output line" in state["last"]["out"]
    assert "asking the planner" in capsys.readouterr().out


def test_the_same_ask_repeated_does_not_ask_twice(tmp_path, monkeypatch):
    mod, store = _load(tmp_path, monkeypatch, ask=ask_doc())
    assert mod.main(now=NOW) == 0
    # the next timer tick: the carry has re-pushed the same file (same id)
    assert mod.main(now=NOW + 600) == 0
    assert len(store.plan_calls) == 1
    with open(tmp_path / "plan-ask.json", encoding="utf-8") as fh:
        assert json.load(fh) == ask_doc()                      # the tool does not consume or rewrite the ask


def test_a_stale_ask_never_runs(tmp_path, monkeypatch, capsys):
    stale = NOW - 14401                                        # one second past the 4 h validity
    mod, store = _load(tmp_path, monkeypatch, ask=ask_doc(written=stale))
    assert mod.main(now=NOW) == 0
    assert store.plan_calls == []
    assert "stale re-plan" in capsys.readouterr().out
    assert not (tmp_path / "seen.json").exists()               # a stale ask is not even marked seen


def test_a_document_that_is_not_a_plan_ask_is_not_run_and_not_marked_seen(tmp_path, monkeypatch, capsys):
    for bad in (ask_doc(version=2), {"version": 1, "written": NOW - 600}):
        for name in ("plan-ask.json", "seen.json"):
            (tmp_path / name).unlink(missing_ok=True)
        mod, store = _load(tmp_path, monkeypatch, ask=bad)
        assert mod.main(now=NOW) == 0
        assert store.plan_calls == []
        assert "not a plan ask" in capsys.readouterr().out
        assert not (tmp_path / "seen.json").exists()


def test_a_failed_plan_run_is_recorded_and_the_tool_still_exits_zero(tmp_path, monkeypatch):
    mod, store = _load(tmp_path, monkeypatch, ask=ask_doc(), store=FakeGatewayStore(plan_rc=3))
    assert mod.main(now=NOW) == 0
    assert _seen(tmp_path)["seen"]["ab12cd34ef56ab78"]["rc"] == 3
    # and it is not asked again while the same file stands
    assert mod.main(now=NOW + 60) == 0
    assert len(store.plan_calls) == 1


def test_a_plan_run_over_its_budget_is_recorded_as_a_timeout(tmp_path, monkeypatch):
    mod, store = _load(tmp_path, monkeypatch, ask=ask_doc(),
                       store=FakeGatewayStore(raise_plan=subprocess.TimeoutExpired(
                           cmd="model-plan", timeout=1800)))
    assert mod.main(now=NOW) == 0
    row = _seen(tmp_path)["seen"]["ab12cd34ef56ab78"]
    assert row["rc"] == "timeout" and "budget" in row["out"]


def test_check_says_and_does_nothing(tmp_path, monkeypatch, capsys):
    mod, store = _load(tmp_path, monkeypatch, ask=ask_doc())
    assert mod.main(["--check"], now=NOW) == 0
    assert store.plan_calls == []
    assert not (tmp_path / "seen.json").exists()
    assert "a run would ask the planner now" in capsys.readouterr().out


def test_the_seen_state_keeps_only_the_newest_ids(tmp_path, monkeypatch):
    store = FakeGatewayStore()
    seed = {"version": 1, "last": None,
            "seen": {"id-%d" % i: {"at": NOW - 100000 + i, "rc": 0, "out": ""} for i in range(50)}}
    (tmp_path / "seen.json").write_text(json.dumps(seed), encoding="utf-8")
    mod, _s = _load(tmp_path, monkeypatch, ask=ask_doc(id="new-id-000000000000"), store=store)
    assert mod.main(now=NOW) == 0
    state = _seen(tmp_path)
    assert len(state["seen"]) == 50
    assert "new-id-000000000000" in state["seen"]
    assert "id-0" not in state["seen"]                         # the oldest dropped to keep the cap


# ---- the installer (rig/lane-plan-ask-gateway.py)


def _installer():
    return conftest._load_module_from_path(INSTALLER, "lane_plan_ask_gateway", {})


def _files(root):
    return [root / "usr" / "local" / "bin" / "lane-plan-ask",
            root / "etc" / "systemd" / "system" / "lane-plan-ask.service",
            root / "etc" / "systemd" / "system" / "lane-plan-ask.timer"]


def test_the_installer_writes_its_three_files_and_nothing_else(tmp_path, capsys):
    mod = _installer()
    root = tmp_path / "root"
    assert mod.main(["--root", str(root), "--source-dir", conftest.REPO_ROOT, "--apply"]) == 0
    for path in _files(root):
        assert path.exists(), path
    assert (root / "usr" / "local" / "bin" / "lane-plan-ask").stat().st_mode & 0o111
    out = capsys.readouterr().out
    assert "daemon-reload" not in out and "enable" not in out  # no systemd step under a test root


def test_the_installer_is_idempotent_and_rolls_back(tmp_path, capsys):
    mod = _installer()
    root = tmp_path / "root"
    mod.main(["--root", str(root), "--source-dir", conftest.REPO_ROOT, "--apply"])
    capsys.readouterr()
    assert mod.main(["--root", str(root), "--source-dir", conftest.REPO_ROOT, "--apply"]) == 0
    assert "already installed" in capsys.readouterr().out
    assert mod.main(["--rollback", "--root", str(root), "--apply"]) == 0
    for path in _files(root):
        assert not path.exists(), path


def test_the_installer_refuses_a_changed_source(tmp_path, capsys):
    import shutil
    src = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "litellm")
    work = tmp_path / "src" / "devtools-stacks" / "litellm"
    work.mkdir(parents=True)
    for name in ("lane-plan-ask", "lane-plan-ask.service", "lane-plan-ask.timer"):
        shutil.copy2(os.path.join(src, name), work / name)
    drifted = work / "lane-plan-ask"
    with open(drifted, "a", encoding="utf-8") as fh:
        fh.write("# drift\n")
    mod = _installer()
    root = tmp_path / "root"
    try:
        mod.main(["--root", str(root), "--source-dir", str(work), "--apply"])
        raise AssertionError("expected the installer to refuse a source at neither pinned md5")
    except SystemExit as exc:
        assert exc.code == 2
    assert not (root / "usr").exists()                          # nothing was written
