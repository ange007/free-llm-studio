#!/usr/bin/env python3
"""The s4 two-version actor, one process per (revision, role).

`s4_actor.py --sha <immutable-sha> --role produce|consume --surface <s> --dir <d> [--drop k] [--additive]`

Each call runs in its own process with its own temp dir and its environment set BEFORE any rigcore/core
import: no module-level state, no host sys.path, no live store, no default hoststop can leak between the
previous version's run and the candidate's. Rigcore/core/tools are extracted from git at `<sha>` into a
fresh scratch tree, so a reader genuinely imports the code that shipped at that commit.

The isolation is not only the environment: the tools under test reach past the fixture on purpose
(`model-usage-json` shells out to `su - postgres` for the spend log and runs `/usr/local/bin/model-cooldowns`;
several tools read `/etc/litellm/{providers,config}.yaml` and the gateway's `.env`; `model-watch` puts
`/usr/local/lib/free-llm` on `sys.path` before its first import). On a live host those are the host's own
database, libraries and secrets, so each one is a boundary this actor seals - `tv2_boundary.py`, installed
before the revision's module body runs, whether the module is loaded here or in a child process. A produce
returns a receipt: which files it created, that they were not there before it ran, and how many rows it
laid down. A non-zero exit, a receipt with no file, or a reader that sees no writer's work is red.

It prints one JSON object on stdout: `{"ok": bool, "observables": {...}}` for a produce (what it wrote) or
a consume (what the reader saw), or `{"ok": false, "error": ...}` when a precondition is missing. A
non-zero exit code with no JSON is a hard failure the caller must treat as red.

`--drop <key>` models a producer that omitted a required field (the planted field removal of design s4 /
s6): the reader must refuse or lose the value. `--additive` models a producer that adds a field it
invented (expand-only): the reader must tolerate it.
"""
import argparse
import ast
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import subprocess
import sys
import tarfile
import time
import traceback

# ---------------------------------------------------------------- a stdlib the host may predate
#
# `tomllib` arrived in 3.11 and rigcore's own `core/lib/release.py` imports it at module level, so on an
# older host every surface below would fail for a reason that has nothing to do with the two versions.
# The repository's own tests make the same fallback (tests/test_modelplan_deploy_parity.py): tomli is
# the parser the stdlib was built from, so this aliases it and fakes nothing. On 3.11+ it is a no-op.
try:
    import tomllib  # noqa: F401
except ImportError:
    try:
        import tomli
        sys.modules["tomllib"] = tomli
    except ImportError:
        pass


# The host boundary stub, beside this file: it is imported before anything loads a revision's code, and it
# is what keeps a sealed run's reads, writes, library path and commands inside the run's own fixture.
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import tv2_boundary                                             # noqa: E402


# ---------------------------------------------------------------- extract the revision under test
def _tree_paths(extracted):
    """The paths a revision's own imports resolve from, in order (rig-core before core before lib)."""
    return [os.path.join(extracted, "devtools-stacks", "rig-core"),
            os.path.join(extracted, "core"),
            os.path.join(extracted, "core", "litellm"),
            os.path.join(extracted, "core", "lib"),
            os.path.join(extracted, "devtools-stacks", "host-scripts")]


def _store_table(extracted):
    """The revision's own gateway store table, read as a literal from its own source.

    It is deliberately NOT imported: `gateway_store` reads `LITELLM_CONFIG`, `LITELLM_POLICY` and
    `$FREE_LLM_LIB` at module level, and this runs before the seal, with the HOST's environment - so an
    import here would leave a module in `sys.modules` that the producers then reuse, and every write in
    the fixture would land on the host's paths. Parsing the assignment imports nothing and poisons
    nothing. {} when the revision has no such table (the caller's store env vars are then only the ones
    this file names)."""
    for relpath in ("core/litellm/gateway_store.py", "litellm/gateway_store.py"):
        path = os.path.join(extracted, relpath)
        if os.path.isfile(path):
            try:
                tree = ast.parse(_read_text(path))
            except (SyntaxError, ValueError):
                return {}
            for node in tree.body:
                if isinstance(node, ast.Assign) and any(
                        getattr(target, "id", "") == "STORES" for target in node.targets):
                    try:
                        table = ast.literal_eval(node.value)
                    except ValueError:
                        return {}
                    return table if isinstance(table, dict) else {}
            return {}
    return {}


def _registry_of(extracted):
    """The registry the revision under test ships, from its own extracted tree."""
    candidate = os.path.join(extracted, "core", "litellm", "providers-registry.json")
    return candidate if os.path.isfile(candidate) else os.path.join(extracted, "providers-registry.json")


