"""A config write must never leave the running proxy pointing a chain at a name nothing serves (stable lanes, 2026-10-11).

LiteLLM 1.99.0 on 104 (`proxy_server.py` `_update_llm_router`) runs a reconcile every 30 s. It re-reads its config
file, deletes each router row whose id (a hash of `model_name` and params, less timeout/rpm/tpm) the file no longer
has, never adds a row back, and re-applies `fallbacks`, `context_window_fallbacks` and `model_group_alias`. Measured
2026-10-11 00:12:48: a planner write sat in config.yaml waiting up to 150 s for its restart. In that gap the
reconcile deleted the renamed `-fbN` rows and the fallbacks named groups nothing served: `400 Invalid model name`.

`Proxy` below is that reconcile and nothing else. It is the proof that:
  * a write that needs a restart reaches the file the proxy reconciles (`config.running.yaml`) as its removals alone:
    no row the proxy lacks, no chain naming one;
  * a dropped link, with the names kept (`link_names`), reaches it at once, and the new chain is served;
  * `litellm-reload` does not restart for the second and does for the first.
"""
import copy
import hashlib
import json
import os
import sys

import yaml

import conftest

LITELLM = conftest.GATEWAY_DIR
sys.path.insert(0, LITELLM)
import gateway_store                                                     # noqa: E402

LIVE = ("fallbacks", "context_window_fallbacks", "model_group_alias")    # Router.update_settings' allowed list, these three


class Proxy:
    """The running router as the 30 s reconcile leaves it. Started from one config; `reconcile` is one pass."""

    def __init__(self, cfg):
        self.rows = {self.id(row): str(row["model_name"]) for row in cfg["model_list"]}
        self.settings = copy.deepcopy(cfg.get("router_settings") or {})

    @staticmethod
    def id(row):
        """Router.generate_model_id (router.py:7603) under live_timeout.keep_ids_stable: name, then params in order."""
        parts = [str(row["model_name"])]
        for key, value in (row.get("litellm_params") or {}).items():
            if key not in ("timeout", "rpm", "tpm"):
                parts += [key, value if isinstance(value, str) else json.dumps(value)]
        return hashlib.sha256("".join(parts).encode()).hexdigest()

    def reconcile(self, cfg):
        wanted = {self.id(row) for row in cfg.get("model_list") or []}
        self.rows = {key: name for key, name in self.rows.items() if key in wanted}       # deleted, never added
        for key in LIVE:
            if key in (cfg.get("router_settings") or {}):
                self.settings[key] = copy.deepcopy(cfg["router_settings"][key])

    def unserved(self):
        """Names a chain sends a request to that no row and no alias answers: each is a `400 Invalid model name`."""
        served = set(self.rows.values()) | set(self.settings.get("model_group_alias") or {})
        named = {str(name) for row in self.settings.get("fallbacks") or [] for head, links in row.items()
                 for name in [head] + list(links)}
        return sorted(named - served)

    def chain(self, lane):
        return next((row[lane] for row in self.settings.get("fallbacks") or [] if lane in row), [])


def _row(name, model):
    return {"model_name": name, "litellm_params": {"model": model, "api_key": "os.environ/K", "timeout": 120}}


def _lane(models, names=None):
    """`code` headed by models[0], its links named `names` (default by position), chain rows for every link."""
    names = names or ["code-fb%d" % n for n in range(1, len(models))]
    rows = [_row("code", models[0])] + [_row(name, model) for name, model in zip(names, models[1:])]
    fallbacks = [{"code": list(names)}] + [{name: list(names[i + 1:])} for i, name in enumerate(names) if names[i + 1:]]
    return {"model_list": rows, "router_settings": {"fallbacks": fallbacks}}


def _install(tmp_path, cfg):
    """config.yaml and the running copy, as after a restart onto `cfg`."""
    path = str(tmp_path / "config.yaml")
    gateway_store.write_config(cfg, "start", path=path, before={}, lanes=())
    assert gateway_store.publish(path, force=True)
    return path


def _running(path):
    return yaml.safe_load(open(gateway_store.running_path(path), encoding="utf-8"))


START = ["p/a", "p/b", "p/c", "p/d"]                                     # code, code-fb1 b, code-fb2 c, code-fb3 d


