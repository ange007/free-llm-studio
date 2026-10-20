"""Every program that writes what the gateway keeps in /etc/litellm takes its turn: two writers of one file both land.

`rig-model-2026-10-03-five-policy-writers-share-no-lock`: the policy and the config have one writer (`gateway_store`, proven by
`test_single_writer.py`); the JSON stores have one (`test_one_door_for_json_stores.py`). This is the proof that the door
does what it is for. Dynamic: N threads and N processes each add their own entry to one file through the door, and every entry
is on disk at the end - policy text, a JSON store, the prune quarantine - and the plan lock and a store's lock, taken in the one
order, never deadlock. Static: the one order (plan lock first, a store's own lock second) holds in every script, because a callback
run under a store's lock that asks for the plan lock is the reverse order, and two such writers wait on each other forever.
"""
import ast
import os
import threading

import pytest
import yaml

import conftest

LITELLM = conftest.GATEWAY_DIR
STORE = os.path.join(LITELLM, "gateway_store.py")

posix_only = pytest.mark.skipif(os.name == "nt", reason="flock: the gateway is Linux")

WRITERS = 6
EACH = 5


@pytest.fixture
def store(tmp_path):
    env = {"LITELLM_PLAN_LOCK": str(tmp_path / "plan.lock"), "LITELLM_PLAN_LOCK_WAIT": "60",
           "LITELLM_CONFIG": str(tmp_path / "config.yaml"), "LITELLM_POLICY": str(tmp_path / "providers.yaml")}
    return conftest._load_module_from_path(STORE, "gateway_store_for_turns", env)