def extract(sha, base):
    src = os.path.join(base, "src")
    os.makedirs(src, exist_ok=True)
    archive = subprocess.run(["git", "archive", sha, "devtools-stacks/rig-core", "core",
                              "devtools-stacks/host-scripts", "devtools-stacks/litellm"],
                             capture_output=True)
    if archive.returncode != 0:
        raise SystemExit("actor: cannot extract %s: %s" % (sha, archive.stderr.decode("utf-8", "replace").strip()))
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tf:
        try:
            tf.extractall(src, filter="data")
        except TypeError:
            tf.extractall(src)
    paths = _tree_paths(src)
    sys.path[:0] = paths
    return src


def _config_yaml_text():
    """The same four deployments the config fixture names, as YAML the host-redirected read returns."""
    import yaml
    return yaml.safe_dump(_config_cfg(), allow_unicode=True, sort_keys=False)


def environment(indir, extracted):
    """The whole of an actor's environment, built from scratch: a host variable a revision under test
    happens to read (a store path, a gateway address, a database URL, a notify hook) is a boundary this
    suite must stub, so the host's environment is dropped rather than inherited. What is left is the
    fixture's own paths, the extracted tree and the few variables any interpreter needs.

    Every JSON store the revision's own gateway_store table names is pointed at the fixture directory
    ITSELF - not a sub-directory of it - because the panel mirror is this same directory: the panel reads
    `usage.json`, `config.yaml` and `providers.yaml` out of its mirror, and the gateway writes them as its
    own stores, and the file a reader reads must be byte for byte the file the writer wrote. So no writer
    can lay a file down beside the host's config, no reader can pick the host's up, and the writer's store
    and the reader's mirror are one directory. `FREE_LLM_ETC` points at an empty fixture directory, so the
    host's hooks.env (which may name a notify hook) is not read at all, and the host's own config files are
    laid down as fixture copies, so a sealed read of `/etc/litellm/providers.yaml` returns the policy of the
    revision under test, not the host's."""
    hostetc = os.path.join(indir, "host", "etc", "litellm")
    etc = os.path.join(indir, "etc")
    boundary = os.path.join(indir, "boundary")
    for directory in (hostetc, etc, boundary):
        os.makedirs(directory, exist_ok=True)
    sitecustomize = os.path.join(boundary, "sitecustomize.py")
    _write_text(sitecustomize, "\n".join([
        "# the s4 gate's seal, installed before the first import of a sealed child process",
        "import importlib.util, os, sys",
        "_path = os.environ.get('TV2_BOUNDARY_MODULE', '')",
        "if _path and os.path.isfile(_path):",
        "    _spec = importlib.util.spec_from_file_location('tv2_boundary', _path)",
        "    _mod = importlib.util.module_from_spec(_spec)",
        "    sys.modules['tv2_boundary'] = _mod",
        "    _spec.loader.exec_module(_mod)",
        "    _mod.seal()",
        "",
    ]))
    env = {k: os.environ[k] for k in ("PATH", "TMPDIR", "HOME", "LANG", "LC_ALL", "TERM") if os.environ.get(k)}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["TMPDIR"] = indir
    # the run's own markers and the tree under test
    env["_TV2_SHA"] = os.environ.get("_TV2_SHA", "")
    env["_TV2_SRC"] = extracted
    env["TV2_FIXTURE"] = indir
    env["TV2_BOUNDARY_MODULE"] = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tv2_boundary.py")
    if os.environ.get("TV2_TRACEBACK"):
        env["TV2_TRACEBACK"] = os.environ["TV2_TRACEBACK"]
    # the extracted tree is where a revision under test resolves its own imports, and the boundary stub
    # directory leads it for a child process (its `sitecustomize` seals the host before the first import)
    env["PYTHONPATH"] = os.pathsep.join([boundary, os.path.dirname(os.path.abspath(__file__))] + _tree_paths(extracted))
    # the gateway's own settings: an empty fixture directory, so the host's hooks.env is never read
    env["FREE_LLM_ETC"] = etc
    env["FREE_LLM_LIB"] = os.path.join(extracted, "core", "lib")
    env["FREE_LLM_NOTICES"] = os.path.join(indir, "notices.jsonl")
    env["LITELLM_ENV"] = os.path.join(hostetc, ".env")
    # every store the revision's own table names, inside the fixture - the panel mirror is this same
    # directory, so what a reader reads is what the writer wrote
    for name, (_file, var, _opts) in sorted(_store_table(extracted).items()):
        env[var] = os.path.join(indir, _file)
    # the policy the writer writes, and the panel mirror that reads it, are one directory
    env.update({
        "STATE_PATH": os.path.join(indir, "bridge-state.json"),
        "LITELLM_CONFIG": os.path.join(indir, "config.yaml"),
        "LITELLM_POLICY": os.path.join(indir, "providers.yaml"),
        "LITELLM_PLAN_LOCK": os.path.join(indir, "plan.lock"),
        "LITELLM_MIRROR": indir,
        "RIG_TEST_SETTINGS_STORE": os.path.join(indir, "settings.json"),
        "PROVIDER_REGISTRY": _registry_of(extracted),
        "LITELLM_REGISTRY": _registry_of(extracted),
        "PROVIDER_REGISTRY_LOCAL": os.path.join(hostetc, "providers-registry.local.json"),
    })
    # the host's own config files, as fixture copies beside the run: the policy of the revision under
    # test and the same deployments the config fixture names. A sealed read of a host path lands here.
    try:
        _write_text(os.path.join(hostetc, "providers.yaml"), _git_text("devtools-stacks/litellm/providers.yaml"))
    except Exception:
        _write_text(os.path.join(hostetc, "providers.yaml"), "")
    try:
        _write_text(os.path.join(hostetc, "config.yaml"), _config_yaml_text())
    except Exception:
        _write_text(os.path.join(hostetc, "config.yaml"), "")
    _write_text(os.path.join(hostetc, ".env"), "")
    _write_text(os.path.join(etc, "hooks.env"), "")
    os.environ.clear()
    os.environ.update(env)