def test_the_measured_hazard_a_renumbered_chain_reconciled_before_its_restart():
    """What happened before: the reconcile read config.yaml itself while a renumbered write waited for its restart."""
    proxy = Proxy(_lane(START))
    proxy.reconcile(_lane(["p/a", "p/b", "p/d"]))                         # c dropped, d renamed code-fb3 -> code-fb2
    assert proxy.unserved() == ["code-fb2"], "the renamed row is deleted and never added: a dangling chain"


def test_a_write_that_needs_a_restart_reaches_the_running_copy_as_its_removals(tmp_path):
    path = _install(tmp_path, _lane(START))
    proxy = Proxy(_running(path))
    gateway_store.write_config(_lane(["p/a", "p/b", "p/d"]), "model-plan", path=path, preserve_order=False)
    assert yaml.safe_load(open(path, encoding="utf-8"))["model_list"][2]["litellm_params"]["model"] == "p/d"
    proxy.reconcile(_running(path))
    assert proxy.unserved() == [] and proxy.chain("code") == ["code-fb1"]
    assert sorted(proxy.rows.values()) == ["code", "code-fb1"], \
        "the removed rows are gone and the chain is shorter; the row that replaces c under the name code-fb2 waits for its restart"


def test_removals_go_live_beside_an_addition_and_the_addition_waits(tmp_path):
    path = _install(tmp_path, _lane(START))
    proxy = Proxy(_running(path))
    gateway_store.write_config(_lane(["p/a", "p/b", "p/d", "p/e"], ["code-fb1", "code-fb3", "code-fb4"]), "model-plan",
                               path=path, preserve_order=False)
    assert gateway_store.needs_restart(_running(path), gateway_store.load_config(path)), "the addition still waits"
    proxy.reconcile(_running(path))
    assert sorted(proxy.rows.values()) == ["code", "code-fb1", "code-fb3"], "c is gone, e is not served yet"
    assert proxy.unserved() == [] and proxy.chain("code") == ["code-fb1", "code-fb3"], "no link names the row to come"
    assert not any("code-fb4" in str(v) for v in _running(path)["router_settings"]["fallbacks"])
    gateway_store.publish(path, force=True)                                # the restart's ExecStartPre
    assert _running(path) == gateway_store.load_config(path)


def test_a_dropped_link_keeps_the_names_and_is_served_at_once(tmp_path):
    path = _install(tmp_path, _lane(START))
    proxy = Proxy(_running(path))
    before = gateway_store.load_config(path)
    members = [_row("code", "p/b"), _row("code", "p/d")]                  # the planner's new links: c is gone
    names = gateway_store.link_names(before, "code", members)
    assert names == ["code-fb1", "code-fb3"], "d keeps its name: no row behind the dropped link is renamed"
    gateway_store.write_config(_lane(["p/a", "p/b", "p/d"], names), "model-plan", path=path, preserve_order=False)
    assert _running(path) == gateway_store.load_config(path), "nothing here needs a restart: copied at once"
    proxy.reconcile(_running(path))
    assert proxy.unserved() == [] and proxy.chain("code") == ["code-fb1", "code-fb3"]
    assert sorted(proxy.rows.values()) == ["code", "code-fb1", "code-fb3"], "the dropped row is gone, nothing renamed"


def test_link_names_give_a_newcomer_the_lowest_free_number_and_keep_the_rest():
    before = _lane(START)
    rows = lambda *models: [_row("code", m) for m in models]              # noqa: E731
    assert gateway_store.link_names(before, "code", rows("p/b", "p/e", "p/d")) == ["code-fb1", "code-fb2", "code-fb3"]
    assert gateway_store.link_names(before, "code", rows("p/e", "p/b")) == ["code-fb2", "code-fb1"]
    assert gateway_store.link_names({}, "code", rows("p/b", "p/c")) == ["code-fb1", "code-fb2"]


def test_the_chain_is_read_from_the_fallbacks_row_not_from_the_numbers():
    cfg = _lane(["p/a", "p/d", "p/b"], ["code-fb3", "code-fb1"])
    chain, _ = gateway_store.lane_chain(cfg, "code")
    assert [row["litellm_params"]["model"] for row in chain] == ["p/a", "p/d", "p/b"]
    assert not gateway_store.reordered_lanes(cfg, _lane(["p/a", "p/b"], ["code-fb1"])), "a removal is not a reorder"


