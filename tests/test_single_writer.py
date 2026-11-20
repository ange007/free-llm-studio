"""The gateway's `config.yaml` and the policy `providers.yaml` have one writer: `gateway_store.py`.

Owner, 2026-10-07: lanes kept getting the wrong head because a dozen scripts each edited the config with their own atomic
write and none of them applied the planner's rules - "no direct writes, only through centralised functions". This is the
static half of that order: no script under `devtools-stacks/` opens either file for writing, renames or copies onto it, or
carries a private atomic-write helper. The dynamic half (what the central functions refuse) is tested below.
"""
import ast
import os
import re

import pytest
import yaml

import conftest

ROOT = os.path.join(conftest.REPO_ROOT, "devtools-stacks")
ROOTS = (ROOT, conftest.GATEWAY_DIR, conftest.GATEWAY_LIB, conftest.CORE_SYSTEMD)    # the rig's own code, and the gateway of the pinned core (read-only here, still scanned)
LITELLM = conftest.GATEWAY_DIR
STORE = os.path.join(LITELLM, "gateway_store.py")

# A name that stands for one of the two files, in every script that writes (or once wrote) them.
GUARDED_NAME = re.compile(r"^(DEFAULT_)?(CONFIG|POLICY)(_PATH|_FILE)?$")
GUARDED_TEXT = re.compile(r"(^|/)(config|providers)\.yaml$")
WRITING_CALLS = {"replace", "rename", "move", "copy", "copy2", "copyfile"}          # the destination is the last argument
HELPERS = {"_atomic_write", "install_atomically"}                               # the target is the first argument
SKIP_DIRS = {"node_modules", "__pycache__", ".git"}

# Embedded in a string, so out of reach of the scan: `rig-update`'s rollback of a LiteLLM version upgrade puts back the
# backup taken at the start of the same transaction. It is not a lane decision and cannot import the store (it runs
# on the remote host from a string).
KNOWN_EMBEDDED = {os.path.join("host-scripts", "rig-update")}


def _guarded(node):
    """Does this expression name the config or the policy itself (not a sidecar such as `CONFIG + ".bak"`)?"""
    if isinstance(node, ast.Name):
        return bool(GUARDED_NAME.match(node.id))
    if isinstance(node, ast.Attribute):
        return bool(GUARDED_NAME.match(node.attr))
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return bool(GUARDED_TEXT.search(node.value))
    if isinstance(node, ast.BoolOp):
        return any(_guarded(value) for value in node.values)
    if isinstance(node, ast.Call):                    # os.environ.get("X", "/etc/litellm/config.yaml"), os.path.join(...)
        return any(_guarded(arg) for arg in node.args)
    return False


def _name(func):
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")


def _mode(call):
    mode = call.args[1] if len(call.args) > 1 else next((k.value for k in call.keywords if k.arg == "mode"), None)
    return mode.value if isinstance(mode, ast.Constant) and isinstance(mode.value, str) else "r"