def run_tool(relpath, timeout=300):
    """Run one of the revision's own tools as its own process: the allowlisted environment, the fixture's
    store paths, and the host boundaries sealed before its first import (`sitecustomize` on PYTHONPATH).
    Returns the completed process; a non-zero exit is the caller's to treat as red."""
    tool = os.path.join(os.environ["_TV2_SRC"], relpath)
    env = dict(os.environ)
    return tv2_boundary.spawn([sys.executable, tool], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                              timeout=timeout, env=env)


def out(sha, relpath):
    """A tool at `relpath` (script, no .py suffix needed) loaded by an explicit SourceFileLoader."""
    path = os.path.join(os.environ["_TV2_SRC"], relpath)
    name = os.path.basename(relpath).replace("-", "_").replace(".", "_") + "_tv2"
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module            # a module whose exec mutates sys.modules (atenv) needs itself importable
    loader.exec_module(module)
    return module


def load_host(relpath, env):
    """A host script of this revision (`review-server`, `model-watch-notify`) loaded under a private name with
    `env` applied for the duration of the exec and restored after, so a module-level `os.environ.get`
    sees this run's fixture directory and nothing bleeds into the next import."""
    path = os.path.join(os.environ["_TV2_SRC"], relpath)
    name = os.path.basename(relpath).replace("-", "_").replace(".", "_") + "_tv2"
    saved = {k: os.environ.get(k) for k in env}
    os.environ.update({k: str(v) for k, v in env.items()})
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        loader.exec_module(module)
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    return module


# ---------------------------------------------------------------- per-surface producers/consumers
def settings_produce(indir, drop=None, additive=False):
    import rigcore.common.settings as s
    store = os.path.join(indir, "settings.json")
    s.STORE = s.STORE_RO = store
    s._CACHE.update(path=None, stamp=None, data={})
    # Both values are non-DEFAULT ones, and that is deliberate: `settings.write` lays a file down only
    # when a value differs from its default, so a fixture of default values would leave a produce that
    # writes nothing - a reader would then read the registry's own default and the case would prove
    # nothing. With one non-default value left after a `--drop`, the file is there and the dropped field
    # is gone from it, which is the omission this gate has to catch.
    changes = {"rooms.max_running": 3, "dispatch.mode": "off"}
    if drop:
        changes.pop(drop, None)
    if additive:
        changes["_candidate_new_setting"] = 1        # a key the other version's SETTINGS registry does not name
    fresh = _fresh(store)
    s.write(changes, who="s4-producer")
    return _receipt(indir, store, _read_json(store), fresh, keys=sorted(changes))


def settings_consume(indir):
    import rigcore.common.settings as s
    store = os.path.join(indir, "settings.json")
    s.STORE = s.STORE_RO = store
    s._CACHE.update(path=None, stamp=None, data={})
    return {"rooms.max_running": s.get("rooms.max_running"),
            "dispatch.mode": s.get("dispatch.mode"),
            "history_keys": [h.get("key") for h in s.history()],
            "values_keys": sorted(s.values().keys()),
            "on_disk": os.path.isfile(store)}


def bridge_produce(indir, drop=None, additive=False):
    import rigcore.common.state as st
    doc = {"bindings": {"topic-1": {"topic": 1, "chat": "111"}}, "rooms": {"c1": {"state": "working"}}, "tg_offset": 5}
    if drop:
        doc.pop(drop, None)
    if additive:
        doc["_candidate_new_section"] = {"note": "a MERGE_SECTION the other version never wrote"}
    artifact = os.environ["STATE_PATH"]
    fresh = _fresh(artifact)
    st.save_state(doc)
    return _receipt(indir, artifact, _read_json(artifact), fresh, keys=sorted(doc))


