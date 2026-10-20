"""Exercise model-guard.record_lane_verdicts against a copy of the store, before the timer runs it."""
import importlib.machinery, importlib.util, json, shutil, sys, time
sys.path.insert(0, "/usr/local/lib/free-llm")
import tool_probe

COPY = "/tmp/preflight-store.json"
shutil.copyfile("/etc/litellm/bench-big.json", COPY)
real = tool_probe.update_store
tool_probe.update_store = lambda mutate, **kw: real(mutate, path=COPY, lock="/tmp/preflight.lock")

spec = importlib.util.spec_from_loader("g", importlib.machinery.SourceFileLoader("g", "/usr/local/bin/model-guard"))
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
g.tool_probe.update_store = tool_probe.update_store

now = int(time.time())
rows = {
    "code":      {"verdict": "ok",    "seconds": 2.5, "checked": now, "served": "nvidia_nim/poolside/laguna-xs-2.1", "detail": "tool call"},
    "review":    {"verdict": "prose", "seconds": 4.0, "checked": now, "served": "gemini/gemini-3.6-flash", "detail": "prose: here is what I would do"},
    "reasoning": {"verdict": "dead",  "seconds": 75.0, "checked": now, "served": "nvidia_nim/poolside/laguna-xs-2.1", "detail": "timed out"},
    "plan":      {"verdict": "ok",    "seconds": 2.0, "checked": now, "served": "gemini/gemini-3.1-flash-lite", "detail": "3 live calls, 0 failed", "evidence": "traffic"},
    "old":       {"verdict": "ok",    "seconds": 1.0, "checked": now - 9999, "served": "gemini/gemini-3.6-flash", "detail": "tool call"},
}
print("STARTED =", g.STARTED, "rows stamped", now)
written = g.record_lane_verdicts(rows)
print("written:", written)
store = json.load(open(COPY, encoding="utf-8"))
print("records", len(store), "(the real store has", len(json.load(open("/etc/litellm/bench-big.json", encoding="utf-8"))), ")")
for k in ("nim|poolside/laguna-xs-2.1", "google|gemini-3.6-flash", "google|gemini-3.1-flash-lite"):
    rec = store.get(k) or {}
    print("---", k)
    print(json.dumps({f: v for f, v in rec.items() if f.startswith("tools_")}, indent=1, sort_keys=True))