def writes_in(source):
    """`(line, what)` for every statement of this Python source that writes one of the two files."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return []
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "_atomic_write":
            found.append((node.lineno, "a private _atomic_write helper"))
        if not isinstance(node, ast.Call):
            continue
        name = _name(node.func)
        if name == "open" and node.args and _guarded(node.args[0]) and set(_mode(node)) & set("wax+"):
            found.append((node.lineno, "open(..., %r)" % _mode(node)))
        elif name in WRITING_CALLS and len(node.args) >= 2 and _guarded(node.args[-1]):
            found.append((node.lineno, name + "(..., destination)"))
        elif name in HELPERS and node.args and _guarded(node.args[0]):
            found.append((node.lineno, name + "(path, ...)"))
        elif name in ("write_text", "write_bytes") and isinstance(node.func, ast.Attribute) and _guarded(node.func.value):
            found.append((node.lineno, name))
    return found


SHELL_WRITE = re.compile(r"(>>?\s*\S*(config|providers)\.yaml\b)|((sed -i|tee|cp|mv|install)\b[^#\n]*\b(config|providers)\.yaml\b\s*$)")


def _rel(path):
    """The name a path goes by in KNOWN_EMBEDDED and in a report: under devtools-stacks, relative to it; under core/, relative to the repo."""
    return os.path.relpath(path, ROOT if os.path.abspath(path).startswith(os.path.abspath(ROOT) + os.sep) else conftest.REPO_ROOT)


def _files():
    for folder, dirs, names in (hit for root in ROOTS for hit in os.walk(root)):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in names:
            path = os.path.join(folder, name)
            if os.path.abspath(path) == os.path.abspath(STORE) or os.path.getsize(path) > 3_000_000:
                continue
            yield path


def _text(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except (OSError, UnicodeDecodeError):
        return None


def test_no_script_but_the_store_writes_the_config_or_the_policy():
    offences = []
    for path in _files():
        relative = _rel(path)
        if relative in KNOWN_EMBEDDED:
            continue
        source = _text(path)
        if source is None:
            continue
        head = source.split("\n", 1)[0]
        if path.endswith(".py") or "python" in head:
            offences += ["%s:%d %s" % (relative, line, what) for line, what in writes_in(source)]
        elif path.endswith((".sh", ".service", ".timer")) or head.startswith(("#!/bin/sh", "#!/bin/bash", "#!/usr/bin/env bash")):
            for number, line in enumerate(source.splitlines(), 1):
                if SHELL_WRITE.search(line) and not line.lstrip().startswith("#"):
                    offences.append("%s:%d %s" % (relative, number, line.strip()[:80]))
    assert not offences, ("only core/litellm/gateway_store.py may write config.yaml or providers.yaml - "
                          "use write_config / update_config / write_policy / restore_config, or record the decision "
                          "and call request_plan:\n  " + "\n  ".join(offences))


def test_the_scan_sees_each_kind_of_write():
    for source in ('open(CONFIG, "w").write(x)', 'io.open(POLICY, "w", encoding="utf-8")', 'os.replace(tmp, POLICY)',
                   'shutil.copy2(SNAPSHOT, CONFIG)', '_atomic_write(CONFIG_PATH, text)', 'install_atomically(CONFIG, t)',
                   'open("/etc/litellm/providers.yaml", "a")', 'open(os.environ.get("X", "/etc/litellm/config.yaml"), "w")',
                   'def _atomic_write(path, text):\n    pass', 'Path(POLICY).write_text(x)'):
        assert writes_in(source), source
    for source in ('open(CONFIG)', 'open(CONFIG + ".bak-x", "w")', 'shutil.copy2(CONFIG, SNAPSHOT)',
                   'open(proposed, "w")', 'os.replace(tmp, STATE)', 'open(POLICY, "rb")'):
        assert not writes_in(source), source


# ------------------------------------------------------------------------------------------------ the store itself
@pytest.fixture
def store():
    return conftest._load_module_from_path(STORE, "gateway_store_for_test", {})


def _row(name, model, base=""):
    params = {"model": model, "api_key": "os.environ/K"}
    if base:
        params["api_base"] = base
    return {"model_name": name, "litellm_params": params}


def _config(*rows, fallbacks=()):
    return {"model_list": list(rows), "router_settings": {"fallbacks": [dict(f) for f in fallbacks]}}


def test_a_write_that_changes_a_lanes_order_is_refused_unless_it_is_the_planners(store, tmp_path):
    path = str(tmp_path / "config.yaml")
    before = _config(_row("code", "a/one"), _row("code-fb1", "b/two"), _row("code-fb2", "c/three"),
                     fallbacks=[{"code": ["code-fb1", "code-fb2"]}])
    store.write_config(before, "test", path=path, before={}, lanes=())
    assert yaml.safe_load(open(path, encoding="utf-8")) == before
    swapped = _config(_row("code", "b/two"), _row("code-fb1", "a/one"), _row("code-fb2", "c/three"),
                      fallbacks=[{"code": ["code-fb1", "code-fb2"]}])
    with pytest.raises(store.Refused) as refusal:
        store.write_config(swapped, "test", path=path)
    assert "code" in refusal.value.args[0][0]
    assert yaml.safe_load(open(path, encoding="utf-8")) == before, "nothing was written"
    store.write_config(swapped, "model-plan", path=path, preserve_order=False)      # the planner decides order
    assert yaml.safe_load(open(path, encoding="utf-8"))["model_list"][0]["litellm_params"]["model"] == "b/two"


def test_removing_a_row_and_retuning_one_pass_but_emptying_a_lane_does_not(store, tmp_path):
    path = str(tmp_path / "config.yaml")
    start = _config(_row("code", "a/one"), _row("code-fb1", "b/two"), _row("fast", "c/three"),
                    fallbacks=[{"code": ["code-fb1", "ghost"]}])
    store.write_config(start, "test", path=path, before={}, lanes=())

    def drop_and_retune(cfg):
        cfg["model_list"] = [row for row in cfg["model_list"] if row["model_name"] != "code-fb1"]
        cfg["model_list"][0]["litellm_params"]["timeout"] = 90

    assert store.update_config(drop_and_retune, "test", path=path, lock=False)
    written = yaml.safe_load(open(path, encoding="utf-8"))
    assert [row["model_name"] for row in written["model_list"]] == ["code", "fast"]
    assert written["router_settings"]["fallbacks"] == [], "a chain naming nothing that exists is pruned by every writer"
    with pytest.raises(store.Refused):
        store.update_config(lambda cfg: cfg.__setitem__("model_list", [r for r in cfg["model_list"]
                                                                       if r["model_name"] != "fast"]),
                            "test", path=path, lock=False)
    assert not store.update_config(lambda cfg: None, "test", path=path, lock=False), "no change, no write"


def _weighted(name, model, weight):
    row = _row(name, model)
    row["litellm_params"]["weight"] = weight
    return row


def test_removing_a_dead_head_is_not_a_reorder_when_the_lane_carries_a_standby_copy(store, tmp_path):
    path = str(tmp_path / "config.yaml")
    start = _config(_weighted("code", "a/head", 10), _weighted("code", "b/two", 1), _row("code-fb1", "b/two"),
                    _row("code-fb2", "c/three"), fallbacks=[{"code": ["code-fb1", "code-fb2"]}])
    store.write_config(start, "test", path=path, before={}, lanes=())
    assert store.update_config(lambda cfg: cfg.__setitem__("model_list", [
        r for r in cfg["model_list"] if r["litellm_params"]["model"] != "a/head"]), "drop the head", path=path, lock=False)
    kept = [r["litellm_params"]["model"] for r in yaml.safe_load(open(path, encoding="utf-8"))["model_list"]]
    assert kept == ["b/two", "b/two", "c/three"]
    swapped = _config(_weighted("code", "c/three", 10), _weighted("code", "b/two", 1), _row("code-fb1", "b/two"),
                      _row("code-fb2", "a/head"), fallbacks=[{"code": ["code-fb1", "code-fb2"]}])
    assert store.reordered_lanes(start, swapped) == ["code"], "a real reorder is still caught"


def test_an_edit_waits_for_the_planner_lock_then_says_so_with_a_named_error(store, tmp_path, monkeypatch):
    import threading
    path = str(tmp_path / "config.yaml")
    store.write_config(_config(_row("code", "a/one"), _row("fast", "b/two")), "test", path=path, before={}, lanes=())
    monkeypatch.setattr(store, "PLAN_LOCK", str(tmp_path / "plan.lock"))
    held = store.hold_the_lock()
    assert held is not None
    with pytest.raises(store.PlanBusy):
        store.update_config(lambda cfg: cfg["model_list"][0]["litellm_params"].__setitem__("timeout", 5), "t", path=path,
                            lock_wait=0.2)
    threading.Timer(0.3, held.close).start()                       # the planner finishes while the writer waits
    assert store.update_config(lambda cfg: cfg["model_list"][0]["litellm_params"].__setitem__("timeout", 5), "t", path=path,
                               lock_wait=10)
    assert yaml.safe_load(open(path, encoding="utf-8"))["model_list"][0]["litellm_params"]["timeout"] == 5


def test_an_unreadable_store_is_never_overwritten_with_the_default(store, tmp_path, monkeypatch):
    path = str(tmp_path / "usage.json")
    open(path, "w", encoding="utf-8").write('{"real": 1}')
    real_open = store.io.open

    def refuse(file, *args, **kwargs):
        if str(file) == path:
            raise PermissionError(13, "denied", path)
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(store.io, "open", refuse)
    assert store.read_json(path, {"d": 1}) == {"d": 1}, "a plain reader still gets its default (and a log line)"
    with pytest.raises(OSError):
        store.update_json(path, lambda data: data.update(more=2), default={})
    monkeypatch.undo()
    assert open(path, encoding="utf-8").read() == '{"real": 1}', "the file was not replaced"
    assert store.update_json(str(tmp_path / "new.json"), lambda data: data.update(a=1), default={}), "missing: the default"


def test_the_policy_door_parses_keeps_comments_and_backs_up(store, tmp_path):
    path = str(tmp_path / "providers.yaml")
    old = "# why this number\ndeny:\n  x: y   # why\ntiers: {}\nenabled: []\n"
    open(path, "w", encoding="utf-8").write(old)
    assert store.write_policy("deny: [", "test", path=path)                    # does not parse: refused, a sentence comes back
    assert store.write_policy("deny: {}\ntiers: {}\nenabled: []\n", "test", path=path, keep_comments=True)
    assert open(path, encoding="utf-8").read() == old
    assert store.write_policy("deny: {}\n", "test", path=path, require=("tiers",))
    assert store.write_policy("# why this number\ndeny:\n  x: z\ntiers: {}\nenabled: []\n", "test", path=path,
                             keep_comments=True, drop_comments=1) == ""
    assert open(path + ".bak-test", encoding="utf-8").read() == old


def test_every_policy_and_config_writer_takes_the_one_plan_lock(store, tmp_path, monkeypatch):
    monkeypatch.setattr(store, "PLAN_LOCK", str(tmp_path / "plan.lock"))
    monkeypatch.setattr(store, "PLAN_LOCK_WAIT", 0.2)
    policy = str(tmp_path / "providers.yaml")
    config = str(tmp_path / "config.yaml")
    store.write_config(_config(_row("code", "a/one")), "test", path=config, before={}, lanes=())
    snapshot = str(tmp_path / "config.yaml.prev")
    store.copy_config(snapshot, path=config)
    held = store.hold_the_lock()
    try:
        assert "holds" in store.write_policy("deny: {}\n", "test", path=policy), "a sentence, not a traceback"
        assert "holds" in store.update_policy(lambda text: "deny: {}\n", "test", path=policy)
        assert "holds" in store.restore_config(snapshot, "test", path=config)
    finally:
        held.close()
    assert not os.path.exists(policy), "a refused writer wrote nothing"
    assert store.write_policy("deny: {}\n", "test", path=policy) == ""
    with store.plan_lock():                                       # re-entrant: a writer inside a writer does not deadlock
        assert store.write_policy("deny: {a: b}\n", "test", path=policy) == ""
        store.restore_config(snapshot, "test", path=config)
    assert yaml.safe_load(open(snapshot, encoding="utf-8")) == yaml.safe_load(open(config, encoding="utf-8"))


def test_a_policy_edit_is_made_on_the_file_as_it_is_once_the_lock_is_ours(store, tmp_path):
    path = str(tmp_path / "providers.yaml")
    open(path, "w", encoding="utf-8").write("deny:\n  a: x\ntiers: {}\n")
    seen = []
    assert store.update_policy(lambda text: seen.append(text) or text.replace("a: x", "a: y"), "t", path=path) == ""
    assert seen == ["deny:\n  a: x\ntiers: {}\n"] and "a: y" in open(path, encoding="utf-8").read()
    assert "nothing to change" in store.update_policy(lambda text: None, "t", path=path)


def test_a_run_that_probed_for_minutes_lays_only_its_own_change_over_what_was_written_meanwhile(store, tmp_path):
    """model-daily-cap reads the policy, probes live for up to 245 s, then wrote the whole text back: the guard's,
    the refusal check's, quota-watch's and unpin's deny entries made in between were erased."""
    path = str(tmp_path / "providers.yaml")
    start = "deny:\n  old: 1\ntiers:\n  code:\n    min_quality: 5\nenabled: [a]\nretry_after: 2026-10-01\n"
    open(path, "w", encoding="utf-8").write(start)
    mine = start.replace("2026-10-01", "2026-11-01")                      # the cap's own change: a moved date
    meanwhile = start.replace("deny:\n", "deny:\n  guarded: 2\n")        # the guard's deny entry, while it probed
    open(path, "w", encoding="utf-8").write(meanwhile)
    assert store.write_policy(mine, "dailycap", path=path, base=start) == ""
    assert open(path, encoding="utf-8").read() == meanwhile.replace("2026-10-01", "2026-11-01")
    # both added a deny entry at the head of the block: both stay
    open(path, "w", encoding="utf-8").write(start.replace("deny:\n", "deny:\n  theirs: 3\n"))
    assert store.write_policy(start.replace("deny:\n", "deny:\n  ours: 4\n"), "dailycap", path=path, base=start) == ""
    assert "  theirs: 3\n  ours: 4\n" in open(path, encoding="utf-8").read()
    # the same line changed two ways: refused, nothing written
    open(path, "w", encoding="utf-8").write(start.replace("2026-10-01", "2026-12-01"))
    refusal = store.write_policy(mine, "dailycap", path=path, base=start)
    assert "changed under this run" in refusal and "2026-12-01" in open(path, encoding="utf-8").read()


