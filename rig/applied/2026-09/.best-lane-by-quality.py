# -*- coding: utf-8 -*-
"""`best_lane` ranked by speed, so it kept recommending the smallest model in the catalogue.

Measured this morning: with NIM's allowance spent, the only lane answering was `review` on
`mistral/ministral-8b-2512` - 1.7 s per probe, a perfect verdict, and an 8-billion-parameter model. The
follower moved the profiles there, the audit replaced two stranded rooms onto it, and all three rooms
**finished within minutes having done nothing**. Then a fourth, dispatched by the audit, did the same.

The probe was not wrong; the ranking was. `best_lane` returned `min(seconds)` among the usable lanes, and
the fastest lane is almost always the smallest model - which is exactly the wrong choice for a hundred-step
task. Speed matters when quality is equal, not before it.

So: rank by the quality the catalogue records for the model actually serving the lane, and use latency only
to break ties. And write down what was learned about the model itself, because a small model answering
quickly will keep looking attractive to anything that measures only time.
"""
import ast
import io
import json

GUARD = "/usr/local/bin/model-guard"
POLICY = "/etc/litellm/providers.yaml"
CATALOGUE = "/etc/litellm/model-catalog.json"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused

# ---------------------------------------------------------------- the ranking
text = lf(io.open(GUARD, encoding="utf-8").read())

OLD = lf('''    barred = unfit()
    def fit(lane):
        served = str((rows.get(lane) or {}).get("served") or "")
        return not any(name in served for name in barred)

    for want in ("ok", "slow"):
        pool = [lane for lane in LANES
                if (rows.get(lane) or {}).get("verdict") == want and fit(lane)]
        if pool:
            return min(pool, key=lambda lane: rows[lane]["seconds"])''')
NEW = lf('''    barred = unfit()
    def fit(lane):
        served = str((rows.get(lane) or {}).get("served") or "")
        return not any(name in served for name in barred)

    def quality(lane):
        """What the catalogue says about the model actually serving this lane.

        This is the ranking that matters. Sorting by latency picked the smallest model in the catalogue
        every time - on 2026-09-08 that was `ministral-8b` at 1.7 s, and four rooms in a row finished
        within minutes having done nothing. Speed is a tie-break, not a criterion.
        """
        served = str((rows.get(lane) or {}).get("served") or "").split("/")[-1].split(":")[0]
        if not served:
            return 0.0
        try:
            data = json.load(open(CATALOGUE_PATH, encoding="utf-8")) or {}
        except Exception:                                          # noqa: BLE001 - then nothing is known
            return 0.0
        for group in (data.get("models") or {}).values():
            if not isinstance(group, list):
                continue
            for item in group:
                if isinstance(item, dict) and str(item.get("id") or "").split("/")[-1].split(":")[0] == served:
                    return float(item.get("quality") or 0)
        return 0.0

    for want in ("ok", "slow"):
        pool = [lane for lane in LANES
                if (rows.get(lane) or {}).get("verdict") == want and fit(lane)]
        if pool:
            # Best quality first; among equals, the faster one.
            return max(pool, key=lambda lane: (quality(lane), -rows[lane]["seconds"]))''')
if "Speed is a tie-break, not a criterion" in text:
    print("  the guard already ranks by quality")
else:
    assert OLD in text, "best_lane is not as this patch expects"
    text = text.replace(OLD, NEW, 1)
    if "CATALOGUE_PATH" not in text.split("def best_lane")[0]:
        text = text.replace('OUT = "/etc/litellm/guard.json"',
                            'OUT = "/etc/litellm/guard.json"\n'
                            '# The catalogue is what knows how good a model is; the probe only knows how fast.\n'
                            'CATALOGUE_PATH = "/etc/litellm/model-catalog.json"', 1)
    if "\nimport json" not in text:
        text = text.replace("\nimport io", "\nimport io\nimport json", 1)
    ast.parse(text)
    io.open(GUARD, "w", encoding="utf-8", newline="\n").write(text)
    print("  the guard ranks lanes by quality, latency only breaks ties")

# ---------------------------------------------------------------- and the model itself
text = io.open(POLICY, encoding="utf-8").read()
entry = ('  ministral-8b: "answers a probe in 1.7 s and finishes a task in minutes having written nothing '
         '(2026-09-08, four rooms). An 8B model is not an agent."\n')
if "ministral-8b:" in text:
    print("  ministral-8b is already listed")
else:
    marker = "\nagent_unfit:\n"
    if marker not in text:
        print("  [!!] no agent_unfit section - add it by hand")
    else:
        io.open(POLICY + ".bak-unfit8b", "w", encoding="utf-8").write(text)
        io.open(POLICY, "w", encoding="utf-8", newline="\n").write(
            text.replace(marker, marker + entry, 1))
        import yaml
        data = yaml.safe_load(io.open(POLICY, encoding="utf-8").read())
        print("  agent_unfit now: %s" % ", ".join((data.get("agent_unfit") or {}).keys()))
