"""Every persisted store of the gateway has ONE entry (write) and ONE exit (read): `gateway_store.py`.

Owner, 2026-10-07: roughly a hundred private write sites across four hosts, the same `_atomic_write` copied four times, three copies of
`record_probe_spend`, two writers of one file with no common lock. `test_single_writer.py` closes `config.yaml` and `providers.yaml`; this
closes the rest of what the gateway keeps under /etc/litellm and /var/lib. Static half: no script names a store file (every name and
path lives once, in `gateway_store.STORES`), and no script writes anything by its own hand (`os.replace`, a write-mode `open`,
`json.dump`, `shutil.copy`) unless it is listed below with the reason. Dynamic half: what the one door does (missing is not corrupt, a
corrupt file is kept aside and said, a read-modify-write never loses the other writer's change) and what the owner modules built on it do.
"""
import ast
import json
import os
import re
import stat
import time

import pytest

import conftest

LITELLM = conftest.GATEWAY_DIR
STORE = os.path.join(LITELLM, "gateway_store.py")
NOW = 1_800_000_000.0

posix_only = pytest.mark.skipif(os.name == "nt", reason="flock and file modes: the gateway is Linux")

# A script that may still write by its own hand, and why. A store is never the reason: these write something that is not a store of the
# gateway (a credential the vendor's own client reads, a diagnostic report, a patch of the installed package, an inbox, a download
# cache, a file of another format) or live on hosts that have no `gateway_store` (rig-notify and rig-unit-failed run on three hosts and
# wait for the shared `rigcore` file store). Remove a line when its file stops writing.
ALLOWED = {
    "copilot-signin": "the vendor client's own token files (access token, api key) and its sign-in state under /var/lib/litellm-signin",
    "litellm-engine-watch": "a diagnostic report of the engine, written for a human, not a store anything reads back",
    "identity-shadow": "its --json report under /tmp, written for the operator, not a store anything reads back",
    "litellm-local-fixes": "patches the installed litellm package source (a backup and an atomic swap of THAT file)",
    "model-catalog": "the daily download cache of two public price catalogs under /etc/litellm/cache",
    "modelplan/write.py": "config.yaml.proposed: the preview of the config a --dry-run would write (gateway_store owns the config itself)",
    "caller_classes.py": "the install-time `--migrate` of hooks.env and the policy: a one-off translation of the two settings it replaced, run by install.sh (this rig ships the migrated hooks.env, so it finds nothing to write)",
    "model-plan-replay": "every write lands in its own scratch directory (a Python audit hook refuses any other); the replay stages copies of the stores there",
    "model-score": "the throw-away JavaScript case it runs under /tmp",
    "oh-model-bench": "the throw-away JavaScript case it runs under /tmp",
    "provider-apply": "/etc/litellm/.env, and the request/result files of the provider inbox under /var/lib/provider-requests",
    "rig-inventory-local": "a diagnostic report (inventory-<host>.json) dropped in the shared folder for a human to read; nothing reads it back as a store",
    "rig-notify": "multi-host (109, 104, serv1): waits for rigcore's file store; its notices.jsonl has its own lock and trim",
    "rig-unit-failed": "multi-host: waits for rigcore's file store",
}

# A script that names store files only to stage copies of them in its own scratch directory (never the live ones), and why.
NAMES_ALLOWED = {
    "model-plan-replay": "stages a scratch copy of the stores for the planner under replay; its audit hook refuses a path outside the scratch directory",
}

WRITING_OPEN_MODES = set("wax+")
MOVERS = {"replace", "rename"}                 # os.replace / os.rename
COPIERS = {"copy", "copy2", "copyfile", "move"}


def _name(func):
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")


def _owner(func):
    return func.value.id if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) else ""


def _mode(call):
    mode = call.args[1] if len(call.args) > 1 else next((k.value for k in call.keywords if k.arg == "mode"), None)
    return mode.value if isinstance(mode, ast.Constant) and isinstance(mode.value, str) else "r"


def _is_lock(node):
    """`open(LOCK, "w")` and the like: the lock a script holds for its own run is not a store."""
    return bool(node.args) and "LOCK" in ast.unparse(node.args[0]).upper()


