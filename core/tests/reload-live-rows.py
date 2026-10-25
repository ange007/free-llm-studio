# -*- coding: utf-8 -*-
"""A changed lane member goes into the running proxy through its model API, not through a restart; a restart that is still
needed meets a daily budget.

Measured 2026-10-25 on the reference gateway over 24 h: 39 starts of the proxy. 33 were asked by the planner, and every one of
them changed rows alone - a new `-fbN` link, a head that changed model - with nothing else in config.yaml, its `.env` or its
callbacks changed. 34 of the 35 drains before them ran out at 150 s with requests in flight, so each restart cut live calls.
Plain assertions, offline, against a fake proxy: `python3 tests/reload-live-rows.py`.

  1. `apply_live` hands exactly the rows the running copy lacks to `/model/new`, under `free-llm-live-<row digest>`, checks the
     proxy lists them, and makes the config it read the running copy; nothing is restarted
  2. anything less takes back what went in and leaves the running copy alone: a refusal, a row the proxy does not list, a row that
     names its own id, a change outside the rows, no record of what the proxy started with
  3. `sync_live` takes out the live rows a later write dropped, and every one put in before a restart (the file carries them), never
     a row the proxy loaded from its file, and not a head that changed back to a row the proxy started with
  4. the daily budget: churn over it waits (nothing restarts, the change is pending); an urgent change and one outside the rows
     (a new callback) restart; starts
     older than the window do not count
  5. a deferred urgent restart stays urgent in its callback
"""
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import time

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
WORK = tempfile.mkdtemp(prefix="reload-live-")
os.environ["LITELLM_CONFIG"] = os.path.join(WORK, "config.yaml")
os.environ["FREE_LLM_ETC"] = WORK
os.environ["FREE_LLM_LIB"] = os.path.join(ROOT, "lib")
os.environ["GATEWAY_RESTARTS_FILE"] = os.path.join(WORK, "gateway-restarts.json")
os.environ.setdefault("PROVIDER_REGISTRY", os.path.join(ROOT, "litellm", "providers-registry.json"))
for name in ("RELOAD_LIVE_APPLY", "RELOAD_DAILY_RESTARTS", "RELOAD_DRAIN_POLL_SECONDS"):
    os.environ.pop(name, None)
sys.path[:0] = [os.path.join(ROOT, "lib"), os.path.join(ROOT, "litellm")]

RELOAD_PATH = os.path.join(ROOT, "litellm", "litellm-reload")
spec = importlib.util.spec_from_file_location(
    "litellm_reload", RELOAD_PATH, loader=importlib.machinery.SourceFileLoader("litellm_reload", RELOAD_PATH))
reload = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reload)
gateway_store = reload.gateway_store

reload.CONFIG = os.path.join(WORK, "config.yaml")
reload.STATE = os.path.join(WORK, "state.json")
reload.STARTED = os.path.join(WORK, "started.json")
RUNNING = gateway_store.running_path(reload.CONFIG)

failed = []


def check(claim, ok, detail=""):
    if ok:
        print("  ok    %s" % claim)
    else:
        failed.append(claim)
        print("  FAIL  %s%s" % (claim, "  " + str(detail) if detail else ""))


said = []
reload.say = lambda text, why="": said.append(text)
reload.schedule = lambda seconds, reasons, force=False, urgent=False: True


class Proxy:
    """The management API of a proxy that keeps models in its database: ids it serves, which of them are database rows, and what
    it was asked. `refuse`: a model_name whose `/model/new` fails; `hide`: one it stores and does not list."""

    def __init__(self, file_ids=()):
        self.served = set(file_ids)
        self.db = set()
        self.calls = []
        self.refuse = None
        self.hide = None

    def __call__(self, method, path, body=None, timeout=30):
        self.calls.append((method, path, (body or {}).get("model_name") or (body or {}).get("id")))
        if path == "/model/info":
            return 200, {"data": [{"model_name": "x", "model_info": {"id": i}} for i in sorted(self.served)]}
        if path == "/model/new":
            if body.get("model_name") == self.refuse:
                return 500, "Failed to add model to db"
            model_id = body["model_info"]["id"]
            self.db.add(model_id)
            if body.get("model_name") != self.hide:
                self.served.add(model_id)
            return 200, {"model_id": model_id}
        if path == "/model/delete":
            if body["id"] not in self.db:
                return 400, '{"error": "Model with id=%s not found in db"}' % body["id"]
            self.db.discard(body["id"])
            self.served.discard(body["id"])
            return 200, {"message": "deleted"}
        return 404, "no such path"


def row(name, model, **info):
    entry = {"model_name": name, "litellm_params": {"model": model, "api_key": "os.environ/A_KEY", "timeout": 60}}
    if info:
        entry["model_info"] = info
    return entry


def config(rows, callbacks=("a.handler",)):
    return {"model_list": rows, "router_settings": {"fallbacks": [{"code": ["code-fb1"]}]},
            "litellm_settings": {"callbacks": list(callbacks)}, "general_settings": {"master_key": "os.environ/MASTER"}}