def bridge_consume(indir):
    import rigcore.common.state as st
    got = st.load_state()
    return {"bindings": got.get("bindings"), "tg_offset": got.get("tg_offset"),
            "rooms_present": "rooms" in got, "keys": sorted(got.keys()),
            "on_disk": os.path.isfile(os.environ["STATE_PATH"])}


def policy_produce(indir, drop=None, additive=False):
    import gateway_store
    text = _git_text("devtools-stacks/litellm/providers.yaml")
    if drop:
        # a producer that stopped writing a whole required top-level section
        lines = [ln for ln in text.splitlines(True)]
        here, keep = [], []
        section = drop
        for ln in lines:
            if ln.startswith(section + ":"):
                here = True
                continue
            if here and ln[:1].isspace():
                continue
            here = False
            keep.append(ln)
        text = "".join(keep)
    artifact = os.path.join(indir, "providers.yaml")
    fresh = _fresh(artifact)
    result = gateway_store.write_policy(text, why="s4-producer")
    if additive:
        text2 = _git_text("devtools-stacks/litellm/providers.yaml") + "\n# an additive top-level key the other version never wrote\nbrand_new_top_key: 1\n"
        gateway_store.write_policy(text2, why="s4-producer-additive")
    doc = _read_yaml(artifact) or {}
    return _receipt(indir, artifact, doc, fresh,
                    write_return=result, top_keys=sorted(doc.keys()),
                    provider_rpm_keys=sorted((doc.get("provider_rpm") or {}).keys()),
                    additive_added=additive)


def policy_consume(indir):
    import rigcore.panel.now as now
    pol = now.read_policy(indir)
    return {"top_keys": sorted(pol.keys()),
            "provider_rpm": (pol.get("provider_rpm") or {}),
            "panel_room_quiet": (pol.get("panel") or {}).get("room_quiet_min"),
            "on_disk": os.path.isfile(os.path.join(indir, "providers.yaml"))}


def guard_produce(indir, drop=None, additive=False):
    import gateway_store as gs
    mg = out(None, "core/litellm/model-guard")
    mg.POLICY = os.path.join(indir, "providers.yaml")
    artifact = gs.store_path("guard")
    fresh = _fresh(artifact)
    _write_text(os.path.join(indir, "providers.yaml"), _git_text("devtools-stacks/litellm/providers.yaml"))
    doc = mg.write_state({}, {"code": {"verdict": "ok", "model": "m"}}, [], 0, "", "")
    produced = _read_json(artifact) or {}
    if drop:
        produced.pop(drop, None)
        _write_json(artifact, produced)
    if additive:
        produced["_candidate_new_guard_field"] = {"note": "the producer added a field beyond the contract"}
        _write_json(artifact, produced)
    return _receipt(indir, artifact, produced, fresh, write_return=doc,
                    version=produced.get("version"), lanes=sorted((produced.get("lanes") or {}).keys()))


def guard_consume(indir):
    import gateway_store as gs
    import rigcore.common.laneroles as lr
    guard = gs.store_path("guard")
    doc = lr.read_doc([guard])
    published = lr.published(doc)
    return {"version": doc.get("version"), "has_lanes_key": "lanes" in doc,
            "published_lanes": sorted(published.keys()),
            "readable": bool(doc), "on_disk": os.path.isfile(guard)}


def usage_produce(indir, drop=None, additive=False):
    """The real `model-usage-json`: a gateway tool, run as its own process with the host sealed before
    its first import, writing the store's own usage.json (the gateway's store and the panel mirror are
    one directory here, so what the reader reads is byte for byte what the producer wrote). The spend log
    and the router's cooldown list are its two external boundaries, and both are stubbed with fixture
    rows in the shapes the tool's own statements select (`tv2_boundary.SPEND_ROWS`), so the rows a reader
    sees are fixture rows the writer really carried, not the live gateway's."""
    import gateway_store
    target = gateway_store.store_path("usage")
    fresh = _fresh(target)
    gateway_store.write_policy(_git_text("devtools-stacks/litellm/providers.yaml"), why="s4-seed")
    done = run_tool("core/litellm/model-usage-json")
    if done.returncode != 0:
        raise RuntimeError("model-usage-json exited %d: %s"
                           % (done.returncode, (done.stderr or done.stdout)[-200:]))
    produced = _read_json(target) or {}        # a write the producer skipped is data: see watch_produce
    if drop:
        produced.pop(drop, None)
        _write_json(target, produced)
    if additive:
        produced["_candidate_new_usage_field"] = {"note": "a field beyond the contract, expand-only"}
        _write_json(target, produced)

    def _rows(window):
        return len((produced.get(window) or {}).get("rows") or [])

    return _receipt(indir, target, produced, fresh,
                    version=produced.get("version"), top_keys=sorted(produced.keys()),
                    written_type=type(produced.get("written")).__name__,
                    spend_rows=_rows("hour") + _rows("day"),
                    producer_tail=(done.stdout or "")[-90:])