# A script whose `write_config` lands on a scratch file of its own, never `config.yaml`: the plan lock exists so two writers of the live
# config take turns, and nothing else writes this file. Taking it anyway would hold the unit's ExecStartPre behind a planner run (up to
# PLAN_LOCK_WAIT, 300 s) for no reason. The test below checks that every call of such a script passes `path=TEST_CONFIG`.
SCRATCH_CONFIG_WRITERS = {
    os.path.join("litellm", "litellm-health-test"): "writes /etc/litellm/config.healthtest.yaml, the test gateway's copy of the live config",
}


def test_every_script_that_calls_write_config_holds_the_plan_lock():
    """`write_config` installs whatever it is given and leaves the lock to the caller (the planner holds it for a whole run):
    a script that calls it without `plan_lock` / `hold_the_lock` is a writer that does not take turns."""
    lockless = []
    for path in _files():
        source = _text(path)
        if source is None or "gateway_store.write_config(" not in source:
            continue
        if _rel(path) in SCRATCH_CONFIG_WRITERS:
            calls = [line for line in source.splitlines() if "gateway_store.write_config(" in line]
            assert all("path=TEST_CONFIG" in line for line in calls), "%s may write only its own scratch config" % _rel(path)
            continue
        if "plan_lock(" not in source and "hold_the_lock(" not in source:
            lockless.append(_rel(path))
    assert not lockless, "calls write_config without taking the plan lock: " + ", ".join(lockless)