def write(path, cfg):
    with io.open(path, "w", encoding="utf-8") as handle:
        handle.write(yaml.safe_dump(cfg, sort_keys=False))


def read(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


def digest(entry):
    return gateway_store._row_digest(entry)


OLD = [row("code", "prov/model-a"), row("code-fb1", "prov/model-b"), row("bulk", "prov/model-c")]
NEW = [row("code", "prov/model-d"), row("code-fb1", "prov/model-a"), row("bulk", "prov/model-c")]


def setup(running=OLD, wanted=NEW, started=True, callbacks=("a.handler",)):
    """config.running.yaml as the proxy started on it, config.yaml as the planner just wrote it, and an empty state."""
    for name in ("state.json", "started.json"):
        if os.path.exists(os.path.join(WORK, name)):
            os.remove(os.path.join(WORK, name))
    write(RUNNING, config(running))
    write(reload.CONFIG, config(wanted, callbacks))
    if started:
        reload.record_started()
    del said[:]
    proxy = Proxy(file_ids=["file-%d" % i for i in range(len(running))])
    reload.api = proxy
    return proxy, {}


# ------------------------------------------------------------------------------------------------ 1
print("1. the rows the proxy lacks go in through /model/new; the running copy becomes the config that was read")
proxy, state = setup()
before = read(reload.CONFIG)
ok = reload.apply_live(state, "model-plan")
wanted = {reload.live_id(digest(r)) for r in NEW if digest(r) not in {digest(o) for o in OLD}}
check("applied (True), and only the 2 new rows were asked for", ok and sorted(c[2] for c in proxy.calls if c[1] == "/model/new")
      == ["code", "code-fb1"], proxy.calls)
check("each under free-llm-live-<its digest>, and the proxy serves them", wanted <= proxy.served and proxy.db == wanted)
check("the running copy is now the config that was read", read(RUNNING) == before)
check("state remembers the live ids", set(state.get("live") or []) == wanted)
check("nothing now counts as not held", reload.rows_not_held({"rows": []}) == [])
check("it said so, naming no restart", any("applied 2 row(s) live" in s and "no restart" in s for s in said), said)
again = reload.apply_live(state, "model-plan")
check("asked again with nothing new: nothing to apply (False), no second /model/new", not again
      and sum(1 for c in proxy.calls if c[1] == "/model/new") == 2)

# ------------------------------------------------------------------------------------------------ 2
print("2. anything less takes back what went in and leaves the running copy alone")
proxy, state = setup()
proxy.refuse = "code-fb1"
copy_before = read(RUNNING)
check("a refusal: not applied", not reload.apply_live(state, "model-plan"))
check("... the row that went in was deleted again", proxy.db == set() and not any(i.startswith(reload.LIVE_PREFIX) for i in proxy.served))
check("... the running copy is untouched", read(RUNNING) == copy_before)
check("... and it said why", any("could not apply" in s and "taken back" in s for s in said), said)

proxy, state = setup()
proxy.hide = "code"
check("a row the proxy took and does not list: not applied, taken back", not reload.apply_live(state, "model-plan")
      and proxy.db == set() and read(RUNNING) == copy_before)

proxy, state = setup(wanted=[row("code", "prov/model-d", id="fixed-id")] + NEW[1:])
check("a row that names its own id: not applied, the API not asked", not reload.apply_live(state, "model-plan")
      and not [c for c in proxy.calls if c[1] == "/model/new"])

proxy, state = setup(callbacks=("a.handler", "b.handler"))
check("a change outside the rows (a new callback): not applied - that is a restart's", not reload.apply_live(state, "x")
      and not proxy.calls)

proxy, state = setup(started=False)
check("no record of what the proxy started with: not applied", not reload.apply_live(state, "x") and not proxy.calls)

os.environ["RELOAD_LIVE_APPLY"] = "0"
reload.LIVE_APPLY = str(reload.env.setting("RELOAD_LIVE_APPLY", "1")).strip().lower() not in ("0", "false", "no", "off")
proxy, state = setup()
check("RELOAD_LIVE_APPLY=0: never", not reload.LIVE_APPLY and not reload.apply_live(state, "x") and not proxy.calls)
os.environ.pop("RELOAD_LIVE_APPLY")
reload.LIVE_APPLY = True

# ------------------------------------------------------------------------------------------------ 3
print("3. sync_live takes out what a later write dropped, and everything after a restart - never a file row")
proxy, state = setup()
reload.apply_live(state, "model-plan")
dropped = NEW[1]                                    # a later plan drops the new code-fb1 link: removals_only takes it out of the copy
write(RUNNING, config([NEW[0], NEW[2]]))
reload.sync_live(state, "model-plan")
check("the dropped live row is deleted from the proxy", reload.live_id(digest(dropped)) not in proxy.served
      and reload.live_id(digest(NEW[0])) in proxy.served, sorted(proxy.served))
check("state keeps the one still named", list(state["live"]) == [reload.live_id(digest(NEW[0]))])
check("the rows the proxy loaded from its file are untouched", {"file-0", "file-1", "file-2"} <= proxy.served)
time.sleep(0.01)
reload.record_started()                             # a restart: the copy is what the proxy loads now
reload.sync_live(state, "restart")
check("after a restart every live row goes (the file carries it)", not any(i.startswith(reload.LIVE_PREFIX) for i in proxy.served)
      and not state["live"])
check("with nothing live, sync asks nothing", (lambda n: (reload.sync_live(state), len(proxy.calls) == n)[1])(len(proxy.calls)))
check("drop_live never deletes an id that is not its own", reload.drop_live(["file-0"]) == [] and "file-0" in proxy.served)

proxy, state = setup()                              # the proxy started on OLD; the head changes to model-d, then back to model-a
reload.apply_live(state, "model-plan")
proxy.served.discard("file-0")                      # the reconcile took the file's `code: model-a` out once the copy dropped it
write(reload.CONFIG, config(OLD))
back = reload.apply_live(state, "model-plan")
check("a head changing back to a row the proxy started with goes in live, and stays (the file deployment is gone)",
      back and reload.live_id(digest(OLD[0])) in proxy.served and reload.live_id(digest(OLD[0])) in state["live"],
      sorted(proxy.served))
check("... while the rows of the plan in between are taken out", reload.live_id(digest(NEW[0])) not in proxy.served
      and reload.live_id(digest(NEW[1])) not in proxy.served, sorted(proxy.served))

# ------------------------------------------------------------------------------------------------ 4
print("4. the daily budget holds a routine restart and lets an urgent one through")
restarted = []


class Done:
    returncode, stdout, stderr = 0, "", ""


def run(command, **kwargs):
    if command[:2] == ["systemctl", "restart"]:
        restarted.append(command)
    return Done()


real_run = reload.subprocess.run
reload.subprocess.run = run
reload.notify = lambda text: None
reload.acquire = lambda args, wait=None: object()
reload.publish_registry = lambda: None
reload.digest = lambda path=None: ("hard", "soft")
reload.rows_not_held = lambda state: ["some-row"]
reload.config_rows = lambda path: set()
reload.unserved_names = lambda state=None: []
reload.lazy_rows = lambda not_held: ([], ["code"])
reload.lanes_missing_from_router = lambda: []
reload.requests_in_flight = lambda: 0
reload.ready = lambda seconds: True
reload.describe_rows = lambda rows: "code model changed"
reload.apply_live = lambda state, why="": False
reload.sync_live = lambda state, why="": None
gateway_store.publish = lambda path=None, force=False: False
now = time.time()


def main_with(argv, starts):
    gateway_store.write_json(os.environ["GATEWAY_RESTARTS_FILE"], {"at": starts, "per_day": {}})
    gateway_store.write_json(reload.STATE, {"hash": "hard", "soft_hash": "soft", "restarted_at": now - 3600})
    del restarted[:]
    del said[:]
    sys.argv = ["litellm-reload"] + argv
    return reload.main()


full = [now - 600 * i for i in range(1, reload.DAILY_RESTARTS + 1)]
code = main_with(["--why", "model-plan"], full)
held = gateway_store.read_json(reload.STATE, {})
check("%d starts in 24 h: a routine change does not restart" % reload.DAILY_RESTARTS, code == 0 and not restarted, said)
check("... it is pending, held since now, and said so", held.get("budget_since") and held.get("pending") == ["model-plan"]
      and any(s.startswith("held:") for s in said), said)
code = main_with(["--urgent", "--why", "a dead head"], full)
check("an urgent change restarts all the same", code == 0 and restarted, said)
reload.digest = lambda path=None: ("a new callback", "soft")
code = main_with(["--why", "model-plan"], full)
check("a change outside the rows (a new lane's callback, an install) restarts over the budget too", code == 0 and restarted, said)
reload.digest = lambda path=None: ("hard", "soft")
code = main_with(["--why", "model-plan"], [now - 25 * 3600] * reload.DAILY_RESTARTS + full[:1])
check("starts older than the window do not count: restarts", code == 0 and restarted, said)
check("the budget counts only starts inside the window", len(reload.recent_starts(now)) == 1)

# ------------------------------------------------------------------------------------------------ 5
print("5. a deferred urgent restart stays urgent in its callback")
asked = []
reload.schedule = lambda seconds, reasons, force=False, urgent=False: asked.append(urgent) or True
reload.requests_in_flight = lambda: 3
reload.running_as_pending = lambda: False
main_with(["--urgent", "--why", "a dead head"], [])
check("the callback is scheduled with urgent=True", asked == [True], asked)
reload.subprocess.run = real_run

shutil.rmtree(WORK, ignore_errors=True)
if failed:
    print("FAILED: %d claim(s)" % len(failed))
    sys.exit(1)
print("all claims hold")
