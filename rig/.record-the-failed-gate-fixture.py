#!/usr/bin/env python3
"""A deliberately failing gate must land as `tools_ok: false` in the store, and a bad night must not.

Nothing here touches the live store or spends a request: the probe is a stub, and the write goes to a copy
of `/etc/litellm/bench-big.json` under /tmp. It exercises the real code - `tool_probe.verdict`,
`model-context-bench.merge_record`, `tool_probe.update_store` - so a pass means the path that records a
failure is live, not that a test double is.
"""
import importlib.machinery
import importlib.util
import json
import shutil
import sys

sys.path.insert(0, "/usr/local/lib/free-llm")
import tool_probe                                                # noqa: E402

loader = importlib.machinery.SourceFileLoader("bench", "/usr/local/bin/model-context-bench")
bench = importlib.util.module_from_spec(importlib.util.spec_from_loader("bench", loader))
loader.exec_module(bench)

LIVE = "/etc/litellm/bench-big.json"
COPY = "/tmp/bench-fixture.json"
shutil.copyfile(LIVE, COPY)

start = json.load(open(COPY))
before = sum(1 for r in start.values() if isinstance(r, dict) and r.get("tools_ok") is False)
print("copy of the live store: %d rows, tools_ok=false on %d" % (len(start), before))


def failing(forced):
    """The model answers, and answers with prose - unprompted and when forced. A real negative."""
    return False, ("з примусом: " if forced else "") + "виклику немає, лише текст"


def rate_limited(forced):
    """The model is never reached: a spent quota. This disproves nothing and must not be recorded."""
    return False, "HTTP 429 rate limit exceeded" if not forced else "HTTP 429 rate limit exceeded"


for label, attempt, key in (("a real negative", failing, "fixture|deliberately-cannot-call"),
                            ("a bad night", rate_limited, "fixture|rate-limited-tonight")):
    ok, note = tool_probe.verdict(attempt)
    print("\n%-16s tool_probe.verdict -> ok=%r note=%r" % (label, ok, note[:70]))
    fresh = {
        "tools_ok": ok, "tools_note": note, "tools_rate": tool_probe.rate_from(note),
        "tools_forced": None, "tools_path": "proxy:fixture", "tools_served": None,
        "tools_floor": "probe", "tools_ok_direct": None, "tools_direct_note": None,
        "tools_direct_rate": None, "tools_direct_path": "direct:fixture",
        "tools_fixture": tool_probe.fixture_id(), "tools_when": tool_probe.stamp(),
        "big_ok": 0, "big_tries": 0, "big_correct": 0, "big_latency": None, "big_worst": None,
        "big_error": None, "chars": 0, "when": tool_probe.stamp(),
    }
    # A previous record, as a model that has been benched before would have. `merge_record` short-circuits
    # on an empty previous, so this is the branch that actually decides.
    previous = {"tools_ok": None, "tools_note": None, "big_ok": 1, "big_tries": 1, "when": "2026-09-01 00:00"}
    merged = bench.merge_record(previous, fresh)
    print("%-16s merge_record   -> tools_ok=%r note=%r"
          % ("", merged.get("tools_ok"), str(merged.get("tools_note"))[:70]))

    def install(store, _k=key, _m=merged):
        store[_k] = _m
        return len(store)

    tool_probe.update_store(install, path=COPY, lock="/run/free-llm-bench-fixture.lock")

end = json.load(open(COPY))
after = sum(1 for r in end.values() if isinstance(r, dict) and r.get("tools_ok") is False)
print("\nafter: %d rows, tools_ok=false on %d (was %d)" % (len(end), after, before))
print("the real negative in the store:",
      json.dumps({k: v for k, v in end["fixture|deliberately-cannot-call"].items()
                  if k.startswith("tools_ok") or k in ("tools_note", "tools_when", "tools_path")},
                 ensure_ascii=False))
print("the bad night in the store   :",
      json.dumps({k: v for k, v in end["fixture|rate-limited-tonight"].items()
                  if k.startswith("tools_ok") or k in ("tools_note", "tools_when", "tools_path")},
                 ensure_ascii=False))

assert after == before + 1, "a real negative did not land as tools_ok=false"
assert end["fixture|rate-limited-tonight"].get("tools_ok") is None, "a 429 was recorded as a verdict"
print("\nPASS: a real negative lands as tools_ok=false; a 429 is still recorded as no verdict.")
print("live store untouched:", LIVE)