def usage_consume(indir):
    """The panel's real reader: `dash_tables.usage_snapshot()` - one read, one version check, one set
    of field names (docs/contract.md §6). `_legacy_panel` is review-server's own globals (the
    migration shim); binding a namespace that names the two things this reader reaches through it is
    stubbing the boundary, not the behaviour under test, which is the version check and the rename.

    `refusal_sentence` is the reader's own words when it will not read the file, and `forwarded` says
    the file's own carrier fields came through: the producer's `error` field is deliberately NOT the
    signal, because that text names whatever the host's own `su`/psql said. `spend_rows` is the spend log
    the reader really received - the fixture rows the producer carried, which is what makes the version
    check a comparison of two revisions and not of two empty files."""
    from rigcore import _legacy_panel
    _legacy_panel.bind({"MIRROR": indir, "cached": lambda name, ttl, fn: fn()})
    import rigcore.panel.dash_tables as dt
    snap = dt.usage_snapshot()
    rows = snap.get("allowances") or []
    limits_rows = (snap.get("limits") or {}).get("rows") or []
    spend = [str(row.get("served") or row.get("model") or "") for window in ("hour", "day")
             for row in ((snap.get(window) or {}).get("rows") or [])]
    return {"version": snap.get("version"), "error": str(snap.get("error") or ""),
            "age_minutes": snap.get("age_minutes"),
            "refusal_sentence": "refuses to guess" in str(snap.get("error") or ""),
            "forwarded": all(k in snap for k in ("history", "cooldowns", "written")),
            "allowances_n": len(rows), "limits_rows_n": len(limits_rows),
            "spend_rows": spend,
            "auto_routed_seen": any("auto_routed" in r for r in rows),
            "enabled_gone": not any("enabled" in r for r in rows)}


# ---------------------------------------------------------------- per-surface producers/consumers
def _config_cfg(with_router_settings=True, hops=2):
    """A written config: four deployments and the fallback ORDER `dash_queues` reads out of it. The
    route for the seam's rows is a documentation address (RFC 5737) and the master key is a placeholder
    that no key-shape scanner names - nothing here reads it, so it carries nothing worth masking.
    Every name a chain points at is a deployment, because `write_config` prunes a link that is not
    (`prune_chain_links`) - a fixture that left one out would be testing the pruner, not the reader."""
    fallbacks = [{"code": ["code-fb1", "code-fb2"][:hops]}, {"review": ["review-fb1"]}]
    cfg = {"model_list": [
        {"model_name": "code", "litellm_params": {"model": "openrouter/code-x", "api_base": "https://203.0.113.10/v1"}},
        {"model_name": "code-fb1", "litellm_params": {"model": "groq/code-y", "api_base": "https://203.0.113.11/v1"}},
        {"model_name": "code-fb2", "litellm_params": {"model": "cerebras/code-z", "api_base": "https://203.0.113.12/v1"}},
        {"model_name": "review", "litellm_params": {"model": "openrouter/review-x", "api_base": "https://203.0.113.13/v1"}},
        {"model_name": "review-fb1", "litellm_params": {"model": "groq/review-y", "api_base": "https://203.0.113.14/v1"}}],
        "general_settings": {"master_key": "fixture-master-key-not-real"}}
    if with_router_settings:
        cfg["router_settings"] = {"fallbacks": fallbacks}
    return cfg


def _gateway_rows():
    """What the running gateway answers on `/model/info`: the one external boundary of this surface, stubbed
    (the rows carry a documentation address). Everything above it - `gateway_deployments`, `heads_of`,
    `_entries` - is the real code."""
    return [{"model_name": "code", "litellm_params": {"model": "openrouter/code-x", "api_base": "https://203.0.113.10/v1"}},
            {"model_name": "code-fb1", "litellm_params": {"model": "groq/code-y", "api_base": "https://203.0.113.11/v1"}},
            {"model_name": "code-fb2", "litellm_params": {"model": "cerebras/code-z", "api_base": "https://203.0.113.12/v1"}},
            {"model_name": "review", "litellm_params": {"model": "openrouter/review-x", "api_base": "https://203.0.113.13/v1"}},
            {"model_name": "review-fb1", "litellm_params": {"model": "groq/review-y", "api_base": "https://203.0.113.14/v1"}}]