def test_only_new_rows_and_settings_outside_the_live_keys_need_a_restart():
    start = _lane(START)
    aliased = copy.deepcopy(start)
    aliased["router_settings"]["model_group_alias"] = {}         # present: its value is live, its presence is not
    retimed = copy.deepcopy(aliased)
    retimed["model_list"][1]["litellm_params"]["timeout"] = 300
    retimed["router_settings"]["model_group_alias"] = {"lane": "code"}
    assert not gateway_store.needs_restart(aliased, retimed)
    assert not gateway_store.needs_restart(start, _lane(["p/a", "p/b", "p/d"], ["code-fb1", "code-fb3"]))
    assert gateway_store.needs_restart(start, _lane(["p/a", "p/b", "p/c", "p/d", "p/e"]))
    other = copy.deepcopy(start)
    other["router_settings"]["content_policy_fallbacks"] = [{"code": ["code-fb1"]}]   # not re-applied by the proxy
    assert gateway_store.needs_restart(start, other)


def test_a_row_whose_params_were_only_reordered_is_a_new_id():
    """Router.generate_model_id hashes litellm_params in insertion order: the reconcile deletes the old id."""
    start = _lane(START)
    reordered = copy.deepcopy(start)
    params = reordered["model_list"][1]["litellm_params"]
    reordered["model_list"][1]["litellm_params"] = dict(reversed(list(params.items())))
    assert gateway_store.needs_restart(start, reordered)
    proxy = Proxy(start)
    proxy.reconcile(reordered)
    assert proxy.unserved() == ["code-fb1"], "the model of the reconcile agrees: the reordered row is gone"


def test_dropping_a_live_key_entirely_is_a_restart():
    """update_settings skips an absent key, so the old value stays until a restart."""
    start = _lane(START)
    start["router_settings"]["model_group_alias"] = {"lane": "code"}
    start["router_settings"]["context_window_fallbacks"] = [{"code": ["code-fb1"]}]
    for key in ("model_group_alias", "context_window_fallbacks", "fallbacks"):
        dropped = copy.deepcopy(start)
        del dropped["router_settings"][key]
        assert gateway_store.needs_restart(start, dropped), key
    emptied = copy.deepcopy(start)
    emptied["router_settings"]["model_group_alias"] = {}
    assert not gateway_store.needs_restart(start, emptied), "an emptied value is applied by the proxy itself"


# ------------------------------------------------------------------------------------------------ litellm-reload
class _Result:
    def __init__(self, stdout=""):
        self.stdout, self.stderr, self.returncode = stdout, "", 0


def _reload_after_restart_onto(litellm_reload, monkeypatch, cfg):
    """config.yaml, its running copy and the reload state exactly as `litellm-reload` leaves them after a restart."""
    path = litellm_reload.CONFIG
    gateway_store.write_config(cfg, "start", path=path, before={}, lanes=())
    gateway_store.publish(path, force=True)
    parts = litellm_reload.digest_parts()
    litellm_reload.save({"hash": litellm_reload.digest(), "parts": parts, "rows": sorted(litellm_reload.config_rows(path)),
                         "digest_version": litellm_reload.DIGEST_VERSION, "restarted_at": 0})
    restarted = []

    def run(argv, **kwargs):
        if argv[:2] == ["systemctl", "restart"]:
            restarted.append(True)
        return _Result()
    monkeypatch.setattr(litellm_reload.subprocess, "run", run)
    monkeypatch.setattr(litellm_reload, "names_served", lambda: {"code", "code-fb1", "code-fb2", "code-fb3", "code-fb4"})
    monkeypatch.setattr(litellm_reload, "requests_in_flight", lambda: 0)
    monkeypatch.setattr(litellm_reload, "lanes_missing_from_router", lambda: [])
    monkeypatch.setattr(litellm_reload, "ready", lambda seconds: True)
    monkeypatch.setattr(litellm_reload, "LIVE_ASK_GAP", 0)       # a live apply asks the proxy 3 times, 5 s apart, before it gives up: 10 s of nothing per run
    monkeypatch.setattr(sys, "argv", ["litellm-reload", "--now", "--why", "model-plan"])
    return path, restarted