def _in_threads(work, count=WRITERS):
    failures = []

    def run(index):
        try:
            work(index)
        except BaseException as error:                            # noqa: BLE001 - the test reports it
            failures.append(repr(error))
    threads = [threading.Thread(target=run, args=(i,)) for i in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(90)
    assert not [t for t in threads if t.is_alive()], "a writer is stuck: a deadlock between the locks"
    assert not failures, failures


CHILD = '''
import importlib.machinery, importlib.util, sys, time
spec = importlib.util.spec_from_loader("gs", importlib.machinery.SourceFileLoader("gs", sys.argv[1]))
gs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gs)
mode, path, tag, each = sys.argv[2], sys.argv[3], sys.argv[4], int(sys.argv[5])
for n in range(each):
    name = "%s_%d" % (tag, n)
    if mode == "policy":
        def change(text, name=name):
            time.sleep(0.005)
            return (text or "deny:\\n") + "  %s: 1\\n" % name
        assert gs.update_policy(change, "turns", path=path) == ""
    else:
        def put(data, name=name):
            snapshot = dict(data)
            time.sleep(0.005)
            snapshot[name] = 1
            return snapshot
        gs.update_json(path, put, default=dict)
'''


def _in_processes(mode, path, tmp_path, count=WRITERS):
    """`count` separate interpreters each writing `EACH` entries through the door at the same time (a flock is between processes)."""
    import subprocess
    import sys
    script = tmp_path / "child.py"
    script.write_text(CHILD, encoding="utf-8")
    env = dict(os.environ, LITELLM_PLAN_LOCK=str(tmp_path / "plan.lock"), LITELLM_PLAN_LOCK_WAIT="60",
               LITELLM_CONFIG=str(tmp_path / "config.yaml"), FREE_LLM_LIB=conftest.HELPERS_DIR)
    children = [subprocess.Popen([sys.executable, "-I", str(script), STORE, mode, path, "p%d" % index, str(EACH)], env=env,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) for index in range(count)]
    outputs = [(child.communicate(timeout=120)[0], child.returncode) for child in children]
    assert [code for _, code in outputs] == [0] * count, "a writer process failed: %r" % [o[-300:] for o, c in outputs if c]


def _slowly(change):
    """The edit takes a moment after the read, the window a lost update needs."""
    def wrapped(text):
        import time
        time.sleep(0.005)
        return change(text)
    return wrapped


# ------------------------------------------------------------------------------------------------ the policy
def _add_deny(store, path, name):
    def change(text):
        return (text or "deny:\n") + "  %s: 1\n" % name
    refusal = store.update_policy(_slowly(change), "turns", path=path)
    assert refusal == "", refusal


def test_threads_writing_the_policy_at_once_all_land(store, tmp_path):
    path = str(tmp_path / "providers.yaml")
    _in_threads(lambda index: [_add_deny(store, path, "t%d_%d" % (index, n)) for n in range(EACH)])
    deny = yaml.safe_load(open(path, encoding="utf-8"))["deny"]
    assert len(deny) == WRITERS * EACH, "a writer's entry was lost: %d of %d" % (len(deny), WRITERS * EACH)


@posix_only
def test_processes_writing_the_policy_at_once_all_land(store, tmp_path):
    path = str(tmp_path / "providers.yaml")
    _in_processes("policy", path, tmp_path)
    deny = yaml.safe_load(open(path, encoding="utf-8"))["deny"]
    assert len(deny) == WRITERS * EACH, "a writer's entry was lost: %d of %d" % (len(deny), WRITERS * EACH)


def test_a_policy_writer_and_a_config_writer_do_not_overwrite_each_other(store, tmp_path):
    """One lock for both files: the policy writer and the config writer take turns, and each file keeps both writers' work."""
    config = str(tmp_path / "config.yaml")
    policy = str(tmp_path / "providers.yaml")
    row = lambda name: {"model_name": name, "litellm_params": {"model": "x/" + name, "api_key": "os.environ/K"}}   # noqa: E731
    store.write_config({"model_list": [row("code")], "router_settings": {"fallbacks": []}}, "test", path=config, before={}, lanes=())

    def work(index):
        if index % 2:
            _add_deny(store, policy, "d%d" % index)
        else:
            store.update_config(lambda cfg: cfg["model_list"][0]["litellm_params"].__setitem__("k%d" % index, index), "t",
                                path=config, lock_wait=60)
    _in_threads(work)
    assert len(yaml.safe_load(open(policy, encoding="utf-8"))["deny"]) == WRITERS // 2
    params = yaml.safe_load(open(config, encoding="utf-8"))["model_list"][0]["litellm_params"]
    assert sorted(k for k in params if k.startswith("k")) == ["k%d" % i for i in range(0, WRITERS, 2)]


def test_a_second_thread_does_not_ride_on_the_lock_another_thread_holds(store, tmp_path):
    """The plan lock was 're-entrant' by a process-wide flag, so a second thread of one process walked through it unlocked."""
    inside = []
    overlap = []

    def work(index):
        with store.plan_lock():
            inside.append(index)
            if len(inside) > 1:
                overlap.append(list(inside))
            import time
            time.sleep(0.02)
            inside.remove(index)
    _in_threads(work)
    assert not overlap, "two threads were inside the plan lock together: %r" % overlap
    with store.plan_lock():                                       # still re-entrant inside one thread
        with store.plan_lock():
            pass


# ------------------------------------------------------------------------------------------------ a JSON store
def _add_entry(store, path, name):
    import time

    def put(data):
        snapshot = dict(data)
        time.sleep(0.005)
        snapshot[name] = 1
        return snapshot
    store.update_json(path, put, default=dict)


def test_threads_writing_a_store_at_once_all_land(store, tmp_path):
    path = str(tmp_path / "guard.json")
    _in_threads(lambda index: [_add_entry(store, path, "t%d_%d" % (index, n)) for n in range(EACH)])
    assert len(store.read_json(path, {})) == WRITERS * EACH


@posix_only
def test_processes_writing_a_store_at_once_all_land(store, tmp_path):
    path = str(tmp_path / "guard.json")
    _in_processes("store", path, tmp_path)
    assert len(store.read_json(path, {})) == WRITERS * EACH


# ------------------------------------------------------------------------------------------------ the prune quarantine
HEADER = "# a header\n\n"


def test_the_quarantine_is_edited_from_a_fresh_read_under_the_plan_lock(store, tmp_path):
    path = str(tmp_path / "quarantine.yaml")
    open(path, "w", encoding="utf-8").write("keep: [floor]\nremoved: {}\n")
    stale = yaml.safe_load(open(path, encoding="utf-8"))                 # what a long run read at its start
    open(path, "w", encoding="utf-8").write("keep: [floor, added-meanwhile]\nremoved: {}\n")       # the owner edits the keep-list
    assert store.update_yaml(path, lambda data: data.update(removed={"gone": {"date": "d"}}), "t", header=HEADER) == ""
    written = yaml.safe_load(open(path, encoding="utf-8"))
    assert written["keep"] == ["floor", "added-meanwhile"], "the entry added while the run probed survived (the stale copy had %r)" % stale["keep"]
    assert written["removed"] == {"gone": {"date": "d"}}
    assert open(path, encoding="utf-8").read().startswith(HEADER)
    assert os.path.exists(path + ".bak-t"), "what was there is kept"


def test_concurrent_quarantine_writers_all_land(store, tmp_path):
    path = str(tmp_path / "quarantine.yaml")
    _in_threads(lambda index: store.update_yaml(
        path, lambda data, i=index: data.update(removed=dict(data.get("removed") or {}, **{"alias%d" % i: {"n": i}})), "t",
        header=HEADER))
    assert sorted(yaml.safe_load(open(path, encoding="utf-8"))["removed"]) == sorted("alias%d" % i for i in range(WRITERS))


def test_a_quarantine_that_is_not_a_mapping_is_left_alone_and_a_held_lock_is_a_sentence(store, tmp_path):
    path = str(tmp_path / "quarantine.yaml")
    open(path, "w", encoding="utf-8").write("- not\n- a mapping\n")
    assert "not a mapping" in store.update_yaml(path, lambda data: data.update(a=1), "t")
    open(path, "w", encoding="utf-8").write("keep: [unterminated\n")
    assert "does not parse" in store.update_yaml(path, lambda data: data.update(a=1), "t")
    assert open(path, encoding="utf-8").read() == "keep: [unterminated\n"
    assert store.update_yaml(str(tmp_path / "new.yaml"), lambda data: data.update(a=1), "t") == "", "a missing file starts as {}"
    held = store.hold_the_lock()
    try:
        assert "holds" in store.update_yaml(str(tmp_path / "other.yaml"), lambda data: data.update(a=1), "t", lock_wait=0.1)
    finally:
        held.close()


# ------------------------------------------------------------------------------------------------ the lock order
def test_the_plan_lock_and_a_stores_lock_taken_in_the_one_order_never_deadlock(store, tmp_path):
    """Plan lock first, then the store's own lock (the planner writes guard.json inside its run; model-guard's `update_json` and a
    policy writer arrive meanwhile): every writer finishes."""
    path = str(tmp_path / "guard.json")
    policy = str(tmp_path / "providers.yaml")

    def work(index):
        if index % 3 == 0:
            with store.plan_lock():                               # the planner's order: plan, then store
                _add_entry(store, path, "planner%d" % index)
                _add_deny(store, policy, "inside%d" % index)
        elif index % 3 == 1:
            _add_entry(store, path, "guard%d" % index)             # a store writer: store only
        else:
            _add_deny(store, policy, "writer%d" % index)           # a policy writer: plan lock only
    _in_threads(work, count=9)
    assert len(store.read_json(path, {})) == 6
    assert len(yaml.safe_load(open(policy, encoding="utf-8"))["deny"]) == 6


PLAN_TAKERS = {"plan_lock", "update_config", "update_policy", "write_policy", "restore_config", "request_plan", "update_yaml",
               "hold_the_lock", "hold_the_lock_waiting"}


def _name(func):
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")


def _owner(func):
    return func.value.id if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) else ""