def config_produce(indir, drop=None, additive=False):
    """The real `gateway_store.write_config`: validated, backed up and installed under the fixture path, so
    the reader reads a config a real writer really laid down. `--drop router_settings` is a producer that
    stopped writing the section; `--drop hops` one that stopped writing a fallback hop."""
    import gateway_store
    artifact = os.path.join(indir, "config.yaml")
    fresh = _fresh(artifact)
    cfg = _config_cfg(with_router_settings=drop != "router_settings", hops=1 if drop == "hops" else 2)
    if additive:
        cfg["_candidate_new_top_key"] = {"note": "a top-level key the other version never wrote"}
    text = gateway_store.write_config(cfg, why="s4-producer", path=artifact)
    return _receipt(indir, artifact, cfg, fresh, chars=len(text), top_keys=sorted(cfg.keys()),
                    fallbacks=(cfg.get("router_settings") or {}).get("fallbacks"))


def config_consume(indir):
    from rigcore import _legacy_panel
    _legacy_panel.bind({"MIRROR": indir, "cached": lambda name, ttl, fn: fn()})
    import rigcore.panel.dash_tables as dt
    dt._stores.gateway_deployments = _gateway_rows            # the live `/model/info` answer, stubbed
    snap = dt.dash_queues()
    return {"chains": snap.get("chains"), "deployments": snap.get("deployments"),
            "main": snap.get("main"), "age_hours": snap.get("age_hours"),
            "error": snap.get("error", ""), "keys": sorted(snap.keys()),
            "on_disk": os.path.isfile(os.path.join(indir, "config.yaml"))}