def write_sites(source):
    """`(line, what)` for every statement of this Python source that writes a file by its own hand."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return []
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name, owner = _name(node.func), _owner(node.func)
        if name == "open" and node.args and set(_mode(node)) & WRITING_OPEN_MODES and not _is_lock(node):
            found.append((node.lineno, "open(..., %r)" % _mode(node)))
        elif name in MOVERS and owner == "os":
            found.append((node.lineno, "os." + name))
        elif name == "dump" and owner == "json" and len(node.args) >= 2:
            found.append((node.lineno, "json.dump(..., handle)"))
        elif name in COPIERS and owner == "shutil":
            found.append((node.lineno, "shutil." + name))
        elif name in ("write_text", "write_bytes", "mkstemp"):
            found.append((node.lineno, name))
    return found


def store_literals(source, files):
    """`(line, text)` for every string of this source (a docstring is prose, not a path) that is a path or a bare name of a store file."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return []
    prose = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                prose.add(id(first.value))
    pattern = re.compile(r"(?:[\w.-]*/)*(?:%s)" % "|".join(re.escape(name) for name in files))
    return [(node.lineno, node.value) for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in prose
            and pattern.fullmatch(node.value)]


def _text(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except (OSError, UnicodeDecodeError):
        return None


def _entries(litellm=None):
    """`(name, path)` of the files the scan looks at: the top-level files of the gateway and every Python file under `modelplan/` (named
    `modelplan/<path inside it>`: a module moved into a subdirectory, with its own private writer, was outside a one-directory scan and
    outside every check built on it). With no directory, the gateway as `conftest.gateway_tree()` lays it out (core/litellm, the modules of
    core/lib that sat beside the tools, and the rig's own tools); a directory names a scratch tree."""
    if litellm is None:
        return [(n, p) for n, p in conftest.gateway_tree() if "/" not in n or (n.startswith("modelplan/") and n.endswith(".py"))]
    found = [(n, os.path.join(litellm, n)) for n in sorted(os.listdir(litellm))]
    for base, dirs, names in os.walk(os.path.join(litellm, "modelplan")):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for fn in sorted(names):
            if fn.endswith(".py"):
                path = os.path.join(base, fn)
                found.append((os.path.relpath(path, litellm).replace(os.sep, "/"), path))
    return found


def _python_files(litellm=None):
    for name, path in _entries(litellm):
        if "/" in name:
            source = _text(path)
            if source is not None:
                yield name, source
            continue
        if name.startswith(".") or not os.path.isfile(path) or os.path.abspath(path) == os.path.abspath(STORE):   # .name: one-off check scripts
            continue
        source = _text(path)
        if source is None:
            continue
        if name.endswith(".py") or "python" in source.split("\n", 1)[0]:
            yield name, source


@pytest.fixture
def gs(tmp_path):
    return conftest._load_module_from_path(STORE, "gateway_store_for_stores", {"LITELLM_CONFIG": str(tmp_path / "config.yaml")})


# ------------------------------------------------------------------------------------------------ the static half
def test_no_script_names_a_store_file_every_path_lives_once_in_the_registry(gs):
    files = sorted({spec[0] for spec in gs.STORES.values()})
    offences = []
    for name, source in _python_files():
        if name in NAMES_ALLOWED:
            continue
        offences += ["%s:%d %r" % (name, line, text) for line, text in store_literals(source, files)]
    assert not offences, ("a store's file name belongs to `gateway_store.STORES` alone; ask for the path with `store_path(name)` "
                          "and read or write it with read_json / write_json / update_json:\n  " + "\n  ".join(offences))


def test_no_script_but_the_door_writes_a_file_by_its_own_hand():
    offences = []
    for name, source in _python_files():
        if name in ALLOWED:
            continue
        offences += ["%s:%d %s" % (name, line, what) for line, what in write_sites(source)]
    assert not offences, ("only core/litellm/gateway_store.py writes a store (write_json / update_json / append_line / "
                          "install_atomically); a script that writes something that is not a store goes into ALLOWED with the "
                          "reason:\n  " + "\n  ".join(offences))


def test_a_script_that_was_allowed_still_writes_something():
    """An ALLOWED line whose file no longer writes by hand is stale: it would shelter the next private writer."""
    sources = dict(_python_files())
    stale = [name for name in ALLOWED if name not in sources or not write_sites(sources[name])]
    assert not stale, "remove from ALLOWED: " + ", ".join(stale)


def test_the_scans_see_each_kind_of_write_and_each_kind_of_path(gs):
    for source in ('open(path, "w").write(x)', 'io.open(p, "a", encoding="utf-8")', 'os.replace(tmp, path)', 'os.rename(a, b)',
                   'json.dump(data, handle)', 'shutil.copy2(a, b)', 'Path(p).write_text(x)', 'tempfile.mkstemp(dir=d)'):
        assert write_sites(source), source
    for source in ('open(path)', 'open(path, "rb")', 'open(LOCK, "w")', 'io.open(RUN_LOCK, "w")', 'json.dump(x)', 'json.dumps(x)',
                   'os.path.join(a, b)', 'yaml.safe_load(handle)'):
        assert not write_sites(source), source
    files = sorted({spec[0] for spec in gs.STORES.values()})
    for text in ("/etc/litellm/health.json", "health.json", "/var/lib/x/../usage.json", "step-size.json"):
        assert store_literals("P = %r" % text, files), text
    for source in ('"""reads /etc/litellm/health.json"""\nx = 1', 'print("wrote usage.json now")', 'P = "/etc/litellm/other.json"'):
        assert not store_literals(source, files), source


# ------------------------------------------------------------------------------------------------ the door
def test_a_missing_store_is_the_default_and_a_corrupt_one_is_kept_aside_and_said(gs, tmp_path, capsys):
    path = str(tmp_path / "health.json")
    assert gs.read_json(path, {"fresh": True}) == {"fresh": True}, "never written: the default, silently"
    assert not [n for n in os.listdir(str(tmp_path)) if "corrupt" in n]
    with open(path, "w", encoding="utf-8") as handle:
        handle.write('{"torn": ')
    assert gs.read_json(path, {}) == {}
    aside = [n for n in os.listdir(str(tmp_path)) if n.startswith("health.json.corrupt-")]
    assert len(aside) == 1 and not os.path.exists(path), "what was there is kept, and the next writer starts clean"
    assert open(os.path.join(str(tmp_path), aside[0]), encoding="utf-8").read() == '{"torn": '
    said = capsys.readouterr().err
    assert "health.json" in said and "kept as" in said, "a corrupt store is said, not swallowed"
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("nope")
    with pytest.raises(gs.Corrupt):
        gs.read_json(path, strict=True)


def test_a_store_is_replaced_whole_and_the_registry_options_follow_the_file_name(gs, tmp_path):
    path = str(tmp_path / "usage.json")
    gs.write_json(path, {"b": 1, "a": {"y": 2, "x": 3}})
    assert list(json.load(open(path, encoding="utf-8"))) == ["b", "a"], "usage.json keeps the order it is written in"
    sorted_path = str(tmp_path / "probe.json")
    gs.write_json(sorted_path, {"b": 1, "a": 2})
    assert list(json.load(open(sorted_path, encoding="utf-8"))) == ["a", "b"]
    assert not [n for n in os.listdir(str(tmp_path)) if n.endswith(".new")], "no temporary file is left behind"
    gs.write_json(path, {"c": 1}, backup=".bak-test")
    assert json.load(open(path + ".bak-test", encoding="utf-8")) == {"b": 1, "a": {"y": 2, "x": 3}}


@posix_only
def test_a_private_store_is_written_private_and_the_env_and_the_directory_move_a_store(gs, tmp_path, monkeypatch):
    private = str(tmp_path / "stepped-off.json")
    gs.write_json(private, {"k": 1})
    assert stat.S_IMODE(os.stat(private).st_mode) == 0o600
    monkeypatch.delenv("HEALTH_FILE", raising=False)
    assert gs.store_path("health") == str(tmp_path / "health.json"), "beside the gateway config: LITELLM_CONFIG moves them all"
    assert gs.store_path("health", beside=os.path.join("x", "config.yaml")) == os.path.join("x", "health.json")
    assert gs.store_path("health", directory="y") == os.path.join("y", "health.json")
    monkeypatch.setenv("HEALTH_FILE", str(tmp_path / "elsewhere.json"))
    assert gs.store_path("health") == str(tmp_path / "elsewhere.json")
    assert gs.store_path("/a/b/c.json") == "/a/b/c.json", "a path is taken as it is"


@posix_only
def test_a_read_modify_write_never_loses_the_other_writers_change_and_writes_only_a_change(gs, tmp_path):
    path = str(tmp_path / "probe-spend.json")
    assert gs.update_json(path, lambda data: data.update(a=1), {}) is True
    assert gs.update_json(path, lambda data: data.update(b=2), {}) is True
    assert gs.update_json(path, lambda data: data.update(b=2), {}) is False, "the same again is not a write"
    assert json.load(open(path, encoding="utf-8")) == {"a": 1, "b": 2}
    assert gs.update_json(path, lambda data: {"only": True}, {}) is True, "a returned value replaces the content"
    assert json.load(open(path, encoding="utf-8")) == {"only": True}
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("{broken")
    assert gs.update_json(path, lambda data: data.update(again=1), {}) is True
    assert json.load(open(path, encoding="utf-8")) == {"again": 1}
    assert [n for n in os.listdir(str(tmp_path)) if ".corrupt-" in n], "the unusable file was kept before it was started again"


def test_a_log_line_is_appended_whole(gs, tmp_path):
    path = str(tmp_path / "logs" / "refusals.jsonl")
    gs.append_line(path, '{"n": 1}')
    gs.append_line(path, '{"n": 2}\n')
    assert open(path, encoding="utf-8").read() == '{"n": 1}\n{"n": 2}\n'


# ------------------------------------------------------------------------------------------------ the owners built on it
@posix_only
def test_the_quota_state_has_one_writer_for_baskets_and_kinds_and_neither_loses_the_other(tmp_path):
    path = str(tmp_path / "quota-state.json")
    qs = conftest._load_module_from_path(os.path.join(LITELLM, "quota_state.py"), "quota_state_for_stores", {})
    assert qs.record_kind("KEY", "m", "free", "refusal text", NOW, path) is True
    qs.save_baskets({"b": {"windows": []}}, NOW + 5, path)
    data = json.load(open(path, encoding="utf-8"))
    assert data["baskets"] == {"b": {"windows": []}} and data["kinds"]["KEY|m"]["kind"] == "free", "the watcher's rewrite keeps the kinds"
    assert qs.record_kind("KEY", "m", "paid", "refusal text", NOW + 10, path) is True
    assert qs.load(path) == {"b": {"windows": []}} and qs.load_kinds(path)["KEY|m"]["kind"] == "paid", "a kind keeps the baskets"
    assert qs.record_kind("KEY", "m", "paid", "refusal text", NOW + 20, path) is False, "the same reading again is not a write"
    qs.save_step_size({"written": NOW, "p90": 50000, "calls": 80}, str(tmp_path / "step-size.json"))
    assert qs.load_step_size(str(tmp_path / "step-size.json"))["p90"] == 50000


@posix_only
def test_the_learned_limits_are_updated_under_the_files_lock(tmp_path):
    path = str(tmp_path / "model-limits.json")
    pl = conftest._load_module_from_path(os.path.join(LITELLM, "plan_limits.py"), "plan_limits_for_stores",
                                         {"QUOTA_GATE_LIMITS_FILE": path})

    def learn(store):
        store["models"]["K|m"] = {"key": "K", "model": "m", "at": NOW}
        return True
    assert pl.update(learn) is True
    assert pl.update(lambda store: False) is False
    assert pl.load()["models"]["K|m"]["model"] == "m"
    assert pl.save({"version": 1, "plans": {}, "models": {}}) is True and pl.load()["models"] == {}


@posix_only
def test_the_probe_ledger_the_probe_store_and_the_bench_store_have_one_writer_each(tmp_path):
    env = {"PROBE_SPEND_FILE": str(tmp_path / "probe-spend.json"), "BENCH_BIG_FILE": str(tmp_path / "bench-big.json"),
           "PROBE_FILE": str(tmp_path / "probe.json")}
    tp = conftest._load_module_from_path(os.path.join(conftest.GATEWAY_LIB, "tool_probe.py"), "tool_probe_for_stores", env)
    tp.record_probe_spend("alpha", 120)
    tp.record_probe_spend("alpha", 30)
    tp.record_probe_spend("beta", 5)
    tp.record_probe_spend("beta", 0)
    # core rule 11 (2026-10-23): the ledger row carries the date of the provider's own day, and the reader takes an instant (epoch), not a date
    assert tp.probe_spend_today(time.time()) == {"alpha": 150, "beta": 5}
    assert tp.probe_spend_today(915148800.0) == {}, "another day's ledger (1999-01-01) says nothing about today"
    (tmp_path / "bench-big.json").write_text(json.dumps({"a|m": {"tools_ok": True}}))
    assert tp.update_store(lambda store: store.setdefault("b|n", {}).update(tools_ok=False) or "done") == "done"
    assert tp.load_store() == {"a|m": {"tools_ok": True}, "b|n": {"tools_ok": False}}
    tp.update_probes({"a|m": {"ok": True}})
    tp.update_probes({"b|n": {"ok": False}})
    assert tp.load_probes() == {"a|m": {"ok": True}, "b|n": {"ok": False}}, "each writer puts its own keys in"
    (tmp_path / "bench-big.json").write_text("{torn")
    assert tp.load_store() == {} and [n for n in os.listdir(str(tmp_path)) if n.startswith("bench-big.json.corrupt-")]


def test_a_file_in_a_subdirectory_of_the_planner_package_is_inside_the_scan(tmp_path):
    """The scan lists one directory of the gateway and keeps files, so `modelplan/` (the package model-plan is being split into) was
    invisible to every check above until it walked it. Armed here on a scratch tree, and on the real package."""
    deep = tmp_path / "modelplan" / "deep"
    deep.mkdir(parents=True)
    (deep / "writer.py").write_text("import os\nos.replace('a', 'b')\n")
    (tmp_path / "plain.py").write_text("X = 1\n")
    found = dict(_python_files(str(tmp_path)))
    assert "modelplan/deep/writer.py" in found and "plain.py" in found
    assert write_sites(found["modelplan/deep/writer.py"]) == [(2, "os.replace")]
    assert "modelplan/__init__.py" in dict(_python_files()), "the real package is scanned"