def inverted_order(source):
    """`(line, taker)` for every call of something that takes the plan lock that runs inside a store's lock: a callback handed to
    `update_json` (or `plan_limits.update`), or the body of a `with file_lock(...)` / `with path_lock(...)`. One level of local
    functions is followed (a callback that calls a helper of the same script that calls `update_policy`)."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return []
    functions = {node.name: node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    roots = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = _name(node.func)
            argument = None
            if name == "update_json" and len(node.args) > 1:
                argument = node.args[1]
            elif name == "update" and _owner(node.func) == "plan_limits" and node.args:
                argument = node.args[0]
            if isinstance(argument, ast.Lambda):
                roots.append(argument)
            elif isinstance(argument, ast.Name) and argument.id in functions:
                roots.append(functions[argument.id])
        elif isinstance(node, ast.With) and any(isinstance(item.context_expr, ast.Call)
                                                and _name(item.context_expr.func) in ("file_lock", "path_lock")
                                                for item in node.items):
            roots.extend(node.body)
    found, seen = [], set()

    def walk(root, depth):
        for node in ast.walk(root):
            if not isinstance(node, ast.Call):
                continue
            name = _name(node.func)
            if name in PLAN_TAKERS:
                found.append((node.lineno, name))
            elif depth < 2 and name in functions and name not in seen:
                seen.add(name)
                walk(functions[name], depth + 1)
    for root in roots:
        walk(root, 0)
    return found


def _python_sources():
    for rel, path in conftest.gateway_tree():
        name = rel.rsplit("/", 1)[-1]
        if name.startswith(".") or name.endswith((".json", ".md", ".yaml", ".service", ".timer", ".conf", ".default", ".env")):
            continue
        try:
            with open(path, encoding="utf-8") as handle:
                source = handle.read()
        except (OSError, UnicodeDecodeError):
            continue
        if name.endswith(".py") or "python" in source.split("\n", 1)[0]:
            yield rel, source


def test_no_script_asks_for_the_plan_lock_from_inside_a_stores_lock():
    offences = []
    for name, source in _python_sources():
        offences += ["%s:%d %s" % (name, line, taker) for line, taker in inverted_order(source)]
    assert not offences, ("the order is the plan lock first, a store's lock second; these take the plan lock from inside a store's "
                          "lock (a deadlock with a writer that holds the plan lock and waits for the store):\n  " + "\n  ".join(offences))


def test_the_order_scan_sees_each_inversion_and_passes_the_right_order():
    for source in ("gateway_store.update_json(P, lambda d: gateway_store.update_policy(f, 'x'), {})",
                   "def put(d):\n    gateway_store.request_plan()\ngateway_store.update_json(P, put, {})",
                   "def helper():\n    gateway_store.write_policy('t', 'x')\ndef put(d):\n    helper()\ngateway_store.update_json(P, put, {})",
                   "with gateway_store.file_lock(P):\n    gateway_store.update_config(f, 'x')",
                   "plan_limits.update(lambda s: gateway_store.plan_lock())"):
        assert inverted_order(source), source
    for source in ("with gateway_store.plan_lock():\n    gateway_store.update_json(P, lambda d: d.update(a=1), {})",
                   "def put(d):\n    d['a'] = 1\ngateway_store.update_json(P, put, {})",
                   "gateway_store.update_policy(lambda text: text, 'x')",
                   "d.update(lambda: 1)"):
        assert not inverted_order(source), source