def test_a_dropped_link_is_no_restart(litellm_reload, monkeypatch):
    path, restarted = _reload_after_restart_onto(litellm_reload, monkeypatch, _lane(START))
    gateway_store.write_config(_lane(["p/a", "p/b", "p/d"], ["code-fb1", "code-fb3"]), "model-plan", path=path,
                               preserve_order=False)
    assert litellm_reload.main() == 0
    assert not restarted


def test_a_new_row_is_a_restart_and_is_recorded_as_held(litellm_reload, monkeypatch):
    path, restarted = _reload_after_restart_onto(litellm_reload, monkeypatch, _lane(START))
    gateway_store.write_config(_lane(START + ["p/e"]), "model-plan", path=path, preserve_order=False)
    assert litellm_reload.rows_not_held(litellm_reload.load()), "the running proxy does not hold code-fb4"
    assert litellm_reload.main() == 0
    assert restarted
    gateway_store.publish(path, force=True)                                # what the unit's ExecStartPre does
    assert litellm_reload.rows_not_held(litellm_reload.load()) == []


def test_a_row_removed_live_and_written_back_is_a_restart(litellm_reload, monkeypatch):
    """The reconcile deleted it, and nothing adds a config row back: only a restart serves it again."""
    path, restarted = _reload_after_restart_onto(litellm_reload, monkeypatch, _lane(START))
    gateway_store.write_config(_lane(["p/a", "p/b", "p/d"], ["code-fb1", "code-fb3"]), "w", path=path,
                               preserve_order=False)
    gateway_store.write_config(_lane(START), "w", path=path, preserve_order=False)
    assert _running(path)["router_settings"]["fallbacks"][0] == {"code": ["code-fb1", "code-fb3"]}, "not copied"
    assert litellm_reload.main() == 0
    assert restarted


def test_a_restart_on_a_stale_copy_records_what_is_served_and_says_so(litellm_reload, monkeypatch):
    """ExecStartPre is `-`: a failed copy starts the proxy on the previous one. A callback change it never served
    must not be recorded as applied."""
    path, restarted = _reload_after_restart_onto(litellm_reload, monkeypatch, _lane(START))
    told = []
    monkeypatch.setattr(litellm_reload, "notify", told.append)
    changed = _lane(START)
    changed["litellm_settings"] = {"callbacks": ["quota_gate.handler"]}
    gateway_store.write_config(changed, "w", path=path, preserve_order=False)
    assert litellm_reload.main() == 0 and restarted                       # the stub restart copies nothing
    assert told and "stale" in told[0]
    assert litellm_reload.load()["hash"] != litellm_reload.digest()[0], "still to apply: the next call restarts"


def test_a_restart_someone_else_made_costs_no_second_one(litellm_reload, monkeypatch):
    """Restart=always, memory-watch, rig-update: the copy is written at start whoever restarts, and it is what is held."""
    path, restarted = _reload_after_restart_onto(litellm_reload, monkeypatch, _lane(START))
    gateway_store.write_config(_lane(START + ["p/e"]), "model-plan", path=path, preserve_order=False)
    gateway_store.publish(path, force=True)                                # their restart's ExecStartPre
    assert litellm_reload.rows_not_held(litellm_reload.load()) == []


def test_publish_is_the_units_start_step(litellm_reload, monkeypatch):
    path = litellm_reload.CONFIG
    gateway_store.write_config(_lane(START), "start", path=path, before={}, lanes=())
    assert not os.path.exists(gateway_store.running_path(path)), "no copy until the unit reads one"
    monkeypatch.setattr(sys, "argv", ["litellm-reload", "--publish"])
    assert litellm_reload.main() == 0
    assert _running(path) == gateway_store.load_config(path)
    unit = open(os.path.join(conftest.REPO_ROOT, "core", "systemd", "litellm.service"), encoding="utf-8").read()
    assert "ExecStartPre=-/usr/local/bin/litellm-reload --publish" in unit
    assert "--config /etc/litellm/config.running.yaml" in unit