def _health_gather(routes):
    """The spend-log seam of `model-health` (its Postgres read does not exist here): one window, every route,
    the client faults counted by window so a reader can see which window it is looking at."""
    def gather(minutes):
        return ({key: dict(counters) for key, counters in routes.items()},
                {"count": minutes // 10, "reasons": {"x 400": minutes // 10}}, "")
    return gather


def health_produce(indir, drop=None, additive=False):
    """The real `model-health.main()`: the spend log and the traffic split are the seams (fixtures), and what
    follows them - the per-route record, the rest decision, `write_atomic` and `gateway_store.write_json` -
    is the real producer. `--no-rest` is the ratings-only run this gate asks for; no restart, no notice."""
    import gateway_store
    health = out(None, "core/litellm/model-health")
    now = int(time.time())
    routes = {"prov|model-a": {"ok": 50, "kinds": {}, "ceiling": 0, "answers": 40, "tiny": 0, "completion_sum": 120.0},
              "prov|model-b": {"ok": 10, "kinds": {"400": 40}, "ceiling": 0, "answers": 10, "tiny": 6, "completion_sum": 30.0}}
    health.gather = _health_gather(routes)
    health.purposes_from_log = lambda hours=None: ({"work": 40, "liveness": 6, "bench": 2}, "")
    # a previous pass resting the broken route: the reader's first order rule comes from the producer's own
    # carry, not from a fixture the test invents
    health.load_previous = lambda: {"prov|model-b": {"rest_until": now + 600, "rest_reason": "a previous pass rested it",
                                                    "rest_day": health.day_window.key_in(None, now), "rests_today": 1}}
    health.say = health.say_purposes = health.notify_purposes = lambda *a, **k: None
    target = gateway_store.store_path("health")
    fresh = _fresh(target)
    argv = sys.argv
    sys.argv = ["model-health", "--no-rest"]
    try:
        code = health.main()
    finally:
        sys.argv = argv
    target = gateway_store.store_path("health")
    produced = _read_json(target) or {}    # a write the producer skipped is data: see watch_produce
    if drop:
        produced.pop(drop, None)
        _write_json(target, produced)
    if additive:
        produced["_candidate_new_health_field"] = {"note": "a field beyond the contract, expand-only"}
        _write_json(target, produced)
    return _receipt(indir, target, produced, fresh, rc=code,
                    version=produced.get("version"),
                    routes=sorted((produced.get("routes") or {}).keys()),
                    top_keys=sorted(produced.keys()), rested=sorted((produced.get("rest") or {}).keys()))


_WATCH_PROBLEM = "lane code: its primary model is gone"


def watch_produce(indir, drop=None, additive=False):
    """The real `model-watch.write_report`: the measurement is the part that needs a live gateway, and this is
    the one function that writes the contract file, called with fixture rows so the reader reads a report a
    real writer really wrote."""
    watch = out(None, "core/litellm/model-watch")
    watch.REPORT = os.path.join(indir, "watch-report.json")       # the file the writer writes, relocated
    fresh = _fresh(watch.REPORT)
    watch.write_report([_WATCH_PROBLEM], ["spent 12 of 20 today"], {"code": "code"}, False, [], False)
    # A producer that wrote nothing is data, not a crash: the mutation suite's whole question is what the
    # other version's reader says then, and the actor's job is to report what is on disk. Whether a missing
    # artifact is red is the CALLER's receipt check (`on_disk`), which the two-version cases require.
    produced = _read_json(watch.REPORT) or {}
    if drop:
        produced.pop(drop, None)
        _write_json(watch.REPORT, produced)
    if additive:
        produced["_candidate_new_report_field"] = {"note": "a field beyond the contract, expand-only"}
        _write_json(watch.REPORT, produced)
    return _receipt(indir, watch.REPORT, produced, fresh,
                    version=produced.get("version"), problems=produced.get("problems"),
                    top_keys=sorted(produced.keys()))


def watch_consume(indir):
    """The real `model-watch-notify` reader: it reads the report, checks its version and shape, and only then
    calls the one channel. The channel is stubbed (a script that records the notice and exits 0); `SEEN` is
    relocated so nothing is written under /var/lib."""
    stub = os.path.join(indir, "rig-notify-stub")
    notice = os.path.join(indir, "notice.log")
    _write_text(stub, "#!/bin/sh\nprintf '%s\\n' \"$*\" > " + notice + "\ncat >> " + notice + "\nexit 0\n")
    os.chmod(stub, 0o700)
    notify = load_host("devtools-stacks/host-scripts/model-watch-notify",
                       {"MODEL_WATCH_REPORT": os.path.join(indir, "watch-report.json"),
                        "RIG_NOTIFY": stub})
    notify.SEEN = os.path.join(indir, "notified.json")            # the day-told record, relocated
    argv, out_buf = sys.argv, io.StringIO()
    sys.argv = ["model-watch-notify"]
    try:
        with contextlib.redirect_stdout(out_buf):
            code = notify.main()
    finally:
        sys.argv = argv
    notice = _read_text(os.path.join(indir, "notice.log"), "")
    return {"rc": code, "said": out_buf.getvalue().strip()[-200:],
            "noticed_the_problem": _WATCH_PROBLEM in notice,
            "notice_kind": [ln for ln in notice.splitlines() if "--kind" in ln],
            "seen_written": os.path.exists(os.path.join(indir, "notified.json")),
            "notice_written": bool(notice), "on_disk": os.path.isfile(os.path.join(indir, "watch-report.json"))}


def _review_env(indir):
    """What a `review-server` load needs with no live host behind it: the recipe the repository's own tests
    use (tests/conftest.py, load_review_server), pointed at this run's fixture directory."""
    base = os.path.join(indir, "review")
    return {"RIG_GOAL_DIR": os.path.join(base, "snapshots"), "REVIEW_DIR": os.path.join(base, "reviews"),
            "PROJECTS_ROOT": os.path.join(base, "projects"), "PANEL_STATE": os.path.join(base, "panel-state"),
            "PANEL_STATIC": os.path.join(base, "static"), "CANVAS_URL": "http://127.0.0.1:1",
            "REVIEW_PORT": "0", "BRIDGE_STATE": os.path.join(indir, "bridge-state.json"),
            "AUTODISPATCH_STATE": os.path.join(base, "autodispatch"), "LITELLM_MIRROR": indir,
            "APPHOST": "198.51.100.10", "PANEL_NOTIFY_BIN": os.path.join(base, "no-such-rig-notify")}


def health_consume(indir):
    """The real panel reader `review-server.dash_routes()`: one version check, one row per route, ordered
    resting first and then by what answers least."""
    review = load_host("devtools-stacks/host-scripts/review-server", _review_env(indir))
    keys = getattr(review, "room_keys", None)                     # its own live gateway boundary
    if keys is not None:
        keys.GATEWAY, keys.TOKEN_FILE = "http://127.0.0.1:9", os.path.join(indir, "not-a-real-key")
    out = review.dash_routes()
    out["on_disk"] = os.path.isfile(os.environ.get("HEALTH_FILE", "")) if os.environ.get("HEALTH_FILE") else None
    return out


SURFACES = {
    "settings": (settings_produce, settings_consume),
    "bridge": (bridge_produce, bridge_consume),
    "policy-providers": (policy_produce, policy_consume),
    "guard": (guard_produce, guard_consume),
    "usage-json": (usage_produce, usage_consume),
    "config-yaml": (config_produce, config_consume),
    "health": (health_produce, health_consume),
    "watch-report": (watch_produce, watch_consume),
}


# ---------------------------------------------------------------- small io helpers (stdlib only)
def _fresh(path):
    """A receipt the writer can carry: the artifact was not there before this writer ran, so what the
    reader reads is this writer's own work and not a leftover of an earlier case or of the host."""
    return not os.path.exists(path)


def _receipt(indir, artifact, produced, fresh, **extra):
    """What a produce returns beside its own numbers: the file it wrote, that the file was new when it
    started, and that the file is on disk now. A reader that finds nothing to read means this receipt lied."""
    return dict(extra, artifact=os.path.relpath(artifact, indir), fresh=bool(fresh),
                on_disk=os.path.isfile(artifact))


def _read_text(path, default=None):
    try:
        with io.open(path, encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return default


def _read_json(path, default=None):
    try:
        with io.open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def _read_yaml(path, default=None):
    import yaml
    try:
        with io.open(path, encoding="utf-8") as fh:
            return yaml.safe_load(fh)
    except (OSError, ValueError):
        return default


def _write_json(path, value):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with io.open(path, "w", encoding="utf-8") as fh:
        json.dump(value, fh, ensure_ascii=False, indent=1)


def _write_text(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with io.open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _git_text(relpath, ref=None):
    """The bytes of a file at the revision under test (its own SHA), or at an explicit ref."""
    ref = ref or os.environ.get("_TV2_SHA", "HEAD")
    done = subprocess.run(["git", "show", "%s:%s" % (ref, relpath)], capture_output=True)
    return done.stdout.decode("utf-8", "replace")


@contextlib.contextmanager
def _mutated_source(a):
    """One producer source file, rewritten in the extracted scratch tree and restored afterwards
    (the tree is reused across the session, so a mutation that leaked would poison the next test).
    This is the producer MUTATION of design step 4: the line that writes a required contract field is
    commented out in the producer's own code, and the real producer is run again - not a test literal,
    and not a hand-written file."""
    path = os.path.join(os.environ["_TV2_SRC"], a.mutate_src)
    if not a.mutate_old:
        yield None
        return
    with io.open(path, encoding="utf-8") as fh:
        original = fh.read()
    if original.count(a.mutate_old) != 1:
        raise RuntimeError("the mutation target %r occurs %d times in %s (expected exactly 1)"
                           % (a.mutate_old[:40], original.count(a.mutate_old), a.mutate_src))
    with io.open(path, "w", encoding="utf-8") as fh:
        fh.write(original.replace(a.mutate_old, a.mutate_new))
    try:
        yield path
    finally:
        with io.open(path, "w", encoding="utf-8") as fh:
            fh.write(original)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sha", required=True)
    ap.add_argument("--role", required=True, choices=("produce", "consume"))
    ap.add_argument("--surface", required=True, choices=sorted(SURFACES))
    ap.add_argument("--dir", required=True)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--src-dir", dest="src_dir", default="",
                    help="reuse an already-extracted tree for this SHA (same revision, copied once); empty extracts it")
    ap.add_argument("--mutate-src", dest="mutate_src", default="",
                    help="relpath inside the tree of a producer source file to mutate before running it")
    ap.add_argument("--mutate-old", dest="mutate_old", default="")
    ap.add_argument("--mutate-new", dest="mutate_new", default="")
    ap.add_argument("--drop", default=None)
    ap.add_argument("--additive", action="store_true")
    a = ap.parse_args()

    os.chdir(a.repo)
    base = os.path.join(a.dir, "work")
    os.makedirs(base, exist_ok=True)
    if a.src_dir:
        extracted = a.src_dir
        paths = _tree_paths(extracted)
        sys.path[:0] = paths
    else:
        extracted = extract(a.sha, base)
    os.environ["_TV2_SHA"] = a.sha
    os.environ["_TV2_SRC"] = extracted
    environment(a.dir, extracted)

    produce, consume = SURFACES[a.surface]
    emit = io.StringIO()
    try:
        # Sealed for the whole role: a module the actor loads here (`model-watch`, `model-health`,
        # `model-guard`, `review-server`, `model-watch-notify`) reads the host's own config files, the
        # registry and the gateway env at module level, and puts `/usr/local/lib/free-llm` on `sys.path`.
        # A tool run as its own process seals itself through `sitecustomize` (`run_tool`).
        with tv2_boundary.sealed(a.dir):
            with contextlib.redirect_stdout(emit):    # a tool's own prints are data, not the payload
                if a.role == "produce":
                    with _mutated_source(a) as mutated:
                        result = {"ok": True, "produced": produce(a.dir, drop=a.drop, additive=a.additive),
                                  "source_mutated": bool(mutated)}
                else:
                    result = {"ok": True, "observables": consume(a.dir)}
    except Exception as error:                          # noqa: BLE001 - the reader refusing IS data, printed not raised
        result = {"ok": False, "error": "%s: %s" % (type(error).__name__, error)}
        if os.environ.get("TV2_TRACEBACK"):
            result["traceback"] = traceback.format_exc()[-1500:]
    # Kept by lines, not by a character window: a window of N characters can chop the START of a single
    # long line, and the line that carries the writer's own marker embeds its own path. Measured 2026-12-01
    # on the release host, where the report line ran 203 characters against the old 200 and the chopped
    # `report:` marker made the writer-ran case fail on a writer that had run.
    result["stdout"] = "\n".join(emit.getvalue().splitlines()[-10:])
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()